"""
Background scheduler for periodic jobs: a heartbeat proving the scheduler
runs on schedule inside the container, check_library, which re-checks each
wishlisted movie against whatever Plex/Jellyfin clients are configured
(app.library.get_configured_clients) and updates MediaItem.in_library, and
backup_database, a timestamped copy of the SQLite file - cheap insurance
for a self-hosted single-file database (see docs/Backups.md). Jobs open
their own
Session(engine) rather than reusing the per-request get_session FastAPI
dependency, since they run outside any request.

TODO 71: a scheduled database maintenance job - SQLite VACUUM (reclaims
space left behind by deletes/updates - the free list just grows
otherwise) and/or PRAGMA integrity_check, distinct from backup_database
(which only ever copies the file, never touches its internal layout)
and TODO 45 (poster files, not the DB itself). Not covered by
docs/Backups.md today. Needs its own cadence decision (VACUUM briefly
locks the whole DB, so probably a slower cadence than backup, not tied
to scheduler_interval_minutes) and should plug into the same per-job
interval + enable/disable pattern (TODO 25, done) check_library/
backup_database already use once it exists - a 3rd entry in
TOGGLEABLE_JOBS/app.web.JOB_INTERVAL_FIELDS/JOB_LABELS.
TODO 45: scheduled poster cleanup job (see TODO 44 in app/posters.py).
Similar in shape to _backup_database: list the files under
posters.POSTER_DIR, compare against the current set of MediaItem.poster_path
values in the DB, and delete any cached file no longer referenced by a
wishlist entry. While already walking POSTER_DIR for that, cheaply check
each remaining file's validity too (e.g. non-zero size) and re-delete any
corrupted/empty cache entry so it gets re-fetched next time - see TODO
44's note on ensure_cached never re-validating a cached file otherwise.
Needs its own cadence decision (daily alongside the backup job, or tied
to scheduler_interval_minutes) and should log what it removes for
visibility.
TODO 69: split check_library into two independent scheduled tasks,
check_plex and check_jellyfin (per user, 2026-09-16 - two scheduled
tasks on the existing BackgroundScheduler, not two separate scheduler
instances), instead of one job that loops over
library.get_configured_clients() and checks any() across whichever
servers are configured. Each task only registers/runs at all if its own
server is configured (PLEX_URL/TOKEN or JELLYFIN_URL/API_KEY set) -
never attempts a check for a server the user doesn't have, rather than
running and silently no-op'ing. Supersedes TODO 41's old "plugs into
the existing check_library job... no separate wiring needed" (already
updated) and simplifies TODO 25's per-job enable/disable (already
updated) - these three should land together, not sequentially, since
there's no reason to split the job before Jellyfin (TODO 41) actually
exists to split it for. Needs:
  - library.check_in_library's current any(...) aggregation can't stay
    as one atomic check once it's two independent jobs running at
    (possibly) different times: each task may only ever *set*
    in_library=True for items its own server reports found - it must
    never set in_library back to False just because its server doesn't
    have an item, since the other server might. Today's single job
    avoids this naturally by checking every configured client together
    before deciding; splitting needs some other way to preserve "true
    if any configured server has ever confirmed it" (e.g. each task
    only flips False->True, never True->False, on its own).
"""
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlmodel import Session

from app import database, library, services
from app.database import engine

logger = logging.getLogger(__name__)

# How many backup_database runs to keep - not user-configurable; a
# reasonable default for a fixed-cadence job the user isn't expected to tune.
BACKUP_RETENTION = 7

# Job ids a user can pause from the Settings page (TODO 25, done).
# heartbeat is deliberately excluded - it's a diagnostic proving the
# scheduler itself is alive, not something with a user-visible effect
# worth pausing. Hardcoded, not derived from the scheduler's own job
# store - remember to add to this list if TODO 45 (poster cleanup job)
# or TODO 69 (splits check_library into check_plex/check_jellyfin) land.
TOGGLEABLE_JOBS = ["check_library", "backup_database"]

scheduler = BackgroundScheduler()


def _heartbeat() -> None:
    logger.info("scheduler heartbeat")


def _check_library(session: Session | None = None) -> None:
    clients = library.get_configured_clients()
    if not clients:
        return

    owns_session = session is None
    session = session or Session(engine)
    try:
        for movie in services.list_media_items(session):
            in_library = library.check_in_library(
                clients, tmdb_id=movie.tmdb_id, title=movie.title, year=movie.year, media_type=movie.media_type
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


def start_scheduler(
    interval_minutes: int,
    check_library_interval_minutes: int | None = None,
    backup_interval_minutes: int | None = None,
    disabled_jobs: list[str] | None = None,
) -> None:
    scheduler.add_job(
        _heartbeat,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="heartbeat",
        replace_existing=True,
    )
    scheduler.add_job(
        _check_library,
        # check_library_interval_minutes is its own field (TODO 25) - falls
        # back to interval_minutes only when not given, e.g. by callers that
        # don't care about it (tests mostly, real startup always passes
        # app.services.interval_to_minutes(settings.check_library_interval_amount, ...)).
        trigger=IntervalTrigger(minutes=check_library_interval_minutes or interval_minutes),
        id="check_library",
        replace_existing=True,
    )
    scheduler.add_job(
        _backup_database,
        # Same fallback pattern - 24h (1440 min) matches the old hardcoded
        # default when the real per-job value isn't given.
        trigger=IntervalTrigger(minutes=backup_interval_minutes or 24 * 60),
        id="backup_database",
        replace_existing=True,
    )
    scheduler.start()
    set_disabled_jobs(disabled_jobs or [])


def set_disabled_jobs(disabled_jobs: list[str]) -> None:
    """Pauses/resumes each toggleable job to match disabled_jobs - called on
    startup (the persisted Settings value) and again on every Settings save
    (TODO 25) so a change takes effect immediately, no restart needed."""
    for job_id in TOGGLEABLE_JOBS:
        if job_id in disabled_jobs:
            scheduler.pause_job(job_id)
        else:
            scheduler.resume_job(job_id)


def reschedule_heartbeat(interval_minutes: int) -> None:
    scheduler.reschedule_job("heartbeat", trigger=IntervalTrigger(minutes=interval_minutes))


def reschedule_library_check(interval_minutes: int) -> None:
    scheduler.reschedule_job("check_library", trigger=IntervalTrigger(minutes=interval_minutes))


def reschedule_backup(interval_minutes: int) -> None:
    scheduler.reschedule_job("backup_database", trigger=IntervalTrigger(minutes=interval_minutes))


def get_next_run_time(job_id: str) -> datetime | None:
    """None both when the job is paused (TODO 25) and when it isn't
    registered at all (e.g. the scheduler was never started) - the
    Settings page renders either case as "Not scheduled"."""
    job = scheduler.get_job(job_id)
    return job.next_run_time if job else None


def shutdown_scheduler() -> None:
    scheduler.shutdown(wait=False)
