"""FakeBrowser：确定性站点图回放，产出 aria snapshot 文本。

MVP 用确定性假浏览器替代 Playwright（离线可测可演示）；实现 browser.Browser
协议（snapshot() / click(ref) / type_text(ref, text) / goto(page)），
executor 层的 PlaywrightBrowser 与本类接口对齐——loop/harness 不感知替身差异。
fail_once 注入一次性失败以演练重试状态机。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

BASE = "https://shop.local"

# 每页元素：(role, name)。渲染时按顺序分配 [ref=eN]。
PAGES: dict[str, list[tuple[str, str]]] = {
    "home": [
        ("heading", "Welcome to ShopLocal"),
        ("link", "Search products"),
        ("link", "Promotions"),
    ],
    "search": [
        ("heading", "Search"),
        ("textbox", "query"),
        ("button", "Go"),
        ("link", "Wireless Mouse M100"),
        ("link", "Mechanical Keyboard K7"),
    ],
    "promo": [
        ("heading", "Summer sale"),
        ("link", "Back to search"),
    ],
    "item": [
        ("heading", "PRODUCT_NAME"),
        ("text", "Price: $PRICE"),
        ("button", "Add to cart"),
        ("link", "View cart"),
    ],
    "cart": [
        ("heading", "Your cart"),
        ("text", "CART_SUMMARY"),
        ("button", "Checkout"),
    ],
    "checkout": [
        ("heading", "Checkout"),
        ("textbox", "email"),
        ("textbox", "full name"),
        ("button", "Place order"),
    ],
    "confirm": [
        ("heading", "Order confirmed"),
        ("text", "ORDER_LINE"),
    ],
}


@dataclass
class BrowserState:
    page: str = "home"
    product: str = ""
    cart: list[str] = field(default_factory=list)
    form: dict[str, str] = field(default_factory=dict)
    order_id: str | None = None
    fail_once: set[str] = field(default_factory=set)   # 元素名 → 首次点击必失败
    _failed_already: set[str] = field(default_factory=set)


class FakeBrowser:
    def __init__(self, state: BrowserState | None = None) -> None:
        self.state = state or BrowserState()
        self.last_snapshot_text: str = ""
        self.last_snapshot_text = self.snapshot()

    # ---- rendering ----
    def snapshot(self) -> str:
        """渲染当前页 aria snapshot 并记录（供 dom_diff 取上一步状态）。"""
        self.last_snapshot_text = self._render()
        return self.last_snapshot_text

    def _render(self) -> str:
        st = self.state
        page = st.page
        lines = [f"URL: {BASE}/{page}"]
        if page == "item":
            lines.append(f"CART: {len(st.cart)} item(s)")
        elif page == "cart":
            lines.append(f"CART: {len(st.cart)} items [{', '.join(st.cart) or 'empty'}]")
        elif page == "checkout":
            filled = ", ".join(f"{k}={v}" for k, v in st.form.items()) or "empty"
            lines.append(f"FORM: {filled}")
        ref_n = 0
        for role, name in PAGES[page]:
            shown = name.replace("PRODUCT_NAME", st.product or "?")
            shown = shown.replace("PRICE", "29.99")
            shown = shown.replace("CART_SUMMARY", f"{len(st.cart)} item(s)")
            shown = shown.replace(
                "ORDER_LINE",
                f"order id: {st.order_id}" if st.order_id else "no order yet",
            )
            if role in ("link", "button", "textbox"):
                ref_n += 1
                if role == "textbox":
                    lines.append(f'- textbox "{shown}" [ref=e{ref_n}] value=""')
                else:
                    lines.append(f'- {role} "{shown}" [ref=e{ref_n}]')
            else:
                lines.append(f'- {role} "{shown}"')
        return "\n".join(lines)

    @staticmethod
    def _url(page: str) -> str:
        return f"{BASE}/{page}"

    # ---- actions（返回观察文本；kind 由调用方按前缀判断）----
    def goto(self, page: str) -> tuple[str, str]:
        if page not in PAGES:
            kind, text = "error", f"ERROR: unknown page '{page}'"
        else:
            self.state.page = page
            kind, text = "snapshot", self.snapshot()
        return kind, text

    def resolve(self, ref: str) -> tuple[str, str] | None:
        """ref → (role, name)；找不到返回 None。"""
        el = next(
            (e for e in self._elements_with_refs() if e[0] == ref), None
        )
        return (el[1], el[2]) if el else None

    def _elements_with_refs(self) -> list[tuple[str, str, str]]:
        refs = []
        n = 0
        for role, name in PAGES[self.state.page]:
            if role in ("link", "button", "textbox"):
                n += 1
                refs.append((f"e{n}", role, name))
        return refs

    def click(self, ref: str) -> tuple[str, str]:
        el = self.resolve(ref)
        if el is None:
            return "error", f"ERROR: element detached: [ref={ref}]"
        _, name = el
        if name in self.state.fail_once and name not in self.state._failed_already:
            self.state._failed_already.add(name)
            return "error", f"ERROR: element detached while clicking '{name}' [ref={ref}]"

        st = self.state
        transitions = {
            "Search products": "search",
            "Promotions": "promo",
            "Back to search": "search",
            "View cart": "cart",
            "Checkout": "checkout",
        }
        if name in transitions:
            st.page = transitions[name]
        elif name == "Go" and st.page == "search":
            st.page = "search"  # 搜索结果即本页列表（简化）
        elif name.endswith(("M100", "K7")):
            st.product, st.page = name, "item"
        elif name == "Add to cart":
            st.cart.append(st.product)
        elif name == "Place order":
            if not st.form.get("email"):
                return "error", "ERROR: form invalid: email required"
            st.order_id = f"ORD-{sum(ord(c) for c in st.form['email']) % 9000 + 1000}"
            st.page = "confirm"
        return "snapshot", self.snapshot()

    def type_text(self, ref: str, text: str) -> tuple[str, str]:
        el = self.resolve(ref)                    # (role, name)
        if el is None:
            return "error", f"ERROR: element detached: [ref={ref}]"
        role, name = el
        if role != "textbox":
            return "error", f"ERROR: not editable: '{name}' [ref={ref}]"
        key = "email" if name == "email" else name
        self.state.form[key] = text
        return "snapshot", self.snapshot()

    def order_placed(self) -> bool:
        """Browser 协议终态判定：订单号已生成即下单成立。"""
        return self.state.order_id is not None

    def close(self) -> None:
        """Browser 协议资源释放；Fake 回放无外部资源，no-op。"""


def extract_ref(text: str) -> str | None:
    m = re.search(r"\[ref=(e\d+)\]", text)
    return m.group(1) if m else None
