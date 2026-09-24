"""
Tests for the HTML UI (app/web.py). Checks that search results show
Add/Remove correctly based on wishlist membership, and that adding/removing
flips the button state via HTMX out-of-band swaps.
"""
import re
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import library, plex, posters, scheduler, services, tmdb, web
from app.models import MediaItem

DUNE_PART_TWO = {
    "id": 693134,
    "title": "Dune: Part Two",
    "release_date": "2024-02-27",
    "poster_path": None,
}

BREAKING_BAD = {
    "id": 1396,
    "name": "Breaking Bad",
    "first_air_date": "2008-01-20",
    "poster_path": None,
}


class FakeResponse:
    def __init__(self, status_code: int, json_data: dict):
        self.status_code = status_code
        self._json_data = json_data

    def json(self):
        return self._json_data

    def raise_for_status(self):
        pass


class FakeTmdbImageResponse:
    def __init__(self, status_code: int, content: bytes):
        self.status_code = status_code
        self.content = content

    def raise_for_status(self):
        pass


def fake_tmdb_get(url, **kwargs):
    if "/search/movie" in url:
        return FakeResponse(200, {"results": [DUNE_PART_TWO]})
    if "/search/tv" in url:
        return FakeResponse(200, {"results": [BREAKING_BAD]})
    if "/search/multi" in url:
        return FakeResponse(200, {"results": [{**DUNE_PART_TWO, "media_type": "movie"}]})
    if "/tv/" in url:
        return FakeResponse(200, BREAKING_BAD)
    return FakeResponse(200, DUNE_PART_TWO)


def test_wishlist_page_sort_dropdown_reflects_selection(client: TestClient):
    response = client.get("/wishlist?sort=title")
    assert response.status_code == 200
    assert '<option value="title" selected>' in response.text


def test_wishlist_page_default_sort_is_newest_added(client: TestClient):
    response = client.get("/wishlist")
    assert '<option value="added_at" selected>' in response.text


def test_wishlist_htmx_request_returns_fragment_not_full_page(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    client.post("/ui/media-items", data={"tmdb_id": 693134})

    response = client.get("/wishlist?sort=title", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "<!DOCTYPE html>" not in response.text
    assert "Dune: Part Two" in response.text


def test_wishlist_page_sorts_by_title(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"id": 1, "title": "Zebra", "release_date": "2020-01-01"}))
    client.post("/media-items", json={"tmdb_id": 1})
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"id": 2, "title": "Apple", "release_date": "2020-01-01"}))
    client.post("/media-items", json={"tmdb_id": 2})

    response = client.get("/wishlist?sort=title")
    assert response.text.index("Apple") < response.text.index("Zebra")


def test_wishlist_page_renders(client: TestClient):
    response = client.get("/wishlist")
    assert response.status_code == 200
    assert "Your Wishlist" in response.text


def test_root_redirects_to_wishlist(client: TestClient):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/wishlist"


def test_sidebar_links_to_api_docs(client: TestClient):
    response = client.get("/wishlist")
    assert 'href="/docs"' in response.text


def test_search_page_renders(client: TestClient):
    response = client.get("/search")
    assert response.status_code == 200
    assert "<h1>Search</h1>" in response.text


def test_settings_page_renders(client: TestClient):
    response = client.get("/settings")
    assert response.status_code == 200
    assert "Settings" in response.text


def test_settings_page_shows_current_values(client: TestClient):
    response = client.get("/settings")
    assert '<option value="INFO" selected>' in response.text
    assert 'name="scheduler_interval_minutes" value="60"' in response.text
    assert 'name="asset_dir" value="./assets"' in response.text


def test_ui_settings_updates_and_rerenders(client: TestClient, tmp_path):
    # The scheduler isn't started by TestClient (lifespan doesn't run), but
    # update_settings reschedules its job - needs one registered first.
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={"log_level": "DEBUG", "scheduler_interval_minutes": 45, "asset_dir": str(tmp_path)},
        )
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert '<option value="DEBUG" selected>' in response.text
    assert 'name="scheduler_interval_minutes" value="45"' in response.text
    assert f'name="asset_dir" value="{tmp_path}"' in response.text

    # Persisted, not just applied to the in-memory response.
    again = client.get("/settings")
    assert '<option value="DEBUG" selected>' in again.text


def test_ui_settings_rejects_invalid_log_level(client: TestClient):
    response = client.post(
        "/ui/settings", data={"log_level": "NOT_A_LEVEL", "scheduler_interval_minutes": 60}
    )
    assert response.status_code == 422


def test_settings_page_disables_env_locked_field(client: TestClient, monkeypatch):
    from app import services

    monkeypatch.setattr(services, "SCHEDULER_INTERVAL_MINUTES", 90)

    response = client.get("/settings")
    match = re.search(r'<input[^>]*name="scheduler_interval_minutes"[^>]*>', response.text)
    assert match is not None
    assert "disabled" in match.group(0)
    assert 'value="90"' in match.group(0)


def test_settings_page_disables_env_locked_asset_dir(client: TestClient, monkeypatch, tmp_path):
    from app import services

    monkeypatch.setattr(services, "ASSET_DIR", str(tmp_path))

    response = client.get("/settings")
    match = re.search(r'<input[^>]*name="asset_dir"[^>]*>', response.text)
    assert match is not None
    assert "disabled" in match.group(0)
    assert f'value="{tmp_path}"' in match.group(0)


def test_settings_page_lazy_loads_plex_status(client: TestClient):
    """The Plex status is fetched via a follow-up htmx request, not
    computed live while rendering /settings itself, so a slow/unreachable
    Plex host can't block the whole Settings page from loading."""
    response = client.get("/settings")
    assert 'hx-get="/ui/settings/plex-status"' in response.text
    assert 'hx-trigger="load"' in response.text


