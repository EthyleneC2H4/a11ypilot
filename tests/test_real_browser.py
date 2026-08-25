"""Phase A 冒烟测试：真浏览器通路（本地 mock 店面，file:// 零网络）。

默认不跑（pyproject addopts 排除）；手动触发：
    uv run pytest -q -m real_browser
需要 chromium：uv run playwright install chromium
"""

from __future__ import annotations

import pytest

from a11ypilot.browser import Browser
from a11ypilot.compressor import HistoryCompressor
from a11ypilot.harness import LONG_TASK_PLAN
from a11ypilot.loop import ScriptedPolicy, run_task
from a11ypilot.obs import find_ref
from a11ypilot.playwright_browser import SHOP_DIR, PlaywrightBrowser

pw = pytest.importorskip("playwright.sync_api")

pytestmark = [
    pytest.mark.real_browser,
    pytest.mark.skipif(not SHOP_DIR.exists(), reason="examples/shop 不存在"),
]


@pytest.fixture()
def real_browser():
    with pw.sync_playwright() as p:
        try:
            b = PlaywrightBrowser(sync_playwright=p)
        except Exception as exc:     # B2：chromium 二进制缺失/损坏 → SKIP 而非 ERROR
            pytest.skip(f"chromium 不可用（uv run playwright install chromium）: {exc}")
        yield b
        b.close()


def _launch_or_skip():
    """独立启动浏览器的测试共用：环境不可用一律 skip（B2 降级语义）。"""
    mgr = pw.sync_playwright().start()
    try:
        return PlaywrightBrowser(sync_playwright=mgr), mgr
    except Exception as exc:
        mgr.stop()
        pytest.skip(f"chromium 不可用（uv run playwright install chromium）: {exc}")


def test_conforms_to_browser_protocol(real_browser):
    assert isinstance(real_browser, Browser)


def test_snapshot_has_url_anchor_and_refs(real_browser):
    kind, text = real_browser.goto("home")
    assert kind == "snapshot"
    assert text.startswith("URL: file://")
    assert "[ref=e" in text


def test_fifteen_step_checkout_passes_on_real_browser(real_browser):
    """DoD：同一 15 步下单任务在真浏览器跑通（与 Fake 双轨对齐）。

    预算放大到 1200：真实 aria snapshot（YAML 全树）比 Fake 回放文本长，
    450 收紧口径是 Fake 套件的实验参数；真浏览器侧验证机制等价性
    （压缩不溢出、订单成立、零锚点丢失），非复刻 Fake 的数字。
    """
    res = run_task(
        real_browser,
        ScriptedPolicy(list(LONG_TASK_PLAN)),
        task_name="long-checkout-15",
        budget_tokens=1200,
        compressor=HistoryCompressor(1200, keep_last=2),
    )
    assert res.success is True
    assert res.overflow is False
    assert res.anchors_lost == 0
    assert real_browser.order_placed() is True


def test_fail_once_injection_matches_fake_semantics():
    b, mgr = _launch_or_skip()
    b.fail_once = {"Add to cart"}
    try:
        b.goto("search")
        ref = find_ref(b.snapshot(), "Wireless Mouse M100")
        kind, _ = b.click(ref)
        assert kind == "snapshot"
        add_ref = find_ref(b.last_snapshot_text, "Add to cart")
        kind1, text1 = b.click(add_ref)
        assert kind1 == "error" and "detached while clicking" in text1
        kind2, _ = b.click(add_ref)
        assert kind2 == "snapshot"
    finally:
        b.close()
        mgr.stop()


def test_extension_page_login_flow(real_browser):
    """B1 抽检：扩展页真浏览器可达且语义与 FakeBrowser 对齐（login 流代表）。

    元素表对齐 fake_browser.PAGES["login"]；Sign in 成功后回 home（Fake 同语义：
    logged_in 置位 + page=home）。扩展页全集见 examples/shop/（B1 补齐的 6 页）。
    """
    kind, _ = real_browser.goto("login")
    assert kind == "snapshot"
    email_ref = find_ref(real_browser.last_snapshot_text, "email")
    kind, _ = real_browser.type_text(email_ref, "buyer@example.com")
    assert kind == "snapshot"
    pw_ref = find_ref(real_browser.last_snapshot_text, "password")
    real_browser.type_text(pw_ref, "hunter2")
    sign_ref = find_ref(real_browser.last_snapshot_text, "Sign in")
    kind, text = real_browser.click(sign_ref)
    assert kind == "snapshot", text
    # 快照首行为 URL 锚点行（其后是 aria YAML 树）——登录成功回 home 与 Fake 同语义
    assert real_browser.last_snapshot_text.splitlines()[0].endswith("/home.html")
    assert "Welcome to ShopLocal" in real_browser.last_snapshot_text


def test_extension_page_validation_failure_yields_error_observation(real_browser):
    """B1 失败路径抽检：空表单点 Sign in 在真轨也返回 ("error", "ERROR: …")。

    与 FakeBrowser 校验失败的观察语义逐字对齐（browser.py 冻结协议：error
    观察以 ERROR: 开头）——重试状态机与 ERROR: 锚点白名单在真轨同样生效。
    """
    kind, _ = real_browser.goto("login")
    assert kind == "snapshot"
    sign_ref = find_ref(real_browser.last_snapshot_text, "Sign in")
    kind, text = real_browser.click(sign_ref)
    assert kind == "error", text
    assert text == "ERROR: form invalid: email and password required"
    # 页面未跳转，仍停在 login（副作用不发生，对齐 Fake 的校验拦截）
    assert real_browser.last_snapshot_text.splitlines()[0].endswith("/login.html")


def test_unknown_page_yields_error(real_browser):
    kind, text = real_browser.goto("nonexistent")
    assert kind == "error" and text.startswith("ERROR: unknown page")
