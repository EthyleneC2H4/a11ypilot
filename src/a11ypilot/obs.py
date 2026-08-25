"""aria snapshot 解析与步骤间 DOM diff。

感知路线（提案 §1）：aria snapshot 为唯一主表征——playwright-mcp 的立场：
文本化 a11y 树足以驱动强推理模型，免截图免视觉模型。MVP 用确定性文本，
Playwright 接入位在 executor 层留待 W1。
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

REF_RE = re.compile(r"\[ref=(e\d+)\]")
HEAD_RE = re.compile(r'^(\w+)\s+"([^"]*)"')


@dataclass
class Element:
    ref: str      # e.g. "e12"
    role: str     # button / link / textbox / heading ...
    name: str     # accessible name


@dataclass
class Snapshot:
    url: str
    text: str  # 原始 aria snapshot 文本（首行为 URL: 锚点）
    elements: dict[str, Element] = field(default_factory=dict)


def parse_snapshot(text: str) -> Snapshot:
    """从 aria snapshot 文本提取元素表；首行 'URL: xxx' 作为页面地址。"""
    url = ""
    elements: dict[str, Element] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("URL:"):
            url = stripped[4:].strip()
            continue
        m = REF_RE.search(stripped)
        if not m:
            continue
        ref = m.group(1)
        head = stripped[: m.start()].strip().lstrip("- ").strip()
        hm = HEAD_RE.match(head)
        role, name = (hm.group(1), hm.group(2)) if hm else (head or "generic", "")
        elements[ref] = Element(ref=ref, role=role.lower(), name=name)
    return Snapshot(url=url, text=text, elements=elements)


def find_ref(snapshot_text: str, name_substring: str) -> str | None:
    """按可访问名子串找 ref（策略层 grounding：名字 → [ref=eN]）。

    消歧优先级：引号内名字精确相等 > 行内子串命中；同分时可交互角色优先。
    """
    low = name_substring.lower()
    best_key: tuple[int, int] | None = None
    best_ref: str | None = None
    for line in snapshot_text.splitlines():
        m = REF_RE.search(line)
        if not m or low not in line.lower():
            continue
        nm = re.search(r'"([^"]*)"', line)
        exact = bool(nm) and nm.group(1).lower() == low
        interactive = any(r in line.lower() for r in ("button", "link", "textbox"))
        key = (0 if exact else 1, 0 if interactive else 1)
        if best_key is None or key < best_key:
            best_key, best_ref = key, m.group(1)
    return best_ref


def dom_diff(before: str, after: str) -> list[str]:
    """两个 aria snapshot 的行级 diff（失败恢复的状态感知输入）。"""
    return [
        line
        for line in difflib.unified_diff(
            before.splitlines(), after.splitlines(), lineterm="", n=0
        )
        if line[:1] in ("+", "-") and line[:3] not in ("+++", "---")
    ]
