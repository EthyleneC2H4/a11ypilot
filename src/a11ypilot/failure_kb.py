"""失败经验库：FTS5/BM25 结构化检索 past-failures + 离线 embedding 对照（Phase D）。

与 mem0 的差异（提案 §4.2）：mem0 是通用记忆层；这里是失败案例专用索引——
记录 (任务, 报错原文, 解法)，重试前用当前报错查历史相似失败。

Phase D 升级：
- HashingEmbedder：char n-gram 哈希向量（纯 stdlib、零下载、确定性）作为本地
  免费 embedding 默认实现——不选 fastembed 的原因：其 ONNX 模型需首次联网下载，
  违反「测试离线确定性」硬约束。神经 embedder 可经同一协议（embed(text)->向量）
  插入，见 try_neural_embedder。
- search_similar：embedding 余弦相似度通路，与 BM25 并行（两种检索的命中率
  对比用 compare_methods，同查询集同口径）。
"""

from __future__ import annotations

import hashlib
import math
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass
class FailureRecord:
    task: str
    error_text: str
    fix_text: str


class HashingEmbedder:
    """char n-gram 哈希向量：维度固定、L2 归一化、无外部依赖。

    确定性来源：md5(ngram) % dim 决定桶位；大小写归一后统计词频。
    对报错原文这类短文本，字符级 n-gram 对词形变化（detached/detach）
    有天然模糊匹配能力——这是它在本场景能对标 BM25 的机制基础。
    """

    def __init__(self, dim: int = 256, ngram: int = 3) -> None:
        self.dim = dim
        self.ngram = ngram

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        norm = text.lower().strip()
        for i in range(max(0, len(norm) - self.ngram + 1)):
            gram = norm[i : i + self.ngram]
            bucket = int(hashlib.md5(gram.encode()).hexdigest(), 16) % self.dim
            vec[bucket] += 1.0
        magnitude = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / magnitude for v in vec]

    @staticmethod
    def cosine(a: list[float], b: list[float]) -> float:
        return sum(x * y for x, y in zip(a, b))


def try_neural_embedder() -> Callable[[str], list[float]] | None:
    """可选神经 embedder 插槽：fastembed 已安装则返回其接口，否则 None。

    刻意不做依赖声明（ONNX 模型需联网下载，违反离线红线）；
    用户本地自行 `uv add fastembed` 后此插槽自动生效。
    """
    try:
        from fastembed import TextEmbedding  # noqa: PLC0415

        model = TextEmbedding("BAAI/bge-small-en-v1.5")

        def _embed(text: str) -> list[float]:
            return list(next(model.embed([text])))

        return _embed
    except Exception:
        return None


class FailureKB:
    def __init__(self, db_path: str | Path = ":memory:",
                 embedder: HashingEmbedder | None = None) -> None:
        self.conn = sqlite3.connect(str(db_path))
        self.fts_available = True
        try:
            self.conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS episodes USING fts5("
                "task, error_text, fix_text)"
            )
        except sqlite3.OperationalError:            # 个别构建无 FTS5 → LIKE 降级
            self.fts_available = False
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS episodes("
                "task TEXT, error_text TEXT, fix_text TEXT)"
            )
        self.conn.commit()
        self.embedder = embedder or HashingEmbedder()
        self._vec_cache: dict[int, list[float]] = {}

    def record(self, rec: FailureRecord) -> int:
        cur = self.conn.execute(
            "INSERT INTO episodes(task, error_text, fix_text) VALUES (?,?,?)",
            (rec.task, rec.error_text, rec.fix_text),
        )
        self.conn.commit()
        return cur.lastrowid

    def _rows(self) -> list[tuple[int, str, str, str]]:
        return self.conn.execute(
            "SELECT rowid, task, error_text, fix_text FROM episodes"
        ).fetchall()

    def _vector(self, rowid: int, error_text: str) -> list[float]:
        if rowid not in self._vec_cache:
            self._vec_cache[rowid] = self.embedder.embed(error_text)
        return self._vec_cache[rowid]

    def search(self, query: str, k: int = 3) -> list[FailureRecord]:
        """BM25 相关性降序（降级模式为 LIKE 过滤，保持接口一致）。"""
        if self.fts_available:
            rows = self.conn.execute(
                "SELECT task, error_text, fix_text, bm25(episodes) AS score "
                "FROM episodes WHERE episodes MATCH ? ORDER BY score LIMIT ?",
                (query, k),
            ).fetchall()
            return [FailureRecord(t, e2, f2) for t, e2, f2, _s in rows]
        like = f"%{query[:32]}%"
        rows = self.conn.execute(
            "SELECT task, error_text, fix_text FROM episodes "
            "WHERE error_text LIKE ? OR task LIKE ? LIMIT ?",
            (like, like, k),
        ).fetchall()
        return [FailureRecord(t, e2, f2) for t, e2, f2 in rows]

    def search_similar(self, query: str, k: int = 3) -> list[tuple[FailureRecord, float]]:
        """embedding 余弦相似度通路（与 BM25 并行的第二检索口径）。"""
        qvec = self.embedder.embed(query)
        scored = []
        for rowid, task, error_text, fix_text in self._rows():
            sim = self.embedder.cosine(qvec, self._vector(rowid, error_text))
            scored.append((FailureRecord(task, error_text, fix_text), sim))
        scored.sort(key=lambda pair: -pair[1])
        return scored[:k]

    def compare_methods(
        self, eval_set: list[tuple[str, str]], k: int = 3
    ) -> dict[str, dict[str, float]]:
        """同一查询集上对比 BM25 与 embedding 检索的命中率。

        eval_set: [(query, 期望命中的 fix_text 子串)]；
        返回 {"bm25": {"hit@k": ...}, "embedding": {"hit@k": ...}}。
        """
        out: dict[str, dict[str, float]] = {}
        for name, fn in (
            ("bm25", lambda q: [r.fix_text for r in self.search(q, k=k)]),
            ("embedding", lambda q: [r.fix_text for r, _s in self.search_similar(q, k=k)]),
        ):
            hits = sum(
                1 for q, want in eval_set
                if any(want in fix for fix in fn(q))
            )
            out[name] = {"hit@k": hits / len(eval_set) if eval_set else 0.0}
        return out


