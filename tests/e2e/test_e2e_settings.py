"""
Browser-driven (Playwright) tests for behavior that's client-side JS with no
server-testable surface of its own - specifically the Settings page's
sidebar-order drag widget. See tests/conftest.py's live_server fixture for
why this needs a real HTTP server rather than TestClient, and the pytest-playwright
plugin's `page` fixture for browser/page setup.

Everything else in this app is covered by the regular request/response-level
tests (test_web.py etc.) - reach for a browser test only when the behavior
genuinely can't be observed any other way.
"""
from playwright.sync_api import expect


def _save_settings(page):
    """Clicks Save and waits for its htmx POST to finish. Navigating away
    straight after the click would otherwise race the request - the
    browser cancels it and the setting never gets saved."""
    with page.expect_response(lambda r: r.url.endswith("/ui/settings") and r.request.method == "POST"):
        page.click('.settings-form button[type="submit"]')


def test_drag_reorder_nav_order_in_settings_persists_to_sidebar(page, live_server):
    page.goto(f"{live_server}/settings")

    search_item = page.locator('[data-nav-id="search"]')
    wishlist_item = page.locator('[data-nav-id="wishlist"]')
    hidden_input = page.locator('input[name="nav_order"]')

    expect(hidden_input).to_have_value("wishlist,library,search,settings")

    # Drop near the top of the wishlist item so the dragged item lands
    # before it, not after (see base.html's dragover handler: before/after
    # is decided by which half of the target the pointer is over).
    search_item.drag_to(wishlist_item, target_position={"x": 10, "y": 2})
    expect(hidden_input).to_have_value("search,wishlist,library,settings")

    page.click('.settings-form button[type="submit"]')
    # The htmx swap re-renders #settings-form (including a fresh hidden
    # input) from the persisted value - this also confirms the reorder
    # survived the round trip to the DB, not just the in-page drag.
    expect(hidden_input).to_have_value("search,wishlist,library,settings")

    page.goto(f"{live_server}/wishlist")
    nav_links = page.locator("#nav-links a")
    expect(nav_links.nth(0)).to_have_attribute("href", "/search")
    expect(nav_links.nth(1)).to_have_attribute("href", "/wishlist")
    expect(nav_links.nth(2)).to_have_attribute("href", "/library")
    expect(nav_links.nth(3)).to_have_attribute("href", "/settings")


def test_sidebar_links_do_not_have_draggable_attribute_in_browser(page, live_server):
    """Regression for the original accidental-drag complaint: the live
    sidebar's own links must not be draggable, only the Settings-page
    widget's list items."""
    page.goto(f"{live_server}/wishlist")
    nav_links = page.locator("#nav-links a")
    for i in range(4):
        expect(nav_links.nth(i)).not_to_have_attribute("draggable", "true")


def test_theme_select_applies_live_before_save(page, live_server):
    """Per user: changing the Theme dropdown should be visible immediately
    (to "test" it), not only after Save - Save is what makes it stick
    across reloads/other pages, not what makes it visible at all."""
    page.goto(f"{live_server}/settings")
    html = page.locator("html")
    expect(html).not_to_have_attribute("data-theme", "dark")

    page.select_option("#theme", "dark")
    expect(html).to_have_attribute("data-theme", "dark")

    page.select_option("#theme", "light")
    expect(html).to_have_attribute("data-theme", "light")

    page.select_option("#theme", "system")
    expect(html).not_to_have_attribute("data-theme", "light")
    expect(html).not_to_have_attribute("data-theme", "dark")


def test_theme_selection_persists_after_save_and_reload(page, live_server):
    page.goto(f"{live_server}/settings")
    page.select_option("#theme", "dark")
    _save_settings(page)

    page.goto(f"{live_server}/wishlist")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")


def test_grid_density_select_applies_live_before_save(page, live_server):
    page.goto(f"{live_server}/settings")
    body = page.locator("body")
    expect(body).not_to_have_class("density-compact")

    page.select_option("#grid_density", "compact")
    expect(body).to_have_class("density-compact")

    page.select_option("#grid_density", "comfy")
    expect(body).not_to_have_class("density-compact")


def test_grid_density_selection_persists_after_save_and_reload(page, live_server):
    page.goto(f"{live_server}/settings")
    page.select_option("#grid_density", "compact")
    _save_settings(page)

    page.goto(f"{live_server}/wishlist")
    expect(page.locator("body")).to_have_class("density-compact")


def _poster_grid_column_width(page) -> int:
    poster_grid = page.locator(".poster-grid").first
    return poster_grid.evaluate("el => parseInt(getComputedStyle(el).gridTemplateColumns.split(' ')[0])")


def test_compact_density_actually_shrinks_poster_grid_columns(page, live_server):
    """Regression: density-compact was landing on <body> correctly, but its
    CSS rule only tweaked padding/font-size, never grid-template-columns -
    so comfy and compact rendered as visually identical (caught by the
    user looking at it, not by test_wishlist_page_applies_compact_density_
    class/test_grid_density_select_applies_live_before_save above, since
    those only assert the class name is present, not what its rule does).
    This checks the real computed column width instead."""
    page.goto(f"{live_server}/wishlist")
    comfy_width = _poster_grid_column_width(page)

    page.goto(f"{live_server}/settings")
    page.select_option("#grid_density", "compact")
    _save_settings(page)

    page.goto(f"{live_server}/wishlist")
    compact_width = _poster_grid_column_width(page)

    # A plain "<" isn't strict enough: even an earlier buggy version of
    # this rule (gap/padding tweaks only, no grid-template-columns change)
    # produced a ~15% narrower column as an incidental side effect of the
    # smaller gap (fewer/wider gaps -> auto-fill fits one more column ->
    # the 1fr remainder splits thinner per column) - satisfying "<" without
    # the fix actually mattering. --density-scale (base.html) now derives
    # every poster-card dimension - grid column width, gaps, padding,
    # button sizing - from one CSS variable via calc(), so a real density
    # change produces a clearly bigger, proportional reduction across the
    # whole card. (0.8 here is this test's own tolerance, not read from
    # --density-scale - they're independent and happen to share a value.)
    assert compact_width <= comfy_width * 0.8, (
        f"compact ({compact_width}px) isn't meaningfully narrower than comfy "
        f"({comfy_width}px) - a small difference here can be an accidental "
        f"side effect of gap/padding changes, not an actual density change"
    )


def test_next_run_time_is_localized_by_js(page, live_server):
    """The server only ever knows its own timezone - localizeTimes()
    (base.html) rewrites each <time data-iso> element's text using the
    browser's own locale/timezone via toLocaleString(), rather than
    leaving the raw ISO string (or a server-timezone-only rendering) on
    the page. live_server runs the app's real lifespan, so the scheduler
    is actually running and each job has a real next_run_time."""
    page.goto(f"{live_server}/settings")
    time_el = page.locator("time.local-time").first
    iso = time_el.get_attribute("data-iso")
    assert iso

    text = time_el.inner_text()
    assert text != iso
    assert "Not scheduled" not in text
