"""PlaywrightBrowser：真浏览器 executor（Phase A），实现 browser.Browser 协议。

与 FakeBrowser 的分工（AGENTS.md 不变量 #4）：本类只替换 executor 层，
loop/harness/compressor 零感知。关键适配——

1. ref 注入：Playwright 的 ``aria_snapshot()``（≥1.49）产出 YAML，不含
   ``[ref=eN]``；本类按文档序给可交互元素分配 ref 并改写行文本，
   同时维护 ref → (role, name, nth) 映射供点击/输入反查定位。
   适配在本层消化，禁止为迁就格式差异改动 obs.py 解析器语义。
2. 锚点行：页面用 ``data-anchor`` 属性显式声明 CART:/FORM: 等锚点内容，
   本层读取后置于 URL 行之后——与 Fake 的锚点行格式逐字对齐。
3. 错误观察：点击成功后探测可见的校验错误（约定 id 以 ``-error`` 结尾且
   未隐藏、文本以 ``ERROR:`` 开头），命中则降级返回 ``("error", 文本)``——
   与 Fake 校验失败的观察语义对齐，重试状态机 / ERROR: 锚点白名单双轨生效。
4. 确定性：固定 viewport/locale/时区/reduced-motion；file:// 站点零网络；
   fail_once 故障注入语义与 FakeBrowser 一致（首次必失败、副作用不发生）。
"""

from __future__ import annotations

import re
from pathlib import Path

# 可交互角色：获得 ref 分配（与 Fake 的 link/button/textbox 白名单同思想，超集）
INTERACTIVE_ROLES = frozenset({
    "link", "button", "textbox", "searchbox", "combobox",
    "checkbox", "radio", "slider", "menuitem", "tab", "switch", "option",
})

# aria snapshot YAML 行：- role "name"（尾部属性如 [level=1] 容忍）
YAML_LINE_RE = re.compile(r'^\s*-\s+(\w+)\s+"((?:[^"\\]|\\.)*)"')

# 无 -error 约定页面的兜底：aria YAML 中带引号的 ERROR: 段落文本
YAML_ERR_LINE_RE = re.compile(r'-\s+\w+\s+"(ERROR:[^"]*)"')

SHOP_DIR = Path(__file__).resolve().parents[2] / "examples" / "shop"


