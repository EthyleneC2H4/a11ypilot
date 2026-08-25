"""Planner/Executor 主环 + 显式失败恢复状态机（提案 §3 planner/）。

动作空间照抄 Stagehand 三原语思想，收敛为五原语（比自由 ReAct 更易归因评分）：
    goto:<page> | click:<name> | type:<name>|<text> | extract | done | fail

重试状态机：报错 → dom_diff 定位变化 → 重新 grounding → 有限回退
（MAX_RETRY 次仍失败 → fail）。策略层为可注入接口：ScriptedPolicy 用于
离线确定性评测；W1 接真模型时替换为 LLMPolicy（免费节点，见根 README）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .compressor import (
    HistoryCompressor,
    NaiveSummarizer,
    NullCompressor,
    RenderStats,
    est_tokens,
)
from .fake_browser import FakeBrowser
from .obs import dom_diff, find_ref

MAX_RETRY = 2

ACTION_RE = re.compile(r"^(goto|click|type|extract|done|fail)\b")


@dataclass
class StepTrace:
    step: int
    action: str
    obs_kind: str          # snapshot / error / terminal
    retries_used: int = 0


@dataclass
class EpisodeResult:
    success: bool
    steps: int
    prompt_tokens: int     # Σ 各步渲染上下文 token（prompt 成本代理）
    overflow: bool         # 溢出率分子：触达预算或发生截断的任务
    anchors_lost: int
    traces: list[StepTrace] = field(default_factory=list)
    raw_history: str = ""
    final_context: str = ""
    stats: RenderStats | None = None


class ScriptedPolicy:
    """脚本策略：按计划推进；错误观察不推进指针（交给状态机重试同一意图）。"""

    def __init__(self, plan: list[str]) -> None:
        self.plan = plan
        self.cursor = 0

    def next_action(self) -> str:
        return self.plan[self.cursor]

    def advance(self) -> None:
        self.cursor += 1

    @property
    def exhausted(self) -> bool:
        return self.cursor >= len(self.plan)


def resolve_and_execute(browser: FakeBrowser, action: str, latest_snapshot: str):
    """名字 → ref 的 grounding + 执行。返回 (obs_kind, obs_text)。"""
    m = ACTION_RE.match(action)
    if not m:
        return "error", f"ERROR: unparsable action '{action}'"
    verb = m.group(1)
    arg = action[len(verb):].lstrip(":").strip()
    if verb == "goto":
        return browser.goto(arg)
    if verb in ("extract", "done", "fail"):
        return "terminal", f"OBSERVE: {arg or 'final state captured'}"
    if verb == "click":
        ref = find_ref(latest_snapshot, arg)
        if ref is None:
            return "error", f"ERROR: grounding failed: no element named '{arg}'"
        return browser.click(ref)
    # type:<name>|<text>
    if "|" not in arg:
        return "error", f"ERROR: type needs 'name|text', got '{action}'"
    name, text = arg.split("|", 1)
    ref = find_ref(latest_snapshot, name)
    if ref is None:
        return "error", f"ERROR: grounding failed: no element named '{name}'"
    return browser.type_text(ref, text)


def run_task(
    browser: FakeBrowser,
    policy: ScriptedPolicy,
    task_name: str,
    budget_tokens: int,
    compressor: HistoryCompressor | NaiveSummarizer | NullCompressor | None,
    goal_marker: str = "order id:",
) -> EpisodeResult:
    """单任务单次执行。

    溢出率形式化口径（提案 §4.4）：模型实际收到的上下文（rendered）超过预算，
    即「触达窗口上限或触发截断事件」——按步累计，任务级布尔。
    """
    mem = compressor or NullCompressor(budget_tokens)
    traces: list[StepTrace] = []
    prompt_tokens = 0
    overflow = False
    step = 0
    success = False
    prev_snapshot = browser.snapshot()
    retries = 0

    while not policy.exhausted and step < 60:
        action = policy.next_action()
        step += 1
        obs_kind, obs_text = resolve_and_execute(browser, action, prev_snapshot)

        if obs_kind == "terminal":
            mem.ingest(step, "note", obs_text)
            traces.append(StepTrace(step, action, "terminal"))
            if action.startswith("done"):
                success = browser.state.order_id is not None
                break
            policy.advance()
            continue

        mem.ingest(step, obs_kind, obs_text)

        # ---- 失败恢复状态机：报错 → diff → 重 grounding → 有限重试 ----
        if obs_kind == "error":
            diff = dom_diff(prev_snapshot, browser.last_snapshot_text)
            if retries < MAX_RETRY:
                retries += 1
                traces.append(
                    StepTrace(
                        step=step,
                        action=f"{action} (retry {retries}, diff={len(diff)} lines)",
                        obs_kind="error",
                        retries_used=retries,
                    )
                )
                continue                 # 不推进计划指针：重新执行同一意图
            traces.append(StepTrace(step, action, "giveup"))
            break

        retries = 0
        policy.advance()

        ctx = mem.render()               # 每步渲染的上下文 = 下一步 prompt 的历史部分
        prompt_tokens += est_tokens(ctx)
        if mem.stats.rendered_tokens > budget_tokens or mem.stats.truncated:
            overflow = True
        traces.append(StepTrace(step, action, obs_kind))
        prev_snapshot = browser.last_snapshot_text

    rendered_final = mem.render()
    raw_history = "\n\n".join(f"S{e.step} [{e.kind}]\n{e.text}" for e in mem.entries)
    return EpisodeResult(
        success=success,
        steps=step,
        prompt_tokens=prompt_tokens,
        overflow=overflow,
        anchors_lost=mem.stats.anchors_lost,
        traces=traces,
        raw_history=raw_history,
        final_context=rendered_final,
        stats=mem.stats,
    )
