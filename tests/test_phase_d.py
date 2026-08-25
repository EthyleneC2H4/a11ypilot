"""Phase D：失败经验库升级——离线 embedding 对照 + 自动归档。"""

from __future__ import annotations

from a11ypilot.compressor import HistoryCompressor
from a11ypilot.failure_kb import (
    EVAL_SET,
    FailureKB,
    FailureRecord,
    HashingEmbedder,
    try_neural_embedder,
)
from a11ypilot.fake_browser import BrowserState, FakeBrowser
from a11ypilot.loop import ScriptedPolicy, run_task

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


# ---- HashingEmbedder ----

def test_embedder_is_deterministic_and_normalized():
    e1 = HashingEmbedder().embed("element detached")
    e2 = HashingEmbedder().embed("element detached")
    assert e1 == e2
    mag = sum(v * v for v in e1) ** 0.5
    assert abs(mag - 1.0) < 1e-9


def test_similar_texts_score_higher_than_unrelated():
    emb = HashingEmbedder()
    q = emb.embed("element detached while clicking")
    near = emb.embed("ERROR: element detached [ref=e3]")
    far = emb.embed("order confirmed thank you")
    assert emb.cosine(q, near) > emb.cosine(q, far)


# ---- search_similar（embedding 通路）----

def test_search_similar_ranks_relevant_record_first():
    kb = FailureKB()
    _seed(kb)
    hits = kb.search_similar("detached clicking add to cart", k=3)
    assert hits and "detached" in hits[0][0].error_text
    assert hits[0][1] > 0                          # 余弦相似度为正


def test_compare_methods_reports_both_paths():
    kb = FailureKB()
    _seed(kb)
    result = kb.compare_methods(EVAL_SET, k=3)
    assert set(result) == {"bm25", "embedding"}
    assert all(0.0 <= m["hit@k"] <= 1.0 for m in result.values())
    # 至少一路检索能命中多数查询（机制有效性下限）
    assert max(m["hit@k"] for m in result.values()) >= 0.5


def test_neural_embedder_slot_returns_none_or_callable():
    slot = try_neural_embedder()
    assert slot is None or callable(slot)


# ---- 自动归档（giveup / 重试成功）----

def test_retry_success_auto_archives():
    kb = FailureKB()
    plan = ["goto:search", "click:Wireless Mouse M100",
            "click:Add to cart", "click:View cart", "done"]
    run_task(FakeBrowser(BrowserState(fail_once={"Add to cart"})),
             ScriptedPolicy(plan), "auto-arch", 450,
             HistoryCompressor(450), kb=kb)
    recs = kb._rows()
    assert len(recs) == 1
    _rowid, task, err, fix = recs[0]
    assert task == "auto-arch"
    assert "element detached" in err
    assert "重试同一动作成功" in fix


def test_giveup_auto_archives_with_manual_hint():
    kb = FailureKB()
    plan = ["goto:search", "click:Add to cart", "done"]   # 永远 grounding 失败
    run_task(FakeBrowser(BrowserState()), ScriptedPolicy(plan),
             "giveup-arch", 450,
             HistoryCompressor(450), kb=kb)
    rows = kb._rows()
    assert len(rows) == 1 and "放弃" in rows[0][3]


def test_no_kb_no_crash():
    res = run_task(FakeBrowser(BrowserState(fail_once={"Add to cart"})),
                   ScriptedPolicy(["goto:search", "click:Wireless Mouse M100",
                                   "click:Add to cart", "click:View cart",
                                   "done"]),
                   "no-kb", 450, None, kb=None)
    assert res.traces[-1].obs_kind == "terminal"
    assert any(t.obs_kind == "error" and t.retries_used == 1
               for t in res.traces)               # 故障恢复照常工作