class PlaywrightBrowser:
    """Chromium headless 真浏览器；接口与 FakeBrowser 逐方法对齐。"""

    def __init__(
        self,
        shop_dir: Path | str | None = None,
        headless: bool = True,
        viewport: tuple[int, int] = (1280, 720),
        fail_once: set[str] | None = None,
        sync_playwright=None,            # 注入已启动的 sync_playwright（测试复用）
    ) -> None:

        self.shop_dir = Path(shop_dir) if shop_dir else SHOP_DIR
        self.fail_once = set(fail_once or ())
        self._failed_already: set[str] = set()
        self._refs: dict[str, tuple[str, str, int]] = {}   # eN -> (role, name, nth)
        self._pw_mgr = sync_playwright if sync_playwright is None else _NoopMgr(sync_playwright)
        self._pw = self._pw_mgr.start()
        # channel="chromium"：新 headless 模式复用完整 Chrome for Testing 二进制，
        # 免去额外的 chrome-headless-shell 下载（确定性配置不变）
        self.browser = self._pw.chromium.launch(headless=headless, channel="chromium")
        self.context = self.browser.new_context(
            viewport={"width": viewport[0], "height": viewport[1]},
            locale="en-US",
            timezone_id="UTC",
            reduced_motion="reduce",
            color_scheme="light",
        )
        self.page = self.context.new_page()
        self.last_snapshot_text = ""

    # ---- Browser 协议 ----
    def snapshot(self) -> str:
        try:
            self.page.wait_for_load_state("load", timeout=5_000)
        except Exception:                    # file:// 无 load 事件等边缘情形
            pass
        self.last_snapshot_text = self._adapt()
        return self.last_snapshot_text

    def goto(self, target: str) -> tuple[str, str]:
        """裸页名 → 本地店面 file:// URL；完整 http(s)/file URL 直达。"""
        if target.startswith(("http://", "https://", "file://")):
            url = target
        else:
            path = self.shop_dir / f"{target}.html"
            if not path.exists():
                return "error", f"ERROR: unknown page '{target}'"
            url = path.as_uri()
        try:
            self.page.goto(url)
        except Exception as exc:
            return "error", f"ERROR: navigation failed: {exc}"
        return "snapshot", self.snapshot()

    def click(self, ref: str) -> tuple[str, str]:
        loc = self._resolve_ref(ref)
        if loc is None:
            return "error", f"ERROR: element detached: [ref={ref}]"
        _, name, _ = self._refs[ref]
        if name in self.fail_once and name not in self._failed_already:
            self._failed_already.add(name)   # 副作用不发生，与 FakeBrowser 对齐
            return "error", f"ERROR: element detached while clicking '{name}' [ref={ref}]"
        try:
            loc.click(timeout=5_000)
        except Exception as exc:
            return "error", f"ERROR: element detached while clicking '{name}' [ref={ref}] ({exc})"
        text = self.snapshot()
        err = self._visible_error()
        if err:                      # 表单校验失败等：与 Fake 的 error 观察语义对齐
            return "error", err
        return "snapshot", text

    def _visible_error(self) -> str | None:
        """点击后的可见校验错误探测。

        主路径：id 以 -error 结尾且可见、文本以 ERROR: 开头的元素（店面约定，
        与 data-anchor 同思想的显式声明）；兜底扫 aria YAML 中带引号的
        ERROR: 段落行。均未命中返回 None（正常快照观察）。
        """
        try:
            errs = self.page.eval_on_selector_all(
                '[id$="-error"]',
                "els => els.filter(e => !e.hidden && e.offsetParent !== null)"
                ".map(e => (e.textContent || '').trim())"
                ".filter(t => t.startsWith('ERROR:'))",
            )
        except Exception:
            errs = []
        if errs:
            return errs[0]
        m = YAML_ERR_LINE_RE.search(self.last_snapshot_text)
        return m.group(1) if m else None

    def type_text(self, ref: str, text: str) -> tuple[str, str]:
        loc = self._resolve_ref(ref)
        if loc is None:
            return "error", f"ERROR: element detached: [ref={ref}]"
        role, name, _ = self._refs[ref]
        if role not in ("textbox", "searchbox"):
            return "error", f"ERROR: not editable: '{name}' [ref={ref}]"
        try:
            loc.fill(text, timeout=5_000)
        except Exception as exc:
            return "error", f"ERROR: not editable: '{name}' [ref={ref}] ({exc})"
        return "snapshot", self.snapshot()

    def order_placed(self) -> bool:
        """终态判定：checkout 成功后在 sessionStorage 写入的订单号存在。"""
        try:
            return bool(self.page.evaluate("() => sessionStorage.getItem('order_id')"))
        except Exception:
            return False

    def close(self) -> None:
        for res in (self.context, self.browser):
            try:
                res.close()
            except Exception:
                pass
        try:
            self._pw.stop()
        except Exception:
            pass

    # ---- ref 注入适配层 ----
    def _adapt(self) -> str:
        """aria YAML → 本仓库行格式：URL 行 + data-anchor 锚点 + 带 ref 的交互元素。"""
        yaml_text = self.page.locator("body").aria_snapshot()
        self._refs.clear()
        counters: dict[tuple[str, str], int] = {}
        ref_n = 0
        lines: list[str] = []
        try:
            anchors = self.page.eval_on_selector_all(
                "[data-anchor]", "els => els.map(e => e.dataset.anchor)"
            )
        except Exception:
            anchors = []

        out = [f"URL: {self.page.url}"]
        out += [a for a in anchors if a]

        for line in yaml_text.splitlines():
            m = YAML_LINE_RE.match(line)
            if m and m.group(1).lower() in INTERACTIVE_ROLES:
                role, name = m.group(1).lower(), m.group(2)
                key = (role, name)
                nth = counters.get(key, 0)
                counters[key] = nth + 1
                ref_n += 1
                self._refs[f"e{ref_n}"] = (role, name, nth)
                indent = line[: len(line) - len(line.lstrip())]
                lines.append(f'{indent}- {role} "{name}" [ref=e{ref_n}]')
            else:
                lines.append(line)
        return "\n".join(out + lines)

    def _resolve_ref(self, ref: str):
        """eN → Locator（role/name/nth 三元组精确定位）。未知 ref 返回 None。"""
        hit = self._refs.get(ref)
        if hit is None:
            # 快照缓存为空或过期：重渲染一次再试（对齐 Fake 的 resolve 行为）
            self.snapshot()
            hit = self._refs.get(ref)
            if hit is None:
                return None
        role, name, nth = hit
        return self.page.get_by_role(role, name=name, exact=True).nth(nth)


class _NoopMgr:
    """包装外部注入的已启动 playwright 实例（start 返回自身提供的对象）。"""

    def __init__(self, pw) -> None:
        self._pw = pw

    def start(self):
        return self._pw