def test_plex_status_not_configured_when_unset(client: TestClient, monkeypatch):
    monkeypatch.setattr(web, "PLEX_URL", None)
    monkeypatch.setattr(web, "PLEX_TOKEN", None)

    response = client.get("/ui/settings/plex-status")
    assert response.status_code == 200
    assert "Not configured" in response.text


def test_plex_status_connected_when_configured_and_reachable(client: TestClient, monkeypatch):
    monkeypatch.setattr(web, "PLEX_URL", "http://plex.local:32400")
    monkeypatch.setattr(web, "PLEX_TOKEN", "token")
    monkeypatch.setattr(plex.PlexClient, "check_connection", lambda self: True)

    response = client.get("/ui/settings/plex-status")
    assert response.status_code == 200
    assert "Connected" in response.text


def test_plex_status_error_when_configured_but_unreachable(client: TestClient, monkeypatch):
    monkeypatch.setattr(web, "PLEX_URL", "http://plex.local:32400")
    monkeypatch.setattr(web, "PLEX_TOKEN", "token")
    monkeypatch.setattr(plex.PlexClient, "check_connection", lambda self: False)

    response = client.get("/ui/settings/plex-status")
    assert response.status_code == 200
    assert "Error" in response.text


def _add_and_own(client: TestClient, monkeypatch, *, tmdb_id: int, media_type: str = "movie"):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    add_response = client.post("/ui/media-items", data={"tmdb_id": tmdb_id, "media_type": media_type})
    item_id = re.search(r'hx-delete="/ui/media-items/(\d+)"', add_response.text).group(1)
    client.post(f"/ui/media-items/{item_id}/owned", data={"owned": "true"})
    return item_id


def test_library_page_renders(client: TestClient):
    response = client.get("/library")
    assert response.status_code == 200
    assert "<h1>Library</h1>" in response.text


def test_library_page_shows_empty_message_when_nothing_owned(client: TestClient):
    response = client.get("/library")
    assert "Nothing marked owned yet" in response.text


def test_library_page_groups_by_media_type_by_default(client: TestClient, monkeypatch):
    _add_and_own(client, monkeypatch, tmdb_id=693134, media_type="movie")
    _add_and_own(client, monkeypatch, tmdb_id=1396, media_type="tv")

    response = client.get("/library")
    assert response.text.index("Movies") < response.text.index("Dune: Part Two")
    assert response.text.index("TV") < response.text.index("Breaking Bad")


def test_library_page_hides_empty_sections(client: TestClient, monkeypatch):
    _add_and_own(client, monkeypatch, tmdb_id=693134, media_type="movie")

    response = client.get("/library")
    assert "<h2>Movies</h2>" in response.text
    assert "<h2>TV</h2>" not in response.text


