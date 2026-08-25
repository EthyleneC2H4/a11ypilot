"""失败经验库：FTS5/BM25 记录与检索（降级 LIKE 路径接口一致）。"""

from __future__ import annotations

import sqlite3

from a11ypilot.failure_kb import FailureKB, FailureRecord

RECS = [
    FailureRecord("checkout", "ERROR: element detached while clicking 'Add to cart'",
                  "等待页面水合后重新 grounding 同一元素"),
    FailureRecord("search", "ERROR: form invalid: email required",
                  "回填表单必填字段再提交"),
    FailureRecord("login", "ERROR: timeout waiting for selector '#pw'",
                  "改用 a11y 树中的 textbox ref 而非 CSS 选择器"),
]


def _seed(kb):
    for r in RECS:
        kb.record(r)


def test_record_and_bm25_search_ranking():
    kb = FailureKB()
    _seed(kb)
    hits = kb.search("element detached clicking")
    assert hits, "应至少命中一条"
    assert "detached" in hits[0].error_text          # BM25 排序首位即最相关


def test_search_returns_fix_text_field():
    kb = FailureKB()
    _seed(kb)
    hits = kb.search("email required")
    assert any("回填表单" in h.fix_text for h in hits)


def test_no_match_returns_empty():
    kb = FailureKB()
    _seed(kb)
    assert kb.search("quantum flux capacitor") == []


def test_like_fallback_path_when_fts5_missing():
    """无 FTS5 构建下降级为 LIKE——接口不变（可移植性防线）。"""

    class NoFtsKB(FailureKB):
        def __init__(self):
            self.conn = sqlite3.connect(":memory:")
            self.fts_available = False
            self.conn.execute(
                "CREATE TABLE episodes(task TEXT, error_text TEXT, fix_text TEXT)"
            )
            self.conn.commit()

    kb = NoFtsKB()
    _seed(kb)
    hits = kb.search("detached")
    assert len(hits) == 1 and "回车" not in hits[0].fix_text
    assert kb.fts_available is False


def test_persistence_to_disk(tmp_path):
    db = tmp_path / "kb.db"
    kb1 = FailureKB(db)
    _seed(kb1)
    kb2 = FailureKB(db)
    assert len(kb2.search("element")) >= 1           # 重开连接数据仍在
