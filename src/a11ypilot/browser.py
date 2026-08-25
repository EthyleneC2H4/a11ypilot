"""Browser 协议（Phase A 冻结）：FakeBrowser 与 PlaywrightBrowser 的共同接口。

不变量（AGENTS.md #4）：本协议是 Playwright 的替身契约——方法签名与观察语义
（(kind, text) 二元组、snapshot 文本首行为 `URL: ...` 锚点）两侧对齐，
接入真浏览器只换 executor 层，loop/harness 不动。

观察文本约定：
- snapshot() / goto() / click() / type_text() 返回 (kind, text)；
  kind ∈ {"snapshot", "error"}；error 观察以 "ERROR:" 开头（锚点白名单成员，
  永不压缩——失败恢复状态机依赖该前缀识别报错）。
- last_snapshot_text：最近一次渲染的快照原文（dom_diff 的 before 输入）。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Browser(Protocol):
    """五原语动作空间的最小浏览器表面。"""

    last_snapshot_text: str

    def snapshot(self) -> str:
        """渲染当前页 aria snapshot 并记录。"""
        ...

    def goto(self, target: str) -> tuple[str, str]:
        """导航到页面/URL，返回 (kind, text)。"""
        ...

    def click(self, ref: str) -> tuple[str, str]:
        """点击 [ref=eN] 元素，返回 (kind, text)。"""
        ...

    def type_text(self, ref: str, text: str) -> tuple[str, str]:
        """向 [ref=eN] 文本框输入，返回 (kind, text)。"""
        ...

    def order_placed(self) -> bool:
        """任务终态判定：订单是否已成立（loop.py done 判定唯一入口）。"""
        ...

    def close(self) -> None:
        """释放资源；Fake 为 no-op，Playwright 关 browser/playwright。"""
        ...
