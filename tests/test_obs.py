"""感知层：aria snapshot 解析、grounding、dom_diff。"""

from __future__ import annotations

from a11ypilot.obs import dom_diff, find_ref, parse_snapshot

SNAP_A = """URL: https://shop.local/search
- heading "Search" [level=1]
- textbox "query" [ref=e1] value=""
- button "Go" [ref=e2]
- link "Wireless Mouse M100" [ref=e3]
"""

SNAP_B = """URL: https://shop.local/item
- heading "Wireless Mouse M100" [level=1]
- button "Add to cart" [ref=e1]
- link "View cart" [ref=e2]
"""


def test_parse_snapshot_extracts_elements():
    snap = parse_snapshot(SNAP_A)
    assert snap.url == "https://shop.local/search"
    assert snap.elements["e2"].role == "button"
    assert snap.elements["e2"].name == "Go"
    assert snap.elements["e1"].role == "textbox"


def test_parse_snapshot_ignores_non_ref_lines():
    snap = parse_snapshot(SNAP_B)
    assert set(snap.elements) == {"e1", "e2"}  # heading 无 ref 不入表


def test_find_ref_prefers_interactive_roles():
    text = '- link "Go back" [ref=e1]\n- button "Go" [ref=e2]'
    assert find_ref(text, "Go") == "e2"


def test_find_ref_missing_returns_none():
    assert find_ref(SNAP_A, "checkout") is None


def test_dom_diff_reports_changes_only():
    diff = dom_diff(SNAP_A, SNAP_B)
    assert any(ln.startswith("+") and "Add to cart" in ln for ln in diff)
    assert any(ln.startswith("-") and "query" in ln for ln in diff)
    assert not any(ln.startswith(("+++", "---", "@@")) for ln in diff)