def test_library_page_excludes_unowned_items(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    client.post("/ui/media-items", data={"tmdb_id": 693134})

    response = client.get("/library")
    assert "Dune: Part Two" not in response.text


def test_library_page_sort_dropdown_reflects_selection(client: TestClient):
    response = client.get("/library?sort=title")
    assert response.status_code == 200
    assert '<option value="title" selected>' in response.text


def test_library_htmx_request_returns_fragment_not_full_page(client: TestClient, monkeypatch):
    _add_and_own(client, monkeypatch, tmdb_id=693134)

    response = client.get("/library", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "<!DOCTYPE html>" not in response.text
    assert "Dune: Part Two" in response.text


def test_library_page_format_grouping_shows_multi_format_item_in_each_section(
    client: TestClient, session, monkeypatch
):
    item_id = _add_and_own(client, monkeypatch, tmdb_id=693134)
    client.patch(f"/media-items/{item_id}/media-formats", json={"media_formats": ["Blu-ray", "DVD"]})
    scheduler.start_scheduler(60)
    try:
        services.update_settings(
            session, log_level="INFO", scheduler_interval_minutes=60, asset_dir="./assets", library_group_by="format"
        )
    finally:
        scheduler.shutdown_scheduler()

    response = client.get("/library")
    assert "Blu-ray" in response.text
    assert "DVD" in response.text
    # One poster-card per section the item belongs to - Blu-ray and DVD -
    # not just one occurrence of its title text (which itself appears twice
    # per card here: the poster-placeholder div and the title div, since
    # this fixture has no poster_path).
    assert response.text.count('class="poster-card"') == 2


def test_library_page_format_grouping_unspecified_section_for_no_formats(client: TestClient, session, monkeypatch):
    _add_and_own(client, monkeypatch, tmdb_id=693134)
    scheduler.start_scheduler(60)
    try:
        services.update_settings(
            session, log_level="INFO", scheduler_interval_minutes=60, asset_dir="./assets", library_group_by="format"
        )
    finally:
        scheduler.shutdown_scheduler()

    response = client.get("/library")
    assert "Unspecified" in response.text
    assert "Dune: Part Two" in response.text


def test_unmarking_owned_removes_item_from_library_via_oob(client: TestClient, monkeypatch):
    """Regression: unmark Owned from the Wishlist page must also clear the
    item out of the Library page's grid via the #library out-of-band swap,
    the same way #wishlist already gets refreshed."""
    item_id = _add_and_own(client, monkeypatch, tmdb_id=693134)

    response = client.post(f"/ui/media-items/{item_id}/owned", data={"owned": "false"})
    assert '<div id="library" hx-swap-oob="innerHTML">' in response.text
    assert "Dune: Part Two" not in response.text.split('id="library"')[1]


def test_format_toggle_buttons_shown_only_when_owned(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    add_response = client.post("/ui/media-items", data={"tmdb_id": 693134})
    item_id = re.search(r'hx-delete="/ui/media-items/(\d+)"', add_response.text).group(1)

    not_owned = client.get("/wishlist")
    assert f'hx-post="/ui/media-items/{item_id}/media-formats"' not in not_owned.text

    client.post(f"/ui/media-items/{item_id}/owned", data={"owned": "true"})
    owned = client.get("/wishlist")
    assert f'hx-post="/ui/media-items/{item_id}/media-formats"' in owned.text


def test_ui_toggle_media_format_adds_and_removes(client: TestClient, monkeypatch):
    item_id = _add_and_own(client, monkeypatch, tmdb_id=693134)

    add_response = client.post(f"/ui/media-items/{item_id}/media-formats", data={"format": "Blu-ray"})
    assert add_response.status_code == 200
    assert client.get(f"/media-items/{item_id}").json()["media_formats"] == ["Blu-ray"]

    client.post(f"/ui/media-items/{item_id}/media-formats", data={"format": "Blu-ray"})
    assert client.get(f"/media-items/{item_id}").json()["media_formats"] == []


def test_settings_page_groups_fields_into_plex_system_ui_sections(client: TestClient):
    response = client.get("/settings")

    plex_pos = response.text.index("<h2>Plex</h2>")
    system_pos = response.text.index("<h2>System</h2>")
    ui_pos = response.text.index("<h2>UI</h2>")
    assert plex_pos < system_pos < ui_pos

    # Plex: just the status indicator, nothing else.
    assert plex_pos < response.text.index('id="plex-status"') < system_pos

    # System: log level, scheduler interval, poster cache dir.
    for field in ["log_level", "scheduler_interval_minutes", "asset_dir"]:
        assert system_pos < response.text.index(f'name="{field}"') < ui_pos

    # UI: library grouping, sidebar order.
    for field in ["library_group_by", "nav_order"]:
        assert response.text.index(f'name="{field}"') > ui_pos


def test_settings_page_shows_library_group_by_dropdown(client: TestClient):
    response = client.get("/settings")
    assert 'name="library_group_by"' in response.text
    assert '<option value="media_type" selected>' in response.text


def test_ui_settings_updates_library_group_by(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "library_group_by": "format",
            },
        )
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert '<option value="format" selected>' in response.text


def test_settings_page_shows_theme_dropdown(client: TestClient):
    response = client.get("/settings")
    assert 'name="theme"' in response.text
    assert '<option value="system" selected>' in response.text


def test_ui_settings_updates_theme(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={"log_level": "INFO", "scheduler_interval_minutes": 60, "asset_dir": "./assets", "theme": "dark"},
        )
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert '<option value="dark" selected>' in response.text


def test_wishlist_page_applies_theme_data_attribute(client: TestClient, session):
    scheduler.start_scheduler(60)
    try:
        services.update_settings(
            session, log_level="INFO", scheduler_interval_minutes=60, asset_dir="./assets", theme="dark"
        )
    finally:
        scheduler.shutdown_scheduler()

    response = client.get("/wishlist")
    html_tag = re.search(r"<html[^>]*>", response.text).group(0)
    assert 'data-theme="dark"' in html_tag


def test_wishlist_page_omits_theme_attribute_for_system_default(client: TestClient):
    response = client.get("/wishlist")
    html_tag = re.search(r"<html[^>]*>", response.text).group(0)
    assert "data-theme" not in html_tag


def test_settings_page_shows_grid_density_dropdown(client: TestClient):
    response = client.get("/settings")
    assert 'name="grid_density"' in response.text
    assert '<option value="comfy" selected>' in response.text


def test_ui_settings_updates_grid_density(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "grid_density": "compact",
            },
        )
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert '<option value="compact" selected>' in response.text


def test_wishlist_page_applies_compact_density_class(client: TestClient, session):
    scheduler.start_scheduler(60)
    try:
        services.update_settings(
            session, log_level="INFO", scheduler_interval_minutes=60, asset_dir="./assets", grid_density="compact"
        )
    finally:
        scheduler.shutdown_scheduler()

    response = client.get("/wishlist")
    body_tag = re.search(r"<body[^>]*>", response.text).group(0)
    assert "density-compact" in body_tag


def test_wishlist_page_omits_density_class_for_default_comfy(client: TestClient):
    response = client.get("/wishlist")
    body_tag = re.search(r"<body[^>]*>", response.text).group(0)
    assert "density-compact" not in body_tag


def test_settings_page_shows_scheduled_job_checkboxes(client: TestClient):
    response = client.get("/settings")
    backup_match = re.search(r'<input[^>]*value="backup_database"[^>]*>', response.text)
    maintain_match = re.search(r'<input[^>]*value="maintain_database"[^>]*>', response.text)
    cleanup_match = re.search(r'<input[^>]*value="cleanup_posters"[^>]*>', response.text)
    assert backup_match is not None and "checked" in backup_match.group(0)
    assert maintain_match is not None and "checked" in maintain_match.group(0)
    assert cleanup_match is not None and "checked" in cleanup_match.group(0)
    assert 'value="heartbeat"' not in response.text


def test_settings_page_omits_check_plex_row_when_plex_not_configured(client: TestClient):
    """Default test state (Plex not configured, via the autouse
    _no_real_library_clients fixture) - there's nothing to pause, so the
    row shouldn't render at all, not just appear unchecked."""
    response = client.get("/settings")
    assert 'value="check_plex"' not in response.text


def test_settings_page_shows_check_plex_row_when_plex_configured(client: TestClient, monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    response = client.get("/settings")
    check_plex_match = re.search(r'<input[^>]*value="check_plex"[^>]*>', response.text)
    assert check_plex_match is not None and "checked" in check_plex_match.group(0)


def test_ui_settings_can_disable_a_job(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "enabled_jobs": ["maintain_database"],
            },
        )
        assert scheduler.scheduler.get_job("backup_database").next_run_time is None
        assert scheduler.scheduler.get_job("maintain_database").next_run_time is not None
    finally:
        scheduler.shutdown_scheduler()

    backup_match = re.search(r'<input[^>]*value="backup_database"[^>]*>', response.text)
    maintain_match = re.search(r'<input[^>]*value="maintain_database"[^>]*>', response.text)
    assert "checked" not in backup_match.group(0)
    assert "checked" in maintain_match.group(0)


def test_ui_settings_disabling_all_jobs_omits_enabled_jobs_field_entirely(client: TestClient):
    """Unchecking every checkbox means the form submits no enabled_jobs
    key at all, not an empty one - every always-on job must end up disabled."""
    scheduler.start_scheduler(60)
    try:
        client.post(
            "/ui/settings",
            data={"log_level": "INFO", "scheduler_interval_minutes": 60, "asset_dir": "./assets"},
        )
        assert scheduler.scheduler.get_job("backup_database").next_run_time is None
        assert scheduler.scheduler.get_job("maintain_database").next_run_time is None
    finally:
        scheduler.shutdown_scheduler()


def test_settings_page_shows_per_job_cron_inputs(client: TestClient):
    response = client.get("/settings")
    assert 'name="backup_cron" value="0 3 * * *"' in response.text
    assert 'name="maintain_database_cron" value="0 3 * * *"' in response.text
    assert 'name="poster_cleanup_cron" value="0 3 * * *"' in response.text
    assert 'name="check_plex_cron"' not in response.text


def test_settings_page_shows_check_plex_cron_input_when_plex_configured(client: TestClient, monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    response = client.get("/settings")
    assert 'name="check_plex_cron" value="0 3 * * *"' in response.text


def test_settings_page_shows_every_before_heartbeat_only(client: TestClient):
    """heartbeat is the only field left on a fixed-unit interval (minutes) -
    check_plex/backup_database/etc. moved to full cron expressions, which
    don't have a single "Every" framing that fits any cron schedule."""
    response = client.get("/settings")
    assert response.text.count("Every") == 1


def test_settings_page_shows_next_run_time_when_scheduler_running(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.get("/settings")
    finally:
        scheduler.shutdown_scheduler()
    assert "Next run:" in response.text


def test_settings_page_shows_not_scheduled_when_scheduler_not_running(client: TestClient):
    """The TestClient fixture never runs the app's lifespan, so the
    scheduler isn't started for most tests - the page must render that
    gracefully instead of crashing on a missing job."""
    response = client.get("/settings")
    assert response.status_code == 200
    assert "Not scheduled" in response.text


def test_ui_settings_updates_check_plex_cron(client: TestClient, monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "check_plex_cron": "30 4 * * *",
                "enabled_jobs": ["check_plex", "backup_database"],
            },
        )
        job = scheduler.scheduler.get_job("check_plex")
        assert str(next(f for f in job.trigger.fields if f.name == "hour")) == "4"
        assert str(next(f for f in job.trigger.fields if f.name == "minute")) == "30"
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert 'name="check_plex_cron" value="30 4 * * *"' in response.text


def test_ui_settings_updates_backup_cron(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "backup_cron": "0 5 * * *",
                "enabled_jobs": ["backup_database"],
            },
        )
        job = scheduler.scheduler.get_job("backup_database")
        assert str(next(f for f in job.trigger.fields if f.name == "hour")) == "5"
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert 'name="backup_cron" value="0 5 * * *"' in response.text


def test_ui_settings_rejects_invalid_check_plex_cron(client: TestClient):
    response = client.post(
        "/ui/settings",
        data={
            "log_level": "INFO",
            "scheduler_interval_minutes": 60,
            "asset_dir": "./assets",
            "check_plex_cron": "not a cron expression",
        },
    )
    assert response.status_code == 422


def test_ui_settings_rejects_invalid_backup_cron(client: TestClient):
    response = client.post(
        "/ui/settings",
        data={
            "log_level": "INFO",
            "scheduler_interval_minutes": 60,
            "asset_dir": "./assets",
            "backup_cron": "99 3 * * *",
        },
    )
    assert response.status_code == 422


def test_ui_settings_updates_maintain_database_cron(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "maintain_database_cron": "0 4 * * *",
                "enabled_jobs": ["backup_database", "maintain_database"],
            },
        )
        job = scheduler.scheduler.get_job("maintain_database")
        assert str(next(f for f in job.trigger.fields if f.name == "hour")) == "4"
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert 'name="maintain_database_cron" value="0 4 * * *"' in response.text


