"""FakeBrowser：确定性站点图、一次性故障注入、快照记录。"""

from __future__ import annotations

import pytest

from a11ypilot.fake_browser import BrowserState, FakeBrowser
from a11ypilot.obs import find_ref, parse_snapshot


def test_navigation_flow_is_deterministic(browser):
    kind, snap = browser.goto("search")
    ref = find_ref(snap, "Wireless Mouse M100")
    browser.click(ref)
    assert browser.state.page == "item"
    add = find_ref(browser.snapshot(), "Add to cart")
    kind2, _ = browser.click(add)
    assert kind == kind2 == "snapshot"
    assert browser.state.cart == ["Wireless Mouse M100"]


def test_unknown_page_yields_error_observation(browser):
    kind, text = browser.goto("nonexistent")
    assert kind == "error" and text.startswith("ERROR:")


def test_click_detached_ref_errors(browser):
    kind, text = browser.click("e99")
    assert kind == "error" and "detached" in text


def test_fail_once_injection_fails_then_recovers(flaky_browser):
    flaky_browser.goto("search")
    _, snap = flaky_browser.click(find_ref(flaky_browser.snapshot(), "Wireless Mouse M100"))
    add_ref = find_ref(snap, "Add to cart")
    kind1, text1 = flaky_browser.click(add_ref)
    assert kind1 == "error" and "detached while clicking" in text1
    assert flaky_browser.state.cart == []            # 副作用未发生
    kind2, _ = flaky_browser.click(add_ref)
    assert kind2 == "snapshot"
    assert flaky_browser.state.cart == ["Wireless Mouse M100"]  # 第二次成功


def test_place_order_requires_email(browser):
    browser.goto("search")
    browser.click(find_ref(browser.last_snapshot_text, "Wireless Mouse M100"))
    browser.click(find_ref(browser.last_snapshot_text, "Add to cart"))
    browser.goto("cart")
    browser.click(find_ref(browser.last_snapshot_text, "Checkout"))
    po = find_ref(browser.last_snapshot_text, "Place order")
    kind, text = browser.click(po)
    assert kind == "error" and "email required" in text
    browser.type_text(find_ref(browser.last_snapshot_text, "email"), "a@b.c")
    kind2, _ = browser.click(po)
    assert kind2 == "snapshot"
    assert browser.state.order_id and browser.state.order_id.startswith("ORD-")


def test_order_id_deterministic_across_instances():
    ids = set()
    for _ in range(2):
        b = FakeBrowser(BrowserState())
        b.goto("checkout")
        b.type_text(find_ref(b.last_snapshot_text, "email"), "same@b.c")
        b.click(find_ref(b.last_snapshot_text, "Place order"))
        ids.add(b.state.order_id)
    assert len(ids) == 1


def test_type_into_non_editable_errors(browser):
    kind, text = browser.type_text(find_ref(browser.snapshot(), "Search products"), "hi")
    assert kind == "error" and "not editable" in text


def test_snapshot_records_last_state(browser):
    s1 = browser.snapshot()
    browser.goto("promo")
    s2 = parse_snapshot(browser.last_snapshot_text)
    assert s1 != browser.last_snapshot_text
    assert s2.url.endswith("/promo")


@pytest.mark.parametrize("page", ["home", "search", "promo", "item", "cart",
                                  "checkout", "confirm"])
def test_all_pages_render_with_url_anchor(page):
    b = FakeBrowser(BrowserState())
    b.goto(page)
    assert b.last_snapshot_text.startswith("URL: https://shop.local/")
