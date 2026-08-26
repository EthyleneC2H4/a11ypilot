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

from .browser import Browser
from .compressor import (
    HistoryCompressor,
    NaiveSummarizer,
    NullCompressor,
    RenderStats,
    est_tokens,
)
from .failure_kb import FailureKB, FailureRecord
from .obs import dom_diff, find_ref
from .policy import Policy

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
    llm_calls: int = 0     # 策略层 LLM 调用次数（三臂成本对称性审计；脚本策略=0）
    summary_llm_calls: int = 0   # 压缩器侧模型调用次数（naive-LLM 摘要成本审计；离线 stub 恒 0）


class ScriptedPolicy:
    """脚本策略（Policy 协议实现）：按计划推进；错误观察不推进指针。

    next_action(context) 的 context 参数被忽略——脚本不读上下文；
    这正是 MVP「三臂成功率相同」的原因，Phase B 的 LLMPolicy 才真正读。
    """

    def __init__(self, plan: list[str]) -> None:
        self.plan = plan
        self.cursor = 0

    def start(self, goal: str) -> None:
        return

    def next_action(self, context: str = "") -> str:
        return self.plan[self.cursor]

    def observe_error(self, obs_text: str) -> None:
        return

    def advance(self) -> None:
        self.cursor += 1

    @property
    def exhausted(self) -> bool:
        return self.cursor >= len(self.plan)


def resolve_and_execute(browser: Browser, action: str, latest_snapshot: str):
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
    browser: Browser,
    policy: Policy,
    task_name: str,
    budget_tokens: int,
    compressor: HistoryCompressor | NaiveSummarizer | NullCompressor | None,
    goal_marker: str = "order id:",
    goal: str = "",
    accept=None,
    kb: FailureKB | None = None,
) -> EpisodeResult:
    """单任务单次执行。

    溢出率形式化口径（提案 §4.4）：模型实际收到的上下文（rendered）超过预算，
    即「触达窗口上限或触发截断事件」——按步累计，任务级布尔。

    token 记账语义（招牌数字契约）：每成功执行一步后累计 mem.render() 的
    token——该渲染同时作为下一步 next_action(context) 的策略输入；重试与
    终态步不重复计入。LLM 策略的额外调用成本单独埋点（policy.llm_calls）。
    A3 口径注明（ROADMAP §8.3）：重试迭代与终态步不渲染、不计入
    prompt_tokens；LLM 策略下重试真实发生的 API 调用由 EpisodeResult.llm_calls
    单独体现——引用 token 数时须注明「重试步不计」，报告页口径说明同步。

    accept：任务验收函数（browser → bool）。None 时默认订单判定（下单类
    任务语义）；Phase C 任务集按任务注入各自断言。

    kb：失败经验库（Phase D）。经验写入时机自动化——重试后成功记
    (任务, 报错原文, 重试动作)；MAX_RETRY 用尽记 (任务, 报错原文, 放弃)。
    """
    mem = compressor or NullCompressor(budget_tokens)
    policy.start(goal)
    traces: list[StepTrace] = []
    prompt_tokens = 0
    overflow = False
    step = 0
    success = False
    prev_snapshot = browser.snapshot()
    retries = 0
    last_error_text = ""
    # 策略首步输入 = 初始页面观察：空历史下压缩是恒等变换，此处不经压缩器
    # 直接喂原始快照（不触碰 prompt_tokens 记账——那从首个成功步的 render
    # 起算）。修复 LLMPolicy 冷启动盲区：否则首步只见「(空)」，模型只能瞎猜。
    current_ctx = prev_snapshot

    while not policy.exhausted and step < 60:
        action = policy.next_action(current_ctx)
        step += 1
        obs_kind, obs_text = resolve_and_execute(browser, action, prev_snapshot)

        if obs_kind == "terminal":
            mem.ingest(step, "note", obs_text)
            traces.append(StepTrace(step, action, "terminal"))
            if action.startswith("done"):
                success = accept(browser) if accept is not None else browser.order_placed()
                break
            policy.advance()
            continue

        mem.ingest(step, obs_kind, obs_text)

        # ---- 失败恢复状态机：报错 → diff → 重 grounding → 有限重试 ----
        if obs_kind == "error":
            policy.observe_error(obs_text)
            last_error_text = obs_text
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
            if kb is not None:           # Phase D：giveup 自动归档
                kb.record(FailureRecord(
                    task_name, obs_text,
                    f"MAX_RETRY({MAX_RETRY}) 用尽后放弃；建议人工核对 grounding",
                ))
            traces.append(StepTrace(step, action, "giveup"))
            break

        retried_after_error = retries > 0 and last_error_text
        err_for_kb = last_error_text
        retries = 0
        last_error_text = ""
        policy.advance()

        if kb is not None and retried_after_error:   # Phase D：重试成功自动归档
            kb.record(FailureRecord(task_name, err_for_kb,
                                    f"重试同一动作成功: {action}"))

        ctx = mem.render()               # 每步渲染的上下文 = 下一步 prompt 的历史部分
        prompt_tokens += est_tokens(ctx)
        current_ctx = ctx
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
        llm_calls=getattr(policy, "llm_calls", 0),
        summary_llm_calls=getattr(mem, "llm_calls", 0),
    )
