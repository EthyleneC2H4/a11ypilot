"""主环与失败恢复状态机：重试不推进计划、溢出口径、终态成功。"""

from __future__ import annotations

from a11ypilot.compressor import HistoryCompressor
from a11ypilot.fake_browser import BrowserState, FakeBrowser
from a11ypilot.harness import BUDGET_TOKENS, LONG_TASK_PLAN, run_episode
from a11ypilot.loop import MAX_RETRY, ScriptedPolicy, run_task

PLAN = [
    "goto:search",
    "click:Wireless Mouse M100",
    "click:Add to cart",
    "click:View cart",
    "click:Checkout",
    "type:email|buyer@example.com",
    "click:Place order",
    "extract:order id",
    "done",
]


def _run(flaky: bool, compressor=None):
    browser = FakeBrowser(
        BrowserState(fail_once={"Add to cart"} if flaky else set())
    )
    policy = ScriptedPolicy(list(PLAN))
    return run_task(browser, policy, "t", BUDGET_TOKENS,
                    compressor or HistoryCompressor(BUDGET_TOKENS)), browser


def test_clean_run_succeeds_with_exact_steps():
    res, browser = _run(flaky=False)
    assert res.success is True and browser.state.order_id is not None
    kinds = [t.obs_kind for t in res.traces]
    assert "error" not in kinds
    assert res.steps == len(PLAN)


def test_injected_failure_retried_without_losing_plan():
    res, browser = _run(flaky=True)
    assert res.success is True                              # 重试后走完计划
    err_steps = [t for t in res.traces if t.obs_kind == "error"]
    assert err_steps and err_steps[0].retries_used == 1
    assert "retry" in err_steps[0].action                   # diff 行数已记录


def test_giveup_after_max_retry():
    plan = ["goto:search", "click:Add to cart", "done"]     # 错误元素：永远 grounding 失败
    browser = FakeBrowser(BrowserState())
    policy = ScriptedPolicy(plan)
    res = run_task(browser, policy, "t", BUDGET_TOKENS,
                   HistoryCompressor(BUDGET_TOKENS))
    assert res.success is False
    assert res.traces[-1].obs_kind == "giveup"
    # 恰好 MAX_RETRY 次重试尝试后放弃（giveup 是独立终态，不计入 error）
    retries_logged = [t for t in res.traces if t.obs_kind == "error"]
    assert len(retries_logged) == MAX_RETRY
    assert retries_logged[-1].retries_used == MAX_RETRY


def test_unparsable_action_is_error():
    browser = FakeBrowser(BrowserState())
    policy = ScriptedPolicy(["teleport:home"])
    res = run_task(browser, policy, "t", BUDGET_TOKENS,
                   HistoryCompressor(BUDGET_TOKENS))
    assert res.traces[0].obs_kind == "error"
    assert "unparsable" in res.raw_history or any("unparsable" in t.action for t in res.traces)


def test_overflow_flag_for_verbatim_history_under_tight_budget():
    res, _browser = _run(flaky=False)                        # 压缩臂，预算 700 不溢出
    assert res.overflow is False
    no_comp = run_episode("no-compress", PLAN, budget=300)   # 无压缩臂收紧预算
    assert no_comp.overflow is True                          # 触达窗口上限事件发生


def test_done_without_order_fails_goal():
    plan = ["goto:search", "done"]                           # 没下单就宣布完成
    res = run_task(FakeBrowser(BrowserState()), ScriptedPolicy(plan), "t",
                   BUDGET_TOKENS, HistoryCompressor(BUDGET_TOKENS))
    assert res.success is False


def test_long_harness_episode_end_to_end():
    res = run_episode("a11ypilot", LONG_TASK_PLAN)
    assert res.success is True
    assert res.steps >= len(LONG_TASK_PLAN)                  # 含一次失败重试
    assert res.stats is not None and res.stats.dups_collapsed >= 1  # 绕路产生重复快照
