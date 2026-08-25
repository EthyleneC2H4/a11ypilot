"""Browser 协议（Phase A 冻结）：FakeBrowser 侧的一致性检查（离线）。"""

from __future__ import annotations

from a11ypilot.browser import Browser
from a11ypilot.fake_browser import BrowserState, FakeBrowser


def test_fake_browser_conforms_to_protocol(browser):
    assert isinstance(browser, Browser)


def test_fake_browser_order_placed_transition():
    b = FakeBrowser(BrowserState())
    assert b.order_placed() is False
    b.goto("checkout")
    b.type_text(_ref_of(b, "email"), "a@b.c")
    b.click(_ref_of(b, "Place order"))
    assert b.order_placed() is True


def test_fake_browser_close_is_noop(browser):
    browser.close()  # 不抛异常即通过


def _ref_of(b: FakeBrowser, name: str) -> str:
    from a11ypilot.obs import find_ref

    ref = find_ref(b.last_snapshot_text, name)
    assert ref is not None, f"{name} 应可 grounding"
    return ref