def test_ui_settings_rejects_invalid_maintain_database_cron(client: TestClient):
    response = client.post(
        "/ui/settings",
        data={
            "log_level": "INFO",
            "scheduler_interval_minutes": 60,
            "asset_dir": "./assets",
            "maintain_database_cron": "99 3 * * *",
        },
    )
    assert response.status_code == 422


def test_ui_settings_updates_poster_cleanup_cron(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "poster_cleanup_cron": "0 4 * * *",
                "enabled_jobs": ["backup_database", "maintain_database", "cleanup_posters"],
            },
        )
        job = scheduler.scheduler.get_job("cleanup_posters")
        assert str(next(f for f in job.trigger.fields if f.name == "hour")) == "4"
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert 'name="poster_cleanup_cron" value="0 4 * * *"' in response.text


def test_ui_settings_rejects_invalid_poster_cleanup_cron(client: TestClient):
    response = client.post(
        "/ui/settings",
        data={
            "log_level": "INFO",
            "scheduler_interval_minutes": 60,
            "asset_dir": "./assets",
            "poster_cleanup_cron": "99 3 * * *",
        },
    )
    assert response.status_code == 422


def test_sidebar_links_are_not_draggable(client: TestClient):
    """The live sidebar itself must never be draggable - a held/dragged
    click during normal navigation must not be able to reorder it by
    accident. Reordering only happens deliberately, via the Settings page's
    own drag widget (see test_settings.py / the tests below)."""
    response = client.get("/wishlist")
    nav_links_match = re.search(r'<div id="nav-links">(.*?)</div>', response.text, re.DOTALL)
    assert nav_links_match is not None
    assert "draggable" not in nav_links_match.group(1)


def test_sidebar_renders_in_default_order(client: TestClient):
    response = client.get("/wishlist")
    assert (
        response.text.index('href="/wishlist"')
        < response.text.index('href="/library"')
        < response.text.index('href="/search"')
        < response.text.index('href="/settings"')
    )


