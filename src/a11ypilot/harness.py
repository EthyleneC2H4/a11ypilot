"""三方对比评测 harness（招牌实验骨架，提案 §5 压缩器专项）。

配置臂：
  no-compress      —— NullCompressor：逐字历史（长程必溢出）
  naive-summarize  —— NaiveSummarizer：browser-use 式阈值触发全量摘要（丢锚点）
  a11ypilot        —— HistoryCompressor：锚定 + 去重 + 句柄（本仓库主张）

指标：成功率 / 平均步数 / prompt token 总量 / 溢出率 / 锚点丢失数。
每配置 repeats 次重复（确定性策略下结果一致，接口为真模型方差留位），
bootstrap CI 由 run_suite 提供（种子化，可复现）。
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from .compressor import (
    HistoryCompressor,
    NaiveLLMSummarizer,
    NaiveSummarizer,
    NullCompressor,
)
from .fake_browser import BrowserState, FakeBrowser
from .loop import EpisodeResult, ScriptedPolicy, run_task
from .policy import AnchorGatePolicy, LLMPolicy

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

TASKS = {"long-checkout-15": LONG_TASK_PLAN}   # canonical 单任务（招牌数字口径）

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
    success_ci: tuple[float, float] | None = None    # bootstrap 95% CI（percentile）
    overflow_ci: tuple[float, float] | None = None
    avg_llm_calls: float | None = None   # A2 审计口径：每回合策略层模型调用均值；None=未采集
    avg_summary_llm_calls: float | None = None   # A2 闭环：每回合压缩器侧（摘要）调用均值


def _arm_report(arm: str, episodes: list[EpisodeResult],
                success_ci: tuple[float, float] | None = None,
                overflow_ci: tuple[float, float] | None = None) -> ArmReport:
    """episodes → 臂级汇总（A2：策略层与压缩器侧 llm_calls 分列聚合，四条评测通路共用）。"""
    n = len(episodes)
    return ArmReport(
        arm=arm,
        success_rate=sum(e.success for e in episodes) / n,
        avg_steps=sum(e.steps for e in episodes) / n,
        avg_prompt_tokens=int(sum(e.prompt_tokens for e in episodes) / n),
        overflow_rate=sum(e.overflow for e in episodes) / n,
        avg_anchors_lost=sum(e.anchors_lost for e in episodes) / n,
        success_ci=success_ci,
        overflow_ci=overflow_ci,
        avg_llm_calls=sum(e.llm_calls for e in episodes) / n if n else None,
        avg_summary_llm_calls=(
            sum(e.summary_llm_calls for e in episodes) / n if n else None
        ),
    )


def run_episode(arm: str, plan: list[str], budget: int = BUDGET_TOKENS) -> EpisodeResult:
    state = BrowserState(fail_once={"Add to cart"})   # 每回合重置站点与故障注入
    browser = FakeBrowser(state)
    policy = ScriptedPolicy(list(plan))
    return run_task(browser, policy, task_name=arm, budget_tokens=budget,
                    compressor=make_arm(arm, budget)())


def evaluate(repeats: int = 3, budget: int = BUDGET_TOKENS) -> list[ArmReport]:
    """canonical 单任务评测（招牌数字口径：15 步任务 × repeats）。

    套件级评测用 run_suite（Phase C）。
    """
    reports = []
    for arm in ARMS:
        factory = make_arm(arm, budget)
        episodes: list[EpisodeResult] = []
        for _ in range(repeats):
            state = BrowserState(fail_once={"Add to cart"})
            browser = FakeBrowser(state)
            episodes.append(
                run_task(browser, ScriptedPolicy(list(LONG_TASK_PLAN)),
                         task_name="long-checkout-15",
                         budget_tokens=budget, compressor=factory())
            )
        reports.append(_arm_report(arm, episodes))
    return reports


# ---- Phase C：任务套件评测 + bootstrap CI ----

DEFAULT_SEED = 20260825     # 实验可复现：bootstrap 重采样种子（AGENTS.md #5）


@dataclass
class EpisodeRecord:
    task: str
    arm: str
    category: str
    success: bool
    steps: int
    prompt_tokens: int
    overflow: bool
    anchors_lost: int
    llm_calls: int = 0             # A2：策略层模型调用数（套件级审计透出用）
    summary_llm_calls: int = 0     # A2 闭环：压缩器侧摘要调用数（naive-LLM 臂专用埋点）
    traces_summary: str = ""       # 失败案例附录用：末几步动作摘要


@dataclass
class SuiteReport:
    arms: list[ArmReport]
    records: list[EpisodeRecord]
    budget: int
    repeats: int
    n_tasks: int
    seed: int

    def records_for(self, arm: str) -> list[EpisodeRecord]:
        return [r for r in self.records if r.arm == arm]

    def failures(self) -> list[EpisodeRecord]:
        return [r for r in self.records if not r.success]


def bootstrap_ci(values: list[float], n_boot: int = 1000,
                 seed: int = DEFAULT_SEED) -> tuple[float, float]:
    """percentile bootstrap CI；确定性策略下方差为零 → 退化区间（诚实呈现）。"""
    rng = random.Random(seed)
    n = len(values)
    if n == 0:
        return (0.0, 0.0)
    stats = sorted(
        sum(rng.choices(values, k=n)) / n for _ in range(n_boot)
    )
    lo = stats[int(0.025 * n_boot)]
    hi = stats[min(n_boot - 1, int(0.975 * n_boot))]
    return (lo, hi)


def run_suite(
    repeats: int = 5,
    budget: int = BUDGET_TOKENS,
    tasks: list | None = None,
    seed: int = DEFAULT_SEED,
) -> SuiteReport:
    """全套件三方对比：每任务 × 每臂 × repeats，产出逐回合记录与臂级报告。"""
    from .tasks import suite_tasks

    the_tasks = tasks if tasks is not None else suite_tasks()
    records: list[EpisodeRecord] = []
    for t in the_tasks:
        for arm in ARMS:
            factory = make_arm(arm, budget)
            for rep in range(repeats):
                state = BrowserState(fail_once=set(t.fail_once))
                browser = FakeBrowser(state)
                res = run_task(browser, ScriptedPolicy(list(t.plan)),
                               task_name=t.name, budget_tokens=budget,
                               compressor=factory(), accept=t.accepts)
                tail = " > ".join(x.action.split(" (")[0] for x in res.traces[-4:])
                records.append(
                    EpisodeRecord(
                        task=t.name, arm=arm, category=t.category,
                        success=res.success, steps=res.steps,
                        prompt_tokens=res.prompt_tokens, overflow=res.overflow,
                        anchors_lost=res.anchors_lost, llm_calls=res.llm_calls,
                        summary_llm_calls=res.summary_llm_calls,
                        traces_summary=tail,
                    )
                )

    return SuiteReport(
        arms=_suite_arm_reports(records, seed), records=records, budget=budget,
        repeats=repeats, n_tasks=len(the_tasks), seed=seed,
    )


def _suite_arm_reports(records: list[EpisodeRecord], seed: int) -> list[ArmReport]:
    """records → 臂级报告。run_suite / evaluate_llm_suite 共用聚合口径。

    每臂 bootstrap 种子用稳定索引偏移——勿用 hash(arm)：Python 字符串哈希
    跨进程随机化，方差非零时 CI 将不可复现（离线哨兵因零方差未拦住该潜伏
    缺陷，套件级真模型评测一有方差即暴露）。
    """
    arms: list[ArmReport] = []
    for i, arm in enumerate(ARMS):
        recs = [r for r in records if r.arm == arm]
        n = len(recs)
        succ_vals = [1.0 if r.success else 0.0 for r in recs]
        ovf_vals = [1.0 if r.overflow else 0.0 for r in recs]
        arms.append(
            ArmReport(
                arm=arm,
                success_rate=sum(succ_vals) / n,
                avg_steps=sum(r.steps for r in recs) / n,
                avg_prompt_tokens=int(sum(r.prompt_tokens for r in recs) / n),
                overflow_rate=sum(ovf_vals) / n,
                avg_anchors_lost=sum(r.anchors_lost for r in recs) / n,
                success_ci=bootstrap_ci(succ_vals, seed=seed + i * 137),
                overflow_ci=bootstrap_ci(ovf_vals, seed=seed + 500 + i * 137),
                avg_llm_calls=sum(r.llm_calls for r in recs) / n if n else None,
                avg_summary_llm_calls=(
                    sum(r.summary_llm_calls for r in recs) / n if n else None
                ),
            )
        )
    return arms


# ---- Phase B：上下文读取策略下的三方分化（离线确定性）----

DIVERGENCE_PLAN = [
    "goto:search",
    "click:Wireless Mouse M100",
    "click:Add to cart",           # fail_once 注入 → 状态机重试
    "goto:promo",                  # 填充段：把含 CART 锚点的快照推出 naive 尾部窗口，
    "click:Back to search",        # 同时抬高 gate 前 raw 总量使 naive 预算内必然触发摘要
    "goto:home",
    "click:Search products",
    "@ANCHOR_GATE",                # 决策依赖 "CART: 1" 是否仍在渲染上下文中
    "goto:cart",
    "click:Checkout",
    "type:email|buyer@example.com",
    "click:Place order",
    "done",
]
REQUIRED_CART_ANCHOR = "CART: 1"
# 分化实验预算（校准窗口 [230, 415]，依据见 test_phase_b_divergence 注释）：
# 须满足 gate 前 naive raw(~330t) > 0.8*budget 触发摘要，且 ours 全程
# rendered(峰值 ~225t) <= budget 不溢出——两端约束的交集。
DIVERGENCE_BUDGET = 400


def run_divergence_episode(arm: str, budget: int = DIVERGENCE_BUDGET) -> EpisodeResult:
    """同一上下文读取型策略（AnchorGatePolicy）跑单臂一回合。

    机制：naive 臂在 gate 检查点已把 "CART: 1" 摘要蒸发 → 策略诚实放弃；
    a11ypilot 臂锚点白名单保住锚点；no-compress 臂逐字保留（但溢出）。
    """
    state = BrowserState(fail_once={"Add to cart"})
    browser = FakeBrowser(state)
    policy = AnchorGatePolicy(DIVERGENCE_PLAN, REQUIRED_CART_ANCHOR)
    return run_task(browser, policy, task_name=f"divergence-{arm}",
                    budget_tokens=budget,
                    compressor=make_arm(arm, budget)(),
                    goal="购买一只 Wireless Mouse M100 并确认进入购物车")


def evaluate_divergence(repeats: int = 3, budget: int = DIVERGENCE_BUDGET) -> list[ArmReport]:
    """分化实验：三臂同策略，成功率由压缩质量决定。"""
    reports = []
    for arm in ARMS:
        episodes = [run_divergence_episode(arm, budget) for _ in range(repeats)]
        reports.append(_arm_report(arm, episodes))
    return reports


def make_naive_llm_arm(provider, budget: int):
    """naive 臂真 LLM 摘要版工厂（Phase B）：summarize_fn 走同一免费端点。

    对照公平性（ROADMAP §2.4）：与策略层共用同一 provider 实例（同模型同
    参数）；摘要调用次数由 NaiveLLMSummarizer.llm_calls 埋点，经
    EpisodeResult.summary_llm_calls 透出至报告「avg 摘要调用」列——
    a11ypilot/no-compress 臂压缩零模型调用，这笔「naive 多付的摘要成本」
    在该列独立可见，与策略层 avg LLM 调用列分开审计。
    """
    def summarize(raw: str) -> str:
        return provider.complete(
            "把浏览器操作历史压缩为一段要点摘要，保留页名与关键状态行，"
            "不超过 120 字。",
            raw,
            max_tokens=256,
        )

    summarize.model = getattr(provider, "model", "llm")   # 摘要前缀标注来源模型
    return lambda: NaiveLLMSummarizer(budget, summarize_fn=summarize)


def evaluate_llm(provider, repeats: int = 1, budget: int = BUDGET_TOKENS) -> list[ArmReport]:
    """LLMPolicy 三臂对比（Phase B 真模型通路；免费端点限流请控制 repeats）。

    对照公平性：三臂共享同一 provider 实例（同模型同参数）；naive 臂经
    make_naive_llm_arm 升级为真 LLM 摘要版——摘要调用独立埋点
    （EpisodeResult.summary_llm_calls → ArmReport.avg_summary_llm_calls），
    与策略层 llm_calls 分列审计。
    """
    reports = []
    goal = "在 ShopLocal 购买 Wireless Mouse M100 并完成下单"
    for arm in ARMS:
        factory = (make_naive_llm_arm(provider, budget)
                   if arm == "naive-summarize" else make_arm(arm, budget))
        episodes: list[EpisodeResult] = []
        for _ in range(repeats):
            state = BrowserState(fail_once={"Add to cart"})
            browser = FakeBrowser(state)
            policy = LLMPolicy(provider)
            episodes.append(
                run_task(browser, policy, task_name=f"llm-{arm}",
                         budget_tokens=budget, compressor=factory(),
                         goal=goal)
            )
        reports.append(_arm_report(arm, episodes))
    return reports


# ---- v1.0-② 扩样本量：LLMPolicy 套件级真模型评测 ----

def live_suite_tasks() -> list:
    """真模型套件评测的代表性子集（八任务覆盖七类，控免费端点额度）。

    选择原则：每类至少一个代表 + 难度梯度（双物品合并、双重故障注入、
    登录→心愿单全链路）；navigation 选 deep-navigation-tour——其 accept
    断言最强（终点须无副作用），不是恒真弱验收。
    全套 25 任务 ×3 臂 ≈ 数百次端点调用；先以本子集出数，扩全量是后续选项。
    """
    from .tasks import TASKS

    names = (
        "long-checkout-15",         # purchase：canonical 同款（含故障恢复）
        "two-item-cart",            # purchase：双物品合并下单
        "deep-navigation-tour",     # navigation：无副作用强验收
        "filter-budget-buy",        # filter：筛选后购买
        "login-wishlist-checkout",  # form：登录→心愿单→结算全链路
        "wishlist-to-cart-buy",     # wishlist：一键移入购物车后下单
        "recover-two-failures",     # error-recovery：两个元素各注一次故障
        "order-history-verify",     # post-purchase：下单后订单核验
    )
    return [TASKS[n] for n in names]


class EndpointUnavailable(RuntimeError):
    """连续多回合 provider_error——端点不可用/配额耗尽，继续跑只会产废数据。"""


PROVIDER_ERROR_STREAK_LIMIT = 3   # 连续 N 个回合 provider_error 即中止套件


def evaluate_llm_suite(
    provider,
    tasks: list | None = None,
    budget: int = BUDGET_TOKENS,
    repeats: int = 1,
    seed: int = DEFAULT_SEED,
) -> SuiteReport:
    """LLMPolicy 套件级三方对比（v1.0-② 扩样本量通路）。

    与 run_suite（ScriptedPolicy）共用 EpisodeRecord/SuiteReport/bootstrap CI
    聚合与 report.py 渲染管线；差异仅两处：策略层换 LLMPolicy（读压缩后上下文
    决策），naive 臂经 make_naive_llm_arm 升级真 LLM 摘要。对照公平性同
    evaluate_llm：三臂共享同一 provider 实例（同模型同参数）。

    端点故障语义（诚实口径）：provider 重试耗尽抛 ProviderError → LLMPolicy
    转 fail:provider_error → 计为该回合失败、不剔除；但连续
    PROVIDER_ERROR_STREAK_LIMIT 个回合都是 provider_error 时判定端点不可用
    （2026-08-26 实测：429 配额打满后 52/75 回合成废数据），抛
    EndpointUnavailable 立即中止——省下剩余额度等恢复后重跑（缓存使已完成
    部分零成本重放）。孤立的单次端点错误不受影响，照旧诚实计入。
    """
    the_tasks = tasks if tasks is not None else live_suite_tasks()
    records: list[EpisodeRecord] = []
    error_streak = 0
    for t in the_tasks:
        for arm in ARMS:
            factory = (make_naive_llm_arm(provider, budget)
                       if arm == "naive-summarize" else make_arm(arm, budget))
            for _rep in range(repeats):
                state = BrowserState(fail_once=set(t.fail_once))
                browser = FakeBrowser(state)
                res = run_task(browser, LLMPolicy(provider), task_name=t.name,
                               budget_tokens=budget, compressor=factory(),
                               goal=t.goal, accept=t.accepts)
                tail = " > ".join(x.action.split(" (")[0] for x in res.traces[-4:])
                records.append(
                    EpisodeRecord(
                        task=t.name, arm=arm, category=t.category,
                        success=res.success, steps=res.steps,
                        prompt_tokens=res.prompt_tokens, overflow=res.overflow,
                        anchors_lost=res.anchors_lost, llm_calls=res.llm_calls,
                        summary_llm_calls=res.summary_llm_calls,
                        traces_summary=tail,
                    )
                )
                error_streak = (
                    error_streak + 1 if "provider_error" in tail else 0
                )
                if error_streak >= PROVIDER_ERROR_STREAK_LIMIT:
                    raise EndpointUnavailable(
                        f"连续 {error_streak} 回合 provider_error——端点不可用"
                        f"或配额耗尽，已在 {len(records)} 回合后中止（结果无效，"
                        "勿引用）；待额度恢复重跑，缓存回放零成本。"
                    )
    return SuiteReport(
        arms=_suite_arm_reports(records, seed), records=records, budget=budget,
        repeats=repeats, n_tasks=len(the_tasks), seed=seed,
    )
