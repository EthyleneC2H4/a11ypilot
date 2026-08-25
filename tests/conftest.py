"""共享 fixtures。"""

from __future__ import annotations

import pytest

from a11ypilot.fake_browser import BrowserState, FakeBrowser


@pytest.fixture()
def browser() -> FakeBrowser:
    return FakeBrowser(BrowserState())


@pytest.fixture()
def flaky_browser() -> FakeBrowser:
    """首次点击 'Add to cart' 必失败（一次性故障注入）。"""
    return FakeBrowser(BrowserState(fail_once={"Add to cart"}))
