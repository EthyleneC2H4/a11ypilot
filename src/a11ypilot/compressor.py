"""★ 观察历史压缩器 —— headroomd 式上下文压缩向 GUI 观察历史的移植（本仓库招牌）。

与 browser-use 内置 message compaction 的机制级差异（提案 §4.2）：
1. 两级哈希内容寻址去重——compaction 是阈值触发 LLM 全量摘要，无去重语义；
2. 锚点白名单——URL / CART / FORM / ERROR 行永不压缩，长程任务的关键状态不蒸发；
3. 回放句柄——被压缩原文保留 obs-<sha8> 句柄，agent 可显式 retrieve 取回；
4. 压缩贡献可量化——anchors_lost / tokens_saved 等埋点直接进评测报告。

信息保留三层防线（提案 §4.3）= 锚定(1) + 句柄(2) + 预注册负结果预案(见 README)。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

# 关键状态锚点：这些前缀的行永不压缩、永不摘要（跨步骤去重后置顶展示）
ANCHOR_PREFIXES = ("URL:", "CART:", "FORM:", "ERROR:")

TOKEN_DIVISOR = 4  # token 估算口径：chars // 4（诚实标注为代理指标）


def est_tokens(text: str) -> int:
    return max(1, len(text) // TOKEN_DIVISOR)


@dataclass
class Entry:
    step: int
    kind: str            # snapshot / error / note
    text: str


@dataclass
class RenderStats:
    raw_tokens: int = 0
    rendered_tokens: int = 0
    anchors_kept: int = 0
    anchors_lost: int = 0   # 原始历史有、渲染结果中没有的锚点行数（质量代价埋点）
    dups_collapsed: int = 0
    archived: int = 0
    truncated: bool = False


class HistoryCompressor:
    """锚点置顶 + 窗口外结构化摘要 + 内容寻址去重 + retrieve 回放句柄。"""

    def __init__(self, budget_tokens: int, keep_last: int = 2) -> None:
        self.budget = budget_tokens
        self.keep_last = keep_last
        self.entries: list[Entry] = []
        self._archive: dict[str, str] = {}      # obs_id -> 原文（回放句柄）
        self.stats = RenderStats()
        self.llm_calls = 0   # 压缩器侧模型调用埋点（本臂恒 0；三臂接口对齐）

    def ingest(self, step: int, kind: str, text: str) -> None:
        self.entries.append(Entry(step, kind, text))

    def obs_id(self, e: Entry) -> str:
        h = hashlib.sha256(f"{e.step}\x00{e.text}".encode()).hexdigest()[:8]
        return f"obs-{h}"

    def retrieve(self, obs_id: str) -> str | None:
        """按需回放：句柄 → 被压缩原文。"""
        return self._archive.get(obs_id)

    # ---- rendering ----
    def render(self) -> str:
        self._archive.clear()
        # 单次渲染计数器归零（run_task 每步都会渲染；truncated 保持粘滞供溢出判定）
        self.stats.dups_collapsed = 0
        self.stats.archived = 0
        sections: list[str] = []
        anchors: list[str] = []

        for e in self.entries:                      # 锚点行全局收集（保序去重）
            for line in e.text.splitlines():
                if line.startswith(ANCHOR_PREFIXES) and line not in anchors:
                    anchors.append(line)
                    self._archive[self.obs_id(e)] = e.text

        if self.keep_last > 0:
            recent = self.entries[-self.keep_last:]
            older = self.entries[:-self.keep_last]
        else:                                   # keep_last=0：全部归档（测试/极小预算）
            recent, older = [], list(self.entries)

        parts: list[str] = ["## 锚点（关键状态，永不压缩）"]
        parts += [f"- {a}" for a in anchors] or ["- (none)"]

        if older:
            parts.append("## 历史步骤（已结构化压缩，句柄可 retrieve）")
            groups: dict[str, list[Entry]] = {}
            for e in older:
                if e.kind == "snapshot":
                    h = hashlib.sha256(e.text.encode()).hexdigest()
                    groups.setdefault(h, []).append(e)
            done_groups: set[str] = set()
            for e in older:
                if e.kind != "snapshot":
                    oid = self.obs_id(e)
                    self._archive[oid] = e.text
                    head = e.text.splitlines()[0][:48]
                    parts.append(f"- S{e.step:02d} {e.kind}: {head}… [{oid}]")
                    self.stats.archived += 1
                    continue
                h = hashlib.sha256(e.text.encode()).hexdigest()
                group = groups[h]
                if len(group) > 1:                      # 两级哈希去重：同内容折叠一行
                    if h in done_groups:
                        continue
                    done_groups.add(h)
                    oid = self.obs_id(group[0])
                    self._archive[oid] = group[0].text
                    self.stats.dups_collapsed += len(group)
                    parts.append(
                        f"- S{group[0].step:02d}~S{group[-1].step:02d} snapshot "
                        f"[dup×{len(group)} {oid}]"
                    )
                    continue
                oid = self.obs_id(e)
                self._archive[oid] = e.text
                head = e.text.splitlines()[0][:48]
                parts.append(f"- S{e.step:02d} snapshot: {head}… ({len(e.text)}c) [{oid}]")
                self.stats.archived += 1

        window_budget = max(200, self.budget - est_tokens("\n".join(parts)))
        window_lines: list[str] = []
        truncated = False
        for e in reversed(recent):                  # 新→旧装填，装不下即截断
            block = f"## 最近观察 S{e.step:02d} ({e.kind})\n{e.text}"
            cost = est_tokens(block)
            if window_budget - cost >= 0 or not window_lines:
                window_lines.insert(0, block)
                window_budget -= cost
            else:
                truncated = True
        if truncated:
            self.stats.truncated = True
            window_lines.append("…（更早窗口因预算截断，可用句柄检索）")

        sections.append("\n".join(parts))
        if window_lines:
            sections.append("\n".join(window_lines))

        rendered = "\n\n".join(sections)
        self.stats.raw_tokens = est_tokens("\n".join(e.text for e in self.entries)) + 40
        self.stats.rendered_tokens = est_tokens(rendered)
        self.stats.anchors_kept = len(anchors)
        self.stats.anchors_lost = 0  # 锚点白名单按构造零丢失（对照组 NaiveSummarizer 才会丢）
        return rendered


class NaiveSummarizer:
    """对照臂：browser-use 式通用摘要压缩——阈值触发全量折叠，无锚点/去重/句柄。

    摘要为确定性 stub 文本（MVP 不调真模型；真实 LLM 摘要接入位在 provider 层，
    见根目录成本纪律：只用免费节点）。
    A1 语义（ROADMAP §8.3）：stub 路径每次 render 重算并覆盖旧文本——被摘要区
    增长后覆盖范围跟进，不再停在首触时刻；仅 LLM 版（summary_frozen=True）
    的真摘要受保护不被覆盖。
    """

    def __init__(self, budget_tokens: int, trigger: float = 0.8, keep_last: int = 2) -> None:
        self.budget = budget_tokens
        self.trigger = trigger
        self.keep_last = keep_last
        self.entries: list[Entry] = []
        self.summary: str | None = None
        self.summarized_upto = 0
        self.summary_frozen = False   # True ⇒ render 不以 stub 覆盖现有摘要（LLM 版置位）
        self.llm_calls = 0   # 压缩器侧模型调用埋点（stub 恒 0；LLM 版在 render 中递增）
        self.stats = RenderStats()

    def ingest(self, step: int, kind: str, text: str) -> None:
        self.entries.append(Entry(step, kind, text))

    def render(self) -> str:
        total = est_tokens("\n".join(e.text for e in self.entries)) + 40
        self.stats.anchors_lost = 0          # 单次渲染计数器归零（每步都会渲染）
        if total > self.budget * self.trigger:
            if self.summary is None or not self.summary_frozen:   # A1：stub 每次重算
                head = " ".join(
                    e.text.splitlines()[0] for e in self.entries[: -self.keep_last]
                )
                self.summary = f"[summary] 前 {len(self.entries) - self.keep_last} 步操作记录: " \
                               f"{head[:160]}"
            self.summarized_upto = max(
                self.summarized_upto, len(self.entries) - self.keep_last
            )
        parts: list[str] = []
        if self.summary:
            parts.append(self.summary)
        anchor_count = 0
        for e in self.entries[self.summarized_upto :]:
            anchor_count += sum(
                1 for ln in e.text.splitlines() if ln.startswith(ANCHOR_PREFIXES)
            )
            parts.append(f"## 观察 S{e.step:02d} ({e.kind})\n{e.text}")
        rendered = "\n\n".join(parts) or "(empty)"
        self.stats.raw_tokens = total
        self.stats.rendered_tokens = est_tokens(rendered)
        # 对照组没有锚点保护：统计「被摘要吞掉的锚点行数」作为质量代价埋点
        lost = sum(
            1
            for e in self.entries[: self.summarized_upto]
            for ln in e.text.splitlines()
            if ln.startswith(ANCHOR_PREFIXES)
        )
        kept_now = sum(
            1
            for e in self.entries[self.summarized_upto :]
            for ln in e.text.splitlines()
            if ln.startswith(ANCHOR_PREFIXES)
        )
        raw_total = lost + kept_now
        self.stats.anchors_kept = anchor_count
        self.stats.anchors_lost = max(0, raw_total - anchor_count)
        return rendered


class NullCompressor:
    """对照臂「无压缩」：逐字保留全部历史，接口与其余压缩器一致。

    预算超限时 rendered_tokens 直接超预算 → 由 harness 记为溢出/截断事件。
    """

    def __init__(self, budget_tokens: int) -> None:
        self.budget = budget_tokens
        self.entries: list[Entry] = []
        self.stats = RenderStats()
        self.llm_calls = 0   # 压缩器侧模型调用埋点（本臂恒 0；三臂接口对齐）

    def ingest(self, step: int, kind: str, text: str) -> None:
        self.entries.append(Entry(step, kind, text))

    def render(self) -> str:
        rendered = "\n\n".join(
            f"## 观察 S{e.step:02d} ({e.kind})\n{e.text}" for e in self.entries
        )
        anchor_lines = {
            ln.lstrip("- ")
            for e in self.entries
            for ln in e.text.splitlines()
            if ln.startswith(ANCHOR_PREFIXES)
        }
        self.stats.raw_tokens = self.stats.rendered_tokens = est_tokens(rendered)
        self.stats.anchors_kept = len(anchor_lines)
        self.stats.anchors_lost = 0
        return rendered

    def retrieve(self, obs_id: str) -> str | None:  # 接口对齐；无句柄语义
        return None


class NaiveLLMSummarizer(NaiveSummarizer):
    """对照臂升级选项（Phase B）：真 LLM 摘要版 naive。

    对照公平性（ROADMAP §2.4）：与 a11ypilot 臂同模型、同触发阈值、同预算；
    摘要调用次数由 llm_calls 埋点——a11ypilot 臂压缩零模型调用，这笔
    「naive 多付的摘要成本」本身就是对比结论的一部分。摘要失败时降级回
    stub 文本（免费端点不可用不拖垮实验）。
    """

    def __init__(self, budget_tokens: int, trigger: float = 0.8, keep_last: int = 2,
                 summarize_fn=None) -> None:
        super().__init__(budget_tokens, trigger=trigger, keep_last=keep_last)
        self.summarize_fn = summarize_fn   # Callable[[str], str]；None 时等同父类
        self.llm_calls = 0

    def render(self) -> str:
        total = est_tokens("\n".join(e.text for e in self.entries)) + 40
        # 触发守卫用「未冻结」而非「summary 为空」：主环每步渲染，首次触发时
        # entries 常≤keep_last，stub 会先占住 summary 槽位——若只看 None，
        # 真摘要将永无调用机会（A1 冻结语义：stub 滚动让位于一次真摘要）。
        if (
            self.summarize_fn is not None
            and not self.summary_frozen
            and total > self.budget * self.trigger
            and len(self.entries) > self.keep_last
        ):
            raw = "\n".join(
                f"S{e.step} [{e.kind}] {e.text}"
                for e in self.entries[: -self.keep_last]
            )
            try:
                text = self.summarize_fn(raw)
                self.llm_calls += 1
                self.summary = f"[summary by {getattr(self.summarize_fn, 'model', 'llm')}] " \
                               f"{text.strip()[:400]}"
                self.summary_frozen = True   # 真摘要一次生成后冻结（A1：stub 不覆盖）
                self.summarized_upto = len(self.entries) - self.keep_last
            except Exception:
                pass                        # 降级：父类 stub 路径接管（保持滚动重算）
        return super().render()


def anchors_in(entries_text: str) -> int:
    """原始历史中的锚点行总数（用于计算各配置 anchors_lost）。"""
    return sum(
        1 for ln in entries_text.splitlines() if ln.startswith(ANCHOR_PREFIXES)
    )


def anchors_present_in_render(rendered: str) -> set[str]:
    return {
        ln.strip("- ")
        for ln in rendered.splitlines()
        if ln.lstrip("- ").startswith(ANCHOR_PREFIXES)
    }
