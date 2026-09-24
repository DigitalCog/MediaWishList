"""
Background scheduler for periodic jobs: a heartbeat proving the scheduler
runs on schedule inside the container, check_plex, which re-checks each
wishlisted movie against Plex (app.library.get_plex_client) and updates
MediaItem.in_library - only registered/toggleable at all when Plex is
actually configured (app.library.is_plex_configured), backup_database, a
timestamped copy of the SQLite file - cheap insurance for a self-hosted
single-file database (see docs/Backups.md), maintain_database, a VACUUM +
integrity_check pass over that same file (see docs/Backups.md), and
cleanup_posters, which prunes app.posters.POSTER_DIR of anything no longer
referenced by a MediaItem (see docs/Posters.md). Jobs open their own
Session(engine) rather than reusing the per-request get_session FastAPI
dependency, since they run outside any request.
"""
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlmodel import Session, select

from app import database, library, posters, services
from app.database import engine
from app.models import MediaItem

logger = logging.getLogger(__name__)

# How many backup_database runs to keep - not user-configurable; a
# reasonable default for a fixed-cadence job the user isn't expected to tune.
BACKUP_RETENTION = 7

# Job ids always registered/toggleable regardless of Plex/Jellyfin
# configuration. heartbeat is deliberately excluded - it's a diagnostic
# proving the scheduler itself is alive, not something with a
# user-visible effect worth pausing. check_plex (and eventually
# check_jellyfin, TODO 41) isn't here - see configured_toggleable_jobs().
TOGGLEABLE_JOBS = ["backup_database", "maintain_database", "cleanup_posters"]

# Every toggleable job runs on a full crontab schedule (per user) rather
# than a fixed interval - default is daily at 3am.
DEFAULT_CRON = "0 3 * * *"

scheduler = BackgroundScheduler()


def configured_toggleable_jobs() -> list[str]:
    """TOGGLEABLE_JOBS plus check_plex, if Plex is actually configured - a
    library-check job for a server that isn't connected doesn't exist,
    so there's nothing to show/toggle/pause for it. The single source of
    truth for "which toggleable jobs are currently relevant," used by
    Settings rendering/validation and by set_disabled_jobs/
    reschedule_check_plex below, both of which must never touch a job id
    that was never actually registered in APScheduler."""
    jobs = list(TOGGLEABLE_JOBS)
    if library.is_plex_configured():
        jobs.append("check_plex")
    return jobs


def parse_cron(cron_expr: str) -> CronTrigger:
    """Raises ValueError on invalid crontab syntax - app.services.
    update_settings relies on that to reject a bad expression with a 422
    instead of it silently failing (or crashing) at schedule time."""
    return CronTrigger.from_crontab(cron_expr)


def _heartbeat() -> None:
    logger.info("scheduler heartbeat")


def _check_plex(session: Session | None = None) -> None:
    client = library.get_plex_client()
    if client is None:
        return

    owns_session = session is None
    session = session or Session(engine)
    try:
        for movie in services.list_media_items(session):
            in_library = client.has_item(
                tmdb_id=movie.tmdb_id, title=movie.title, year=movie.year, media_type=movie.media_type
            )
            if in_library != movie.in_library:
                movie.in_library = in_library
                session.add(movie)
        session.commit()
    finally:
        if owns_session:
            session.close()


def _backup_database(retention: int = BACKUP_RETENTION, *, now: datetime | None = None) -> Path:
    """Copies the live SQLite file to database.BACKUP_DIR with a timestamped
    name, then deletes all but the `retention` most recent backups so this
    doesn't grow unbounded. shutil.copy2 isn't transactionally safe against a
    write mid-copy, but that's an acceptable risk for a "cheap insurance"
    feature rather than a guaranteed-consistent backup strategy (see
    docs/Backups.md)."""
    db_path = database.DATA_DIR / database.DB_FILENAME
    timestamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%S%f")
    backup_path = database.BACKUP_DIR / f"{database.DB_FILENAME}.{timestamp}.bak"
    shutil.copy2(db_path, backup_path)

    backups = sorted(database.BACKUP_DIR.glob(f"{database.DB_FILENAME}.*.bak"), key=lambda p: p.name)
    for stale in backups[:-retention]:
        stale.unlink()
    return backup_path


def _maintain_database(db_engine=None) -> None:
    """PRAGMA integrity_check (logged, never raised - a corrupt DB should
    still let the rest of the app run degraded rather than crash a
    scheduled job) followed by VACUUM, which reclaims space SQLite's free
    list otherwise accumulates from deletes/updates and never returns to
    the OS on its own. VACUUM can't run inside a transaction, hence the
    AUTOCOMMIT execution option - accepts db_engine for testing against a
    real file-based engine or a fake one, defaulting to the module's own."""
    db_engine = db_engine or engine
    with db_engine.connect() as conn:
        integrity = conn.exec_driver_sql("PRAGMA integrity_check").scalar()
    if integrity != "ok":
        logger.error("Database integrity check failed: %s", integrity)

    autocommit_engine = db_engine.execution_options(isolation_level="AUTOCOMMIT")
    with autocommit_engine.connect() as conn:
        conn.exec_driver_sql("VACUUM")


