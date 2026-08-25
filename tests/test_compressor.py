"""★ 观察历史压缩器：锚点白名单 / 两级哈希去重 / retrieve 句柄 / 预算截断。"""

from __future__ import annotations

from a11ypilot.compressor import (
    ANCHOR_PREFIXES,
    HistoryCompressor,
    NaiveLLMSummarizer,
    NaiveSummarizer,
    NullCompressor,
    est_tokens,
)

SNAP_HOME = "URL: https://shop.local/home\n- link \"Search\" [ref=e1]"
SNAP_ITEM = "URL: https://shop.local/item\nCART: 1 item(s)\n- button \"Add to cart\" [ref=e2]"


def _feed(c, steps_texts):
    for i, (kind, text) in enumerate(steps_texts, 1):
        c.ingest(i, kind, text)


def test_anchors_survive_compression():
    c = HistoryCompressor(budget_tokens=400, keep_last=1)
    _feed(c, [("snapshot", SNAP_HOME), ("snapshot", SNAP_ITEM)])
    out = c.render()
    assert "URL: https://shop.local/home" in out      # 历史 URL 锚点仍在（置顶区）
    assert "URL: https://shop.local/item" in out
    assert "CART: 1 item(s)" in out                   # 购物车态锚点不蒸发


def test_anchor_whitelist_covers_all_prefixes():
    text = "\n".join(
        f"{p} x" for p in ANCHOR_PREFIXES
    )
    c = HistoryCompressor(budget_tokens=1000, keep_last=0)
    c.ingest(1, "snapshot", text)
    out = c.render()
    for p in ANCHOR_PREFIXES:
        assert p in out


def test_duplicate_snapshots_collapsed_by_hash():
    c = HistoryCompressor(budget_tokens=2000, keep_last=0)
    _feed(c, [("snapshot", SNAP_HOME)] * 4 + [("snapshot", SNAP_ITEM)])
    out = c.render()
    assert "[dup×4" in out
    assert out.count(SNAP_HOME) == 0                  # 原文不再重复出现
    assert c.stats.dups_collapsed == 4


def test_retrieve_handle_returns_original_text():
    import re

    c = HistoryCompressor(budget_tokens=2000, keep_last=0)
    _feed(c, [("snapshot", SNAP_HOME), ("error", "ERROR: element detached [ref=e1]")])
    out = c.render()
    handles = re.findall(r"\[(obs-[0-9a-f]{8})\]", out)
    assert handles, "渲染结果应包含回放句柄"
    originals = [c.retrieve(h) for h in handles]
    assert any(o and "element detached" in o for o in originals)
    assert c.retrieve("obs-deadbeef") is None


def test_budget_truncation_flag():
    tiny = 30
    c = HistoryCompressor(budget_tokens=tiny, keep_last=3)
    big = SNAP_HOME + "\n" + ("- filler line[ref=e9]\n" * 40)
    _feed(c, [("snapshot", big), ("snapshot", big), ("snapshot", big)])
    c.render()
    # 窗口装不下 → truncated 标志置位（溢出率口径的「触发截断事件」）
    assert c.stats.truncated is True


def test_null_compressor_is_verbatim_and_counts_overflow():
    c = NullCompressor(budget_tokens=50)
    _feed(c, [("snapshot", SNAP_HOME * 20)])          # 远超预算
    out = c.render()
    assert SNAP_HOME in out and c.stats.rendered_tokens > 50
    assert c.stats.anchors_lost == 0


def test_naive_summarizer_loses_anchors_when_triggered():
    n = NaiveSummarizer(budget_tokens=60, keep_last=1)
    _feed(n, [("snapshot", SNAP_HOME), ("snapshot", SNAP_ITEM),
              ("snapshot", SNAP_ITEM.replace("1 item", "2 items"))])
    n.render()
    assert n.summary is not None                      # 阈值触发摘要
    assert n.stats.anchors_lost > 0                   # 被吞掉的锚点行被埋点捕获


def test_naive_under_budget_keeps_recent_raw():
    n = NaiveSummarizer(budget_tokens=10**6)
    _feed(n, [("snapshot", SNAP_HOME)])
    out = n.render()
    assert n.summary is None and SNAP_HOME in out


def test_naive_stub_summary_tracks_history_growth():
    """A1：stub 摘要每次 render 重算——被摘要区增长后覆盖范围跟进（不再停在首触时刻）。

    旧实现把 stub 冻结在首次触发时刻的「前 N 步」，此后被摘要区继续增长而
    摘要文本不动；本测试以覆盖步数随 ingest 推进固化 whichever 语义。
    """
    n = NaiveSummarizer(budget_tokens=60, keep_last=1)
    n.ingest(1, "snapshot", SNAP_HOME)
    first = n.render()
    n.ingest(2, "snapshot", SNAP_ITEM)
    second = n.render()
    assert "前 0 步" in first
    assert "前 1 步" in second and "前 0 步" not in second


def test_naive_llm_summary_frozen_against_stub_overwrite():
    """LLM 版真摘要一次生成后冻结（llm_calls 对称性）；stub 降级路径不受影响。"""
    def fn(_raw):
        return "压缩后的语义摘要"

    n = NaiveLLMSummarizer(budget_tokens=60, keep_last=1, summarize_fn=fn)
    n.ingest(1, "snapshot", SNAP_HOME)
    n.ingest(2, "snapshot", SNAP_ITEM)
    out1 = n.render()
    assert n.llm_calls == 1 and "压缩后的语义摘要" in out1
    n.ingest(3, "snapshot", SNAP_ITEM.replace("1 item", "2 items"))
    out2 = n.render()
    assert n.llm_calls == 1                        # 不重复调用
    assert "压缩后的语义摘要" in out2              # 真摘要不被 stub 覆盖


def test_est_tokens_proxy():
    assert est_tokens("") == 1
    assert est_tokens("a" * 40) == 10


def test_compressors_expose_llm_calls_counter():
    """F1 审计契约（A2 闭环）：三臂压缩器统一暴露 llm_calls 埋点属性。

    对照公平性口径：压缩器侧模型调用（naive-LLM 摘要）与策略层调用分列
    审计——Null/History/stub-Naive 恒 0，LLM 版在 render 中递增。
    """
    assert NullCompressor(100).llm_calls == 0
    assert NaiveSummarizer(100).llm_calls == 0
    assert HistoryCompressor(100).llm_calls == 0
