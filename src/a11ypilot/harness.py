"""三方对比评测 harness（招牌实验骨架，提案 §5 压缩器专项）。

配置臂：
  no-compress      —— NullCompressor：逐字历史（长程必溢出）
  naive-summarize  —— NaiveSummarizer：browser-use 式阈值触发全量摘要（丢锚点）
  a11ypilot        —— HistoryCompressor：锚定 + 去重 + 句柄（本仓库主张）

指标：成功率 / 平均步数 / prompt token 总量 / 溢出率 / 锚点丢失数。
每配置 repeats 次重复（确定性策略下结果一致，接口为真模型方差留位），
bootstrap CI 在接真模型后启用——MVP 报告均值并诚实标注。
"""

from __future__ import annotations

from dataclasses import dataclass

from .compressor import HistoryCompressor, NaiveSummarizer, NullCompressor
from .fake_browser import BrowserState, FakeBrowser
from .loop import EpisodeResult, ScriptedPolicy, run_task

BUDGET_TOKENS = 450   # 刻意收紧的上下文预算，让 15 步任务区分三臂（真实窗口同理放大）

LONG_TASK_PLAN = [
    "goto:home",
    "goto:promo",                  # 绕路：真实任务里的探索噪声
    "click:Back to search",
    "type:query|wireless mouse",
    "click:Go",
    "click:Wireless Mouse M100",
    "click:Add to cart",           # 首次点击注入失败 → 状态机重试
    "goto:cart",
    "click:Checkout",
    "type:email|buyer@example.com",
    "type:full name|Yixi Wang",
    "click:Place order",
    "extract:order id",
    "done",
]

TASKS = {"long-checkout-15": LONG_TASK_PLAN}


def make_arm(name: str, budget: int):
    if name == "no-compress":
        return lambda: NullCompressor(budget)
    if name == "naive-summarize":
        return lambda: NaiveSummarizer(budget)
    if name == "a11ypilot":
        return lambda: HistoryCompressor(budget, keep_last=2)
    raise ValueError(f"未知配置臂 {name}")


ARMS = ("no-compress", "naive-summarize", "a11ypilot")


@dataclass
class ArmReport:
    arm: str
    success_rate: float
    avg_steps: float
    avg_prompt_tokens: int
    overflow_rate: float
    avg_anchors_lost: float


def run_episode(arm: str, plan: list[str], budget: int = BUDGET_TOKENS) -> EpisodeResult:
    state = BrowserState(fail_once={"Add to cart"})   # 每回合重置站点与故障注入
    browser = FakeBrowser(state)
    policy = ScriptedPolicy(list(plan))
    return run_task(browser, policy, task_name=arm, budget_tokens=budget,
                    compressor=make_arm(arm, budget)())


def evaluate(repeats: int = 3, budget: int = BUDGET_TOKENS) -> list[ArmReport]:
    reports = []
    for arm in ARMS:
        factory = make_arm(arm, budget)
        episodes: list[EpisodeResult] = []
        for _plan_name, plan in TASKS.items():
            for _ in range(repeats):
                state = BrowserState(fail_once={"Add to cart"})
                browser = FakeBrowser(state)
                policy = ScriptedPolicy(list(plan))
                episodes.append(
                    run_task(browser, policy, task_name=_plan_name,
                             budget_tokens=budget, compressor=factory())
                )
        n = len(episodes)
        reports.append(
            ArmReport(
                arm=arm,
                success_rate=sum(e.success for e in episodes) / n,
                avg_steps=sum(e.steps for e in episodes) / n,
                avg_prompt_tokens=int(sum(e.prompt_tokens for e in episodes) / n),
                overflow_rate=sum(e.overflow for e in episodes) / n,
                avg_anchors_lost=sum(e.anchors_lost for e in episodes) / n,
            )
        )
    return reports
