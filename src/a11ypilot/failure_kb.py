"""失败经验库：FTS5/BM25 结构化检索 past-failures。

与 mem0 的差异（提案 §4.2）：mem0 是通用记忆层；这里是失败案例专用索引——
记录 (任务, 报错原文, 解法)，重试前用当前报错做 BM25 检索历史相似失败。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass
class FailureRecord:
    task: str
    error_text: str
    fix_text: str


class FailureKB:
    def __init__(self, db_path: str | Path = ":memory:") -> None:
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

    def record(self, rec: FailureRecord) -> None:
        self.conn.execute(
            "INSERT INTO episodes(task, error_text, fix_text) VALUES (?,?,?)",
            (rec.task, rec.error_text, rec.fix_text),
        )
        self.conn.commit()

    def search(self, query: str, k: int = 3) -> list[FailureRecord]:
        """BM25 相关性降序（降级模式为 LIKE 过滤，保持接口一致）。"""
        if self.fts_available:
            rows = self.conn.execute(
                "SELECT task, error_text, fix_text, bm25(episodes) AS score "
                "FROM episodes WHERE episodes MATCH ? ORDER BY score LIMIT ?",
                (query, k),
            ).fetchall()
        else:
            like = f"%{query[:32]}%"
            rows = self.conn.execute(
                "SELECT task, error_text, fix_text FROM episodes "
                "WHERE error_text LIKE ? OR task LIKE ? LIMIT ?",
                (like, like, k),
            ).fetchall()
        return [FailureRecord(t, e, f) for t, e, f in [r[:3] for r in rows]]
