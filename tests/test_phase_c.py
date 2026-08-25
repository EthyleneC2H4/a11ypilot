"""Phase C：任务套件哨兵 + SuiteReport 不变量 + HTML 报告生成。"""

from __future__ import annotations

from a11ypilot.fake_browser import BrowserState, FakeBrowser
from a11ypilot.harness import (
    ARMS,
    BUDGET_TOKENS,
    DEFAULT_SEED,
    bootstrap_ci,
    evaluate,
    make_arm,
    run_suite,
)
from a11ypilot.loop import ScriptedPolicy, run_task
from a11ypilot.report import build_html_report
from a11ypilot.tasks import TASKS, suite_tasks


def _run_task_once(t, arm, budget=BUDGET_TOKENS):
    b = FakeBrowser(BrowserState(fail_once=set(t.fail_once)))
    return run_task(b, ScriptedPolicy(list(t.plan)), t.name, budget,
                    make_arm(arm, budget)(), accept=t.accepts)


# ---- 哨兵：三方关系逐任务成立（AGENTS.md 不变量的套件级扩展）----

def test_suite_size_at_least_20():
    assert len(suite_tasks()) >= 20


def test_every_task_satisfies_three_arm_relation():
    """每任务：三臂全成功；no-compress 溢出；两压缩臂不溢出；ours 零锚点丢失。"""
    for t in suite_tasks():
        nc = _run_task_once(t, "no-compress")
        nv = _run_task_once(t, "naive-summarize")
        ou = _run_task_once(t, "a11ypilot")
        assert nc.success and nv.success and ou.success, f"{t.name} 应可解"
        assert nc.overflow, f"{t.name} 快照量不足：no-compress 未溢出（破坏套件前提）"
        assert not nv.overflow and not ou.overflow, f"{t.name} 压缩臂不应溢出"
        assert ou.anchors_lost == 0, f"{t.name} 锚点白名单失效"


def test_naive_loses_anchors_on_aggregate():
    total_lost = sum(
        _run_task_once(t, "naive-summarize").anchors_lost for t in suite_tasks()
    )
    assert total_lost > 0


# ---- SuiteReport 不变量 ----

def test_run_suite_invariants_hold():
    sr = run_suite(repeats=2, seed=DEFAULT_SEED)
    assert sr.n_tasks == len(TASKS)
    assert len(sr.records) == sr.n_tasks * len(ARMS) * 2
    by_arm = {r.arm: r for r in sr.arms}
    assert set(by_arm) == set(ARMS)
    assert by_arm["no-compress"].overflow_rate == 1.0
    assert by_arm["a11ypilot"].success_rate == 1.0
    assert by_arm["a11ypilot"].avg_anchors_lost == 0.0
    # 成本排序：naive < ours < no-compress（招牌叙事）
    assert (by_arm["naive-summarize"].avg_prompt_tokens
            < by_arm["a11ypilot"].avg_prompt_tokens
            < by_arm["no-compress"].avg_prompt_tokens)
    # CI 存在且退化（确定性策略）——诚实呈现而非隐藏
    lo, hi = by_arm["a11ypilot"].success_ci
    assert lo == hi == 1.0


def test_run_suite_is_deterministic():
    r1 = run_suite(repeats=1, seed=DEFAULT_SEED)
    r2 = run_suite(repeats=1, seed=DEFAULT_SEED)
    assert [(x.arm, x.task, x.prompt_tokens) for x in r1.records] == \
           [(x.arm, x.task, x.prompt_tokens) for x in r2.records]


def test_bootstrap_ci_extremes_and_empty():
    assert bootstrap_ci([1.0] * 10) == (1.0, 1.0)
    assert bootstrap_ci([0.0] * 10) == (0.0, 0.0)
    mixed = bootstrap_ci([1.0, 0.0] * 25, n_boot=400, seed=7)
    assert 0.3 <= mixed[0] <= mixed[1] <= 0.7
    assert bootstrap_ci([]) == (0.0, 0.0)


def test_canonical_evaluate_numbers_unchanged():
    """招牌数字契约：canonical 口径 evaluate 与 MVP 数值一致。"""
    reports = {r.arm: r for r in evaluate(repeats=1)}
    assert reports["no-compress"].overflow_rate == 1.0
    assert reports["naive-summarize"].overflow_rate == 0.0
    assert reports["a11ypilot"].overflow_rate == 0.0
    assert reports["a11ypilot"].avg_anchors_lost == 0.0
    assert reports["naive-summarize"].avg_anchors_lost > 0
    assert (reports["naive-summarize"].avg_prompt_tokens
            < reports["a11ypilot"].avg_prompt_tokens
            < reports["no-compress"].avg_prompt_tokens)


def test_suite_report_carries_avg_llm_calls():
    """A2（ROADMAP §8.3）：套件级 llm_calls 审计口径透出。

    ScriptedPolicy 不调模型 ⇒ 两列恒 0：avg_llm_calls（策略层）与
    avg_summary_llm_calls（压缩器侧摘要调用，naive-LLM 摘要版专用埋点，
    离线 stub 摘要恒 0）。两列分列计数满足对照公平性审计（AGENTS.md #1）。
    """
    sr = run_suite(repeats=1, seed=DEFAULT_SEED)
    assert all(rec.llm_calls == 0 for rec in sr.records)
    assert all(r.avg_llm_calls == 0.0 for r in sr.arms)
    assert (all(r.avg_summary_llm_calls == 0.0 for r in sr.arms))


# ---- HTML 报告 ----

def test_html_report_contains_required_sections(tmp_path):
    sr = run_suite(repeats=1, seed=DEFAULT_SEED)
    html_text = build_html_report(sr)
    out = tmp_path / "r.html"
    out.write_text(html_text, encoding="utf-8")
    text = out.read_text(encoding="utf-8")
    for token in ("主表", "分任务热力图", "失败案例附录", "口径说明",
                  "chars//4", "bootstrap"):
        assert token in text
    assert "long-checkout-15" in text          # 热力图覆盖任务