def test_sidebar_renders_in_saved_custom_order(client: TestClient, session):
    scheduler.start_scheduler(60)
    try:
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir="./assets",
            nav_order=["search", "settings", "wishlist", "library"],
        )
    finally:
        scheduler.shutdown_scheduler()

    response = client.get("/wishlist")
    assert (
        response.text.index('href="/search"')
        < response.text.index('href="/settings"')
        < response.text.index('href="/wishlist"')
        < response.text.index('href="/library"')
    )


def test_settings_page_shows_nav_order_drag_widget(client: TestClient):
    response = client.get("/settings")
    widget_match = re.search(r'<ul[^>]*data-drag-list[^>]*>(.*?)</ul>', response.text, re.DOTALL)
    assert widget_match is not None
    widget_html = widget_match.group(1)
    for nav_id in ["wishlist", "library", "search", "settings"]:
        assert f'data-nav-id="{nav_id}"' in widget_html
    assert 'name="nav_order"' in response.text
    assert 'value="wishlist,library,search,settings"' in response.text


def test_ui_settings_updates_nav_order(client: TestClient):
    scheduler.start_scheduler(60)
    try:
        response = client.post(
            "/ui/settings",
            data={
                "log_level": "INFO",
                "scheduler_interval_minutes": 60,
                "asset_dir": "./assets",
                "nav_order": "search,settings,wishlist,library",
            },
        )
    finally:
        scheduler.shutdown_scheduler()
    assert response.status_code == 200
    assert 'value="search,settings,wishlist,library"' in response.text

    sidebar = client.get("/wishlist")
    assert sidebar.text.index('href="/search"') < sidebar.text.index('href="/library"')


def test_ui_settings_rejects_incomplete_nav_order(client: TestClient):
    response = client.post(
        "/ui/settings",
        data={
            "log_level": "INFO",
            "scheduler_interval_minutes": 60,
            "asset_dir": "./assets",
            "nav_order": "search,settings,wishlist",
        },
    )
    assert response.status_code == 422


def test_sidebar_includes_library_link_between_wishlist_and_search(client: TestClient):
    response = client.get("/wishlist")
    assert (
        response.text.index('href="/wishlist"')
        < response.text.index('href="/library"')
        < response.text.index('href="/search"')
    )


def test_sidebar_active_link_highlighting(client: TestClient):
    for path, expected_label in [
        ("/wishlist", "Wishlist"),
        ("/library", "Library"),
        ("/search", "Search"),
        ("/settings", "Settings"),
    ]:
        response = client.get(path)
        match = re.search(r'<a class="nav-link active"[^>]*>([^<]+)</a>', response.text)
        assert match is not None, f"no active nav-link found on {path}"
        assert match.group(1) == expected_label


def test_search_page_input_has_name_query(client: TestClient):
    response = client.get("/search")
    match = re.search(r'<input[^>]*hx-target="#search-results"[^>]*>', response.text)
    assert match is not None, "search page input not found"
    assert 'name="query"' in match.group(0)


def test_search_page_has_media_type_dropdown(client: TestClient):
    response = client.get("/search")
    match = re.search(r'<select name="media_type"[^>]*>.*?</select>', response.text, re.DOTALL)
    assert match is not None, "media_type dropdown not found"
    assert 'value="movie"' in match.group(0)
    assert 'value="tv"' in match.group(0)
    assert 'value="all"' in match.group(0)


def test_search_page_media_type_defaults_to_all_selected(client: TestClient):
    response = client.get("/search")
    match = re.search(r'<select name="media_type"[^>]*>.*?</select>', response.text, re.DOTALL)
    assert 'value="all" selected' in match.group(0)


def test_search_page_media_type_reflects_url_param(client: TestClient):
    response = client.get("/search", params={"media_type": "tv"})
    match = re.search(r'<select name="media_type"[^>]*>.*?</select>', response.text, re.DOTALL)
    assert 'value="tv" selected' in match.group(0)
    assert 'value="all" selected' not in match.group(0)