def _cleanup_posters(session: Session | None = None) -> None:
    """Deletes any file under posters.POSTER_DIR no longer referenced by a
    MediaItem.poster_path - app.services.delete_media_item never cleans up
    the poster it leaves behind, so this is what keeps that directory from
    growing unboundedly. Also re-deletes a referenced-but-zero-byte file
    (a corrupted/partial write from an interrupted TMDB fetch), since
    app.posters.ensure_cached never re-validates an already-cached file
    beyond its existence - the empty file would otherwise stick around
    forever instead of being re-fetched."""
    owns_session = session is None
    session = session or Session(engine)
    try:
        referenced = {item.poster_path.lstrip("/") for item in session.exec(select(MediaItem)) if item.poster_path}
    finally:
        if owns_session:
            session.close()

    removed = 0
    for path in posters.POSTER_DIR.rglob("*"):
        if not path.is_file():
            continue
        relative_path = path.relative_to(posters.POSTER_DIR).as_posix()
        if relative_path not in referenced or path.stat().st_size == 0:
            path.unlink()
            removed += 1

    if removed:
        logger.info("Removed %d orphaned/corrupted poster file(s)", removed)


# Toggleable job id -> the function it runs, for run_job_now.
JOB_FUNCTIONS = {
    "check_plex": _check_plex,
    "backup_database": _backup_database,
    "maintain_database": _maintain_database,
    "cleanup_posters": _cleanup_posters,
}


def run_job_now(job_id: str) -> None:
    """Runs a toggleable job immediately, in the caller's thread (the
    Settings page's "Run now" button). Calls the job's function directly
    rather than through APScheduler, so it works whether or not the job is
    paused, and doesn't shift its next scheduled run. Raises ValueError for
    anything configured_toggleable_jobs() doesn't list (heartbeat, an
    unknown id, or check_plex without Plex configured); a failing job's own
    exception propagates to the caller."""
    if job_id not in configured_toggleable_jobs():
        raise ValueError(f"Not a runnable job: {job_id!r}")
    JOB_FUNCTIONS[job_id]()


def start_scheduler(
    interval_minutes: int,
    check_plex_cron: str | None = None,
    backup_cron: str | None = None,
    maintain_database_cron: str | None = None,
    poster_cleanup_cron: str | None = None,
    disabled_jobs: list[str] | None = None,
) -> None:
    scheduler.add_job(
        _heartbeat,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="heartbeat",
        replace_existing=True,
    )
    if library.is_plex_configured():
        scheduler.add_job(
            _check_plex,
            trigger=parse_cron(check_plex_cron or DEFAULT_CRON),
            id="check_plex",
            replace_existing=True,
        )
    scheduler.add_job(
        _backup_database,
        trigger=parse_cron(backup_cron or DEFAULT_CRON),
        id="backup_database",
        replace_existing=True,
    )
    scheduler.add_job(
        _maintain_database,
        trigger=parse_cron(maintain_database_cron or DEFAULT_CRON),
        id="maintain_database",
        replace_existing=True,
    )
    scheduler.add_job(
        _cleanup_posters,
        trigger=parse_cron(poster_cleanup_cron or DEFAULT_CRON),
        id="cleanup_posters",
        replace_existing=True,
    )
    scheduler.start()
    set_disabled_jobs(disabled_jobs or [])


def set_disabled_jobs(disabled_jobs: list[str]) -> None:
    """Pauses/resumes each toggleable job to match disabled_jobs - called on
    startup (the persisted Settings value) and again on every Settings save
    (TODO 25) so a change takes effect immediately, no restart needed.
    Iterates configured_toggleable_jobs(), not TOGGLEABLE_JOBS directly -
    pause_job/resume_job raise for a job id that was never registered
    (e.g. check_plex when Plex isn't configured)."""
    for job_id in configured_toggleable_jobs():
        if job_id in disabled_jobs:
            scheduler.pause_job(job_id)
        else:
            scheduler.resume_job(job_id)


def reschedule_heartbeat(interval_minutes: int) -> None:
    scheduler.reschedule_job("heartbeat", trigger=IntervalTrigger(minutes=interval_minutes))


def reschedule_check_plex(cron_expr: str) -> None:
    """No-op if check_plex was never registered (Plex not configured) -
    app.services.update_settings calls this unconditionally on every
    Settings save, and reschedule_job raises for an unregistered job id."""
    if scheduler.get_job("check_plex") is not None:
        scheduler.reschedule_job("check_plex", trigger=parse_cron(cron_expr))


def sync_check_plex_job(cron_expr: str, disabled_jobs: list[str]) -> None:
    """Registers or removes check_plex to match whether Plex is configured
    right now - for when the Plex settings change at runtime (start_scheduler
    only decides this once, at startup). A newly registered job starts
    paused if it's in disabled_jobs. No-op while the scheduler isn't
    running; start_scheduler covers that case."""
    if not scheduler.running:
        return
    job = scheduler.get_job("check_plex")
    if library.is_plex_configured():
        if job is None:
            scheduler.add_job(_check_plex, trigger=parse_cron(cron_expr), id="check_plex", replace_existing=True)
            if "check_plex" in disabled_jobs:
                scheduler.pause_job("check_plex")
    elif job is not None:
        scheduler.remove_job("check_plex")


def reschedule_backup(cron_expr: str) -> None:
    scheduler.reschedule_job("backup_database", trigger=parse_cron(cron_expr))


def reschedule_maintain_database(cron_expr: str) -> None:
    scheduler.reschedule_job("maintain_database", trigger=parse_cron(cron_expr))


def reschedule_cleanup_posters(cron_expr: str) -> None:
    scheduler.reschedule_job("cleanup_posters", trigger=parse_cron(cron_expr))


def get_next_run_time(job_id: str) -> datetime | None:
    """None both when the job is paused (TODO 25) and when it isn't
    registered at all (e.g. the scheduler was never started) - the
    Settings page renders either case as "Not scheduled"."""
    job = scheduler.get_job(job_id)
    return job.next_run_time if job else None


def shutdown_scheduler() -> None:
    scheduler.shutdown(wait=False)