# ---- 规范种子语料与评测集（C2 扩充：命中率结论的样本量加固）----
# SEED_RECORDS 覆盖 FakeBrowser 错误族（detached / form 校验 / timeout /
# unknown-page / not-editable / wishlist-empty），是 demo 第⑥幕与 Phase D
# 测试共用的规范语料；EVAL_SET 的 want 子串逐条对应其中一条 fix_text。

SEED_RECORDS: list[FailureRecord] = [
    FailureRecord("checkout", "ERROR: element detached while clicking 'Add to cart'",
                  "等待页面水合后重新 grounding 同一元素"),
    FailureRecord("search", "ERROR: form invalid: email required",
                  "回填表单必填字段再提交"),
    FailureRecord("login", "ERROR: timeout waiting for selector '#pw'",
                  "改用 a11y 树中的 textbox ref 而非 CSS 选择器"),
    FailureRecord("navigation", "ERROR: unknown page 'products'",
                  "核对站点图页面名拼写后重发 goto"),
    FailureRecord("item", "ERROR: element detached: [ref=e2]",
                  "DOM 变化后重新 snapshot 取新 ref 再点击"),
    FailureRecord("review", "ERROR: form invalid: comment required",
                  "回填评论内容再提交表单"),
    FailureRecord("wishlist", "ERROR: wishlist empty",
                  "先在心愿单保存商品再移动到购物车"),
    FailureRecord("filter", "ERROR: not editable: 'Go' [ref=e2]",
                  "确认目标是 textbox 再调用 type 原语"),
]

# 固定评测集：12 条 (query, want)。want 必须是 SEED_RECORDS 某 fix_text 的子串；
# 新增/改动词条时先跑 test_compare_methods_hits_on_expanded_set 验收。
# 构词约束（FTS5 隐式 AND）：查询词必须都存在于语料 token 表——真实重试场景中
# 查询本就由报错原文构造，OOV 词会使 BM25 整查询落空；改述类词条（如 ⑨ 用
# 域词表意「水合」）保留作两路检索的区分度来源。
EVAL_SET: list[tuple[str, str]] = [
    ("element detached clicking add to cart", "重新 grounding"),
    ("form invalid email required", "必填字段"),
    ("timeout waiting for selector", "a11y 树"),
    ("unknown page navigation", "站点图"),
    ("element detached ref e2 item", "新 ref"),
    ("review form invalid comment", "回填评论"),
    ("wishlist empty error", "心愿单保存"),
    ("not editable filter", "type 原语"),
    ("error while clicking element checkout", "水合"),
    ("search email required", "必填字段"),
    ("login timeout waiting selector", "a11y 树"),
    ("navigation unknown page products", "页面名拼写"),
]