def test_ui_search_movie_only(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.get("/ui/search", params={"query": "Dune", "media_type": "movie"})
    assert response.status_code == 200
    assert "Dune: Part Two" in response.text
    assert "Breaking Bad" not in response.text


def test_ui_search_tv_only(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.get("/ui/search", params={"query": "Breaking Bad", "media_type": "tv"})
    assert response.status_code == 200
    assert "Breaking Bad" in response.text
    assert 'hx-vals=\'{"tmdb_id": 1396, "media_type": "tv"}\'' in response.text


def test_ui_search_defaults_to_all_media_types(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.get("/ui/search", params={"query": "Dune"})
    assert response.status_code == 200
    assert 'hx-vals=\'{"tmdb_id": 693134, "media_type": "movie"}\'' in response.text


def test_ui_search_all_combines_movies_and_tv(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")

    def multi_fake(url, **kwargs):
        if "/search/multi" in url:
            return FakeResponse(
                200,
                {
                    "results": [
                        {**DUNE_PART_TWO, "media_type": "movie"},
                        {**BREAKING_BAD, "media_type": "tv"},
                    ]
                },
            )
        return FakeResponse(200, {})

    monkeypatch.setattr(tmdb.httpx, "get", multi_fake)

    response = client.get("/ui/search", params={"query": "d"})
    assert "Dune: Part Two" in response.text
    assert "Breaking Bad" in response.text


def test_search_result_dom_ids_disambiguate_movie_vs_tv_with_shared_tmdb_id(client: TestClient, monkeypatch):
    """A movie and a TV show can share the same numeric TMDB id, so both
    results appearing together needs distinct HTML element ids."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")

    def multi_fake(url, **kwargs):
        if "/search/multi" in url:
            return FakeResponse(
                200,
                {
                    "results": [
                        {"id": 1396, "title": "Movie With Shared Id", "media_type": "movie"},
                        {**BREAKING_BAD, "media_type": "tv"},
                    ]
                },
            )
        return FakeResponse(200, {})

    monkeypatch.setattr(tmdb.httpx, "get", multi_fake)

    response = client.get("/ui/search", params={"query": "shared"})
    assert 'id="search-result-movie-1396"' in response.text
    assert 'id="search-result-tv-1396"' in response.text


def test_movie_and_tv_with_shared_tmdb_id_have_independent_wishlist_state(client: TestClient, monkeypatch):
    """Adding the movie half of a shared-tmdb_id pair must not make the TV
    half look like it's on the wishlist too, and vice versa."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"id": 1396, "title": "Movie With Shared Id"}))
    client.post("/ui/media-items", data={"tmdb_id": 1396})

    def multi_fake(url, **kwargs):
        if "/search/multi" in url:
            return FakeResponse(
                200,
                {
                    "results": [
                        {"id": 1396, "title": "Movie With Shared Id", "media_type": "movie"},
                        {**BREAKING_BAD, "media_type": "tv"},
                    ]
                },
            )
        return FakeResponse(200, {})

    monkeypatch.setattr(tmdb.httpx, "get", multi_fake)

    response = client.get("/ui/search", params={"query": "shared"})
    assert 'hx-delete="/ui/media-items/1"' in response.text
    assert 'hx-vals=\'{"tmdb_id": 1396, "media_type": "tv"}\'' in response.text


def test_ui_add_media_item_with_media_type_tv(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.post("/ui/media-items", data={"tmdb_id": 1396, "media_type": "tv"})
    assert response.status_code == 200
    assert "Breaking Bad" in response.text
    assert 'id="search-result-tv-1396"' in response.text


def test_wishlist_shows_empty_message_when_no_movies(client: TestClient):
    response = client.get("/wishlist")
    assert "Your wishlist is empty" in response.text


def test_search_shows_no_results_message(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": []}))

    response = client.get("/ui/search", params={"query": "Nonexistent Movie"})
    assert 'No results for "Nonexistent Movie"' in response.text


def test_search_shows_add_button_when_not_on_wishlist(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.get("/ui/search", params={"query": "Dune"})
    assert response.status_code == 200
    assert 'hx-post="/ui/media-items"' in response.text
    assert "hx-delete" not in response.text


def test_search_result_buttons_never_target_wishlist_directly(client: TestClient, monkeypatch):
    """Regression test: the Add/Remove buttons used to hx-target="#wishlist",
    an element that only exists on the Wishlist page (/). On any other page
    (e.g. /search, where these buttons actually live) htmx can't find that
    target and throws htmx:targetError without ever sending the request —
    silently breaking Add/Remove everywhere except the Wishlist page itself."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.get("/ui/search", params={"query": "Dune"})
    assert 'hx-target="#wishlist"' not in response.text
    assert 'hx-target="this"' in response.text


def test_wishlist_shows_mark_owned_button_when_not_owned(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    client.post("/ui/media-items", data={"tmdb_id": 693134})

    response = client.get("/wishlist")
    assert 'hx-post="/ui/media-items/1/owned"' in response.text
    assert 'hx-vals=\'{"owned": true}\'' in response.text


def test_wishlist_shows_in_library_badge_when_in_library(client: TestClient, session):
    item = MediaItem(title="Dune: Part Two", tmdb_id=693134, in_library=True)
    session.add(item)
    session.commit()

    response = client.get("/wishlist")
    assert "In Library" in response.text


def test_wishlist_hides_in_library_badge_when_not_in_library(client: TestClient, session):
    item = MediaItem(title="Dune: Part Two", tmdb_id=693134, in_library=False)
    session.add(item)
    session.commit()

    response = client.get("/wishlist")
    assert "In Library" not in response.text


def test_ui_toggle_owned_marks_and_unmarks(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    client.post("/ui/media-items", data={"tmdb_id": 693134})

    mark_response = client.post("/ui/media-items/1/owned", data={"owned": "true"})
    assert mark_response.status_code == 200
    assert 'hx-vals=\'{"owned": false}\'' in mark_response.text

    wishlist = client.get("/wishlist")
    assert 'hx-vals=\'{"owned": false}\'' in wishlist.text

    unmark_response = client.post("/ui/media-items/1/owned", data={"owned": "false"})
    assert 'hx-vals=\'{"owned": true}\'' in unmark_response.text


def test_wishlist_shows_poster_image_when_poster_path_present(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 1, "title": "Has Poster", "release_date": "2020-01-01", "poster_path": "/p.jpg"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))
    client.post("/media-items", json={"tmdb_id": 1})

    response = client.get("/wishlist")
    assert '<img class="poster" src="/posters/p.jpg"' in response.text
    assert '<div class="poster-placeholder">' not in response.text


def test_wishlist_shows_placeholder_when_no_poster_path(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 2, "title": "No Poster", "release_date": "2020-01-01", "poster_path": None}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))
    client.post("/media-items", json={"tmdb_id": 2})

    response = client.get("/wishlist")
    assert '<div class="poster-placeholder">No Poster</div>' in response.text
    assert "<img" not in response.text


def test_get_poster_serves_cached_image(client: TestClient, tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "POSTER_DIR", tmp_path)
    (tmp_path / "cached.jpg").write_bytes(b"cached-bytes")

    response = client.get("/posters/cached.jpg")

    assert response.status_code == 200
    assert response.content == b"cached-bytes"


def test_get_poster_fetches_from_tmdb_when_not_cached(client: TestClient, tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "POSTER_DIR", tmp_path)
    monkeypatch.setattr(posters.httpx, "get", lambda *a, **k: FakeTmdbImageResponse(200, b"fresh-bytes"))

    response = client.get("/posters/fresh.jpg")

    assert response.status_code == 200
    assert response.content == b"fresh-bytes"
    assert (tmp_path / "fresh.jpg").read_bytes() == b"fresh-bytes"


def test_get_poster_returns_404_when_tmdb_unreachable_and_not_cached(client: TestClient, tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "POSTER_DIR", tmp_path)

    def raise_connect_error(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(posters.httpx, "get", raise_connect_error)

    response = client.get("/posters/unreachable.jpg")

    assert response.status_code == 404


def test_wishlist_page_still_200s_when_tmdb_unreachable(client: TestClient, monkeypatch):
    """TMDB must never be a hard dependency for loading the wishlist page
    itself (docs/Posters.md) - rendering never calls TMDB at all (posters
    are fetched lazily by the browser hitting /posters, not during page
    render)."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")

    def raise_connect_error(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(tmdb.httpx, "get", raise_connect_error)

    response = client.get("/wishlist")
    assert response.status_code == 200


def test_add_then_search_shows_remove_button(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    add_response = client.post("/ui/media-items", data={"tmdb_id": 693134})
    assert add_response.status_code == 200
    # The add response includes an out-of-band update flipping the search card too.
    assert 'id="search-result-movie-693134"' in add_response.text
    assert "hx-delete" in add_response.text
    # ...and a second out-of-band update to the wishlist grid itself, applied
    # only if #wishlist exists on the current page.
    assert '<div id="wishlist" hx-swap-oob="innerHTML">' in add_response.text
    assert "Dune: Part Two" in add_response.text

    search_response = client.get("/ui/search", params={"query": "Dune"})
    assert 'hx-delete="/ui/media-items/1"' in search_response.text
    assert "hx-post" not in search_response.text


def test_delete_then_search_shows_add_button_again(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    client.post("/ui/media-items", data={"tmdb_id": 693134})

    delete_response = client.delete("/ui/media-items/1")
    assert delete_response.status_code == 200
    assert 'id="search-result-movie-693134"' in delete_response.text
    assert 'hx-post="/ui/media-items"' in delete_response.text
    assert '<div id="wishlist" hx-swap-oob="innerHTML">' in delete_response.text

    search_response = client.get("/ui/search", params={"query": "Dune"})
    assert 'hx-post="/ui/media-items"' in search_response.text
    assert "hx-delete" not in search_response.text


def test_add_from_search_then_wishlist_page_renders_cleanly(client: TestClient, monkeypatch):
    """Adding a movie from the Search page updates the wishlist via an
    out-of-band swap containing plain _media_items.html markup. Confirms that
    fragment never leaks search-result-item markup (ids, hx-swap-oob) into
    the wishlist page's own rendering afterward."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    client.post("/ui/media-items", data={"tmdb_id": 693134})

    response = client.get("/wishlist")
    assert response.status_code == 200
    assert "Dune: Part Two" in response.text
    assert "search-result-" not in response.text
    assert "hx-swap-oob" not in response.text


def test_wishlist_page_remove_button_does_not_target_wishlist_directly(client: TestClient, monkeypatch):
    """The Wishlist page's own Remove button previously relied on hx-target="#wishlist"
    to re-render the list. It's switched to the same this/none + out-of-band
    pattern as the search-result buttons, for consistency and so the fix
    above doesn't leave two different targeting strategies in the codebase.
    (The sort dropdown legitimately does hx-target="#wishlist" - it lives on
    this same page, unlike the Add/Remove buttons which are reused elsewhere.)"""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    client.post("/ui/media-items", data={"tmdb_id": 693134})

    response = client.get("/wishlist")
    match = re.search(r'<button[^>]*>Remove</button>', response.text)
    assert match is not None
    assert 'hx-target="#wishlist"' not in match.group(0)
    assert 'hx-target="this"' in match.group(0)


def test_settings_page_shows_run_now_button_per_job(client: TestClient):
    response = client.get("/settings")
    for job_id in ("backup_database", "maintain_database", "cleanup_posters"):
        assert f'hx-post="/ui/settings/jobs/{job_id}/run"' in response.text
    assert "/ui/settings/jobs/check_plex/run" not in response.text


def test_settings_page_shows_check_plex_run_now_button_when_plex_configured(client: TestClient, monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    response = client.get("/settings")
    assert 'hx-post="/ui/settings/jobs/check_plex/run"' in response.text


def test_run_now_button_does_not_submit_the_settings_form(client: TestClient):
    """It sits inside the Settings <form> - a default (submit) button would
    also save the whole form."""
    response = client.get("/settings")
    button = re.search(r'<button[^>]*hx-post="/ui/settings/jobs/backup_database/run"[^>]*>', response.text)
    assert button is not None and 'type="button"' in button.group(0)


def test_ui_run_job_now_runs_the_job(client: TestClient, monkeypatch):
    calls = []
    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", lambda: calls.append("ran"))

    response = client.post("/ui/settings/jobs/backup_database/run")

    assert response.status_code == 200
    assert calls == ["ran"]
    assert "Done" in response.text


def test_ui_run_job_now_shows_a_failure_instead_of_a_500(client: TestClient, monkeypatch, caplog):
    def boom():
        raise RuntimeError("disk full")

    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", boom)

    response = client.post("/ui/settings/jobs/backup_database/run")

    assert response.status_code == 200
    assert "Failed" in response.text
    assert "disk full" in caplog.text


@pytest.mark.parametrize("job_id", ["heartbeat", "not_a_job", "check_plex"])
def test_ui_run_job_now_404s_for_a_job_that_isnt_configured_and_toggleable(client: TestClient, job_id):
    response = client.post(f"/ui/settings/jobs/{job_id}/run")
    assert response.status_code == 404


def _wishlist_oob_part(html: str) -> str:
    """Just the #wishlist out-of-band swap from a response that may also
    carry other OOB fragments (e.g. #library)."""
    start = html.index('<div id="wishlist" hx-swap-oob="innerHTML">')
    end = html.find('<div id="library"', start)
    return html[start:end if end != -1 else len(html)]


def test_wishlist_page_shows_owned_items_by_default(client: TestClient, session):
    session.add(MediaItem(title="Owned Movie", tmdb_id=1, owned=True))
    session.add(MediaItem(title="Wanted Movie", tmdb_id=2))
    session.commit()

    response = client.get("/wishlist")
    assert "Owned Movie" in response.text
    assert "Wanted Movie" in response.text


def test_wishlist_page_hide_owned_excludes_owned_items(client: TestClient, session):
    session.add(MediaItem(title="Owned Movie", tmdb_id=1, owned=True))
    session.add(MediaItem(title="Wanted Movie", tmdb_id=2))
    session.commit()

    response = client.get("/wishlist?hide_owned=1")
    assert "Owned Movie" not in response.text
    assert "Wanted Movie" in response.text


def test_wishlist_page_hide_owned_keeps_in_library_but_unowned_items(client: TestClient, session):
    """owned and in_library are independent - hiding owned must not also
    hide something that's only in Plex/Jellyfin."""
    session.add(MediaItem(title="Streamed Only", tmdb_id=1, in_library=True))
    session.commit()

    response = client.get("/wishlist?hide_owned=1")
    assert "Streamed Only" in response.text


def test_wishlist_page_hide_owned_combines_with_sort(client: TestClient, session):
    session.add(MediaItem(title="Zebra", tmdb_id=1))
    session.add(MediaItem(title="Apple", tmdb_id=2))
    session.add(MediaItem(title="Mango", tmdb_id=3, owned=True))
    session.commit()

    response = client.get("/wishlist?sort=title&hide_owned=1", headers={"HX-Request": "true"})
    assert "Mango" not in response.text
    assert response.text.index("Apple") < response.text.index("Zebra")


def test_wishlist_page_hide_owned_checkbox_reflects_selection(client: TestClient):
    unchecked = re.search(r'<input[^>]*name="hide_owned"[^>]*>', client.get("/wishlist").text)
    checked = re.search(r'<input[^>]*name="hide_owned"[^>]*>', client.get("/wishlist?hide_owned=1").text)
    assert unchecked is not None and "checked" not in unchecked.group(0)
    assert checked is not None and "checked" in checked.group(0)


def test_wishlist_sort_and_hide_owned_controls_submit_together(client: TestClient):
    """Both controls live in one htmx GET form, so changing either sends
    both - and the pushed URL keeps both, safe to reload."""
    response = client.get("/wishlist")
    form = re.search(r'<form[^>]*hx-get="/wishlist"[^>]*>(?:(?!</form>).)*</form>', response.text, re.S)
    assert form is not None
    assert 'hx-push-url="true"' in form.group(0)
    assert 'name="sort"' in form.group(0)
    assert 'name="hide_owned"' in form.group(0)


def test_mark_owned_wishlist_refresh_respects_hide_owned_from_current_url(client: TestClient, session):
    item = MediaItem(title="Soon Owned", tmdb_id=1)
    session.add(item)
    session.commit()

    response = client.post(
        f"/ui/media-items/{item.id}/owned",
        data={"owned": "true"},
        headers={"HX-Current-URL": "http://testserver/wishlist?hide_owned=1"},
    )
    assert "Soon Owned" not in _wishlist_oob_part(response.text)


def test_mark_owned_wishlist_refresh_keeps_owned_item_without_filter(client: TestClient, session):
    item = MediaItem(title="Soon Owned", tmdb_id=1)
    session.add(item)
    session.commit()

    response = client.post(
        f"/ui/media-items/{item.id}/owned",
        data={"owned": "true"},
        headers={"HX-Current-URL": "http://testserver/wishlist"},
    )
    assert "Soon Owned" in _wishlist_oob_part(response.text)


def test_mark_owned_wishlist_refresh_respects_sort_from_current_url(client: TestClient, session):
    apple = MediaItem(title="Apple", tmdb_id=1, added_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    zebra = MediaItem(title="Zebra", tmdb_id=2, added_at=datetime(2026, 1, 2, tzinfo=timezone.utc))
    session.add(apple)
    session.add(zebra)
    session.commit()

    response = client.post(
        f"/ui/media-items/{apple.id}/owned",
        data={"owned": "true"},
        headers={"HX-Current-URL": "http://testserver/wishlist?sort=title"},
    )
    oob = _wishlist_oob_part(response.text)
    assert oob.index("Apple") < oob.index("Zebra")


def test_wishlist_shows_tv_badge_on_tv_items_only(client: TestClient, session):
    session.add(MediaItem(title="Dune: Part Two", tmdb_id=693134, media_type="movie"))
    session.add(MediaItem(title="Breaking Bad", tmdb_id=1396, media_type="tv"))
    session.commit()

    response = client.get("/wishlist")
    assert response.text.count('class="media-type-badge"') == 1
    breaking_bad_card = re.search(r'<li class="poster-card">(?:(?!</li>).)*Breaking Bad', response.text, re.S)
    assert breaking_bad_card is not None and 'class="media-type-badge"' in breaking_bad_card.group(0)


def test_library_shows_tv_badge_on_owned_tv_items(client: TestClient, session):
    session.add(MediaItem(title="Breaking Bad", tmdb_id=1396, media_type="tv", owned=True))
    session.commit()

    response = client.get("/library")
    assert 'class="media-type-badge"' in response.text


def test_search_results_show_tv_badge_on_tv_results_only(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")

    def multi_fake(url, **kwargs):
        if "/search/multi" in url:
            return FakeResponse(
                200,
                {
                    "results": [
                        {**DUNE_PART_TWO, "media_type": "movie"},
                        {**BREAKING_BAD, "media_type": "tv"},
                    ]
                },
            )
        return FakeResponse(200, {})

    monkeypatch.setattr(tmdb.httpx, "get", multi_fake)

    response = client.get("/ui/search", params={"query": "b"})
    assert response.text.count('class="media-type-badge"') == 1
    tv_card = re.search(r'<li id="search-result-tv-1396"(?:(?!</li>).)*', response.text, re.S)
    assert tv_card is not None and 'class="media-type-badge"' in tv_card.group(0)
