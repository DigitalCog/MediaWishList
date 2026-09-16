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
    page.click('.settings-form button[type="submit"]')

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
    page.click('.settings-form button[type="submit"]')

    page.goto(f"{live_server}/wishlist")
    expect(page.locator("body")).to_have_class("density-compact")
