"""评测 harness 三方对比 + WebJudge 裁判管线。"""

from __future__ import annotations

from a11ypilot.harness import ARMS, BUDGET_TOKENS, evaluate, run_episode
from a11ypilot.webjudge import MockWebJudge, build_judge_prompt


def test_evaluate_covers_all_arms():
    reports = {r.arm: r for r in evaluate(repeats=1)}
    assert set(reports) == set(ARMS)


def test_three_arm_tradeoff_story():
    """招牌叙事的机器可查版本：
    - 无压缩臂溢出、两压缩臂不溢出；
    - a11ypilot 锚点零丢失，naive 臂丢锚点（保真度差异）；
    - 成本排序：无压缩 >> a11ypilot > naive——a11ypilot 用少量 token 溢价买回关键状态。
    """
    reports = {r.arm: r for r in evaluate(repeats=2)}
    no_comp, naive, ours = (
        reports["no-compress"],
        reports["naive-summarize"],
        reports["a11ypilot"],
    )
    assert no_comp.overflow_rate == 1.0
    assert naive.overflow_rate == 0.0 and ours.overflow_rate == 0.0
    assert all(r.success_rate == 1.0 for r in (no_comp, naive, ours))  # 确定性策略全成功
    assert ours.avg_anchors_lost == 0
    assert naive.avg_anchors_lost > 0
    assert ours.avg_prompt_tokens < no_comp.avg_prompt_tokens
    assert ours.avg_prompt_tokens > naive.avg_prompt_tokens


def test_run_episode_is_deterministic():
    r1 = run_episode("a11ypilot", ["goto:search", "done"])
    r2 = run_episode("a11ypilot", ["goto:search", "done"])
    assert r1.prompt_tokens == r2.prompt_tokens
    assert r1.final_context == r2.final_context


def test_unknown_arm_rejected():
    import pytest

    from a11ypilot.harness import make_arm

    with pytest.raises(ValueError, match="配置臂"):
        make_arm("quantum", BUDGET_TOKENS)


# ---- WebJudge ----


def _prompt_with(order_placed: bool) -> str:
    steps = [
        "click:Add to cart",
        "click:Place order" if order_placed else "click:View cart",
        "done",
    ]
    final = "URL: https://shop.local/confirm\n- order id: ORD-1234\n"
    if not order_placed:
        final = "URL: https://shop.local/cart\nCART: 1 items [Wireless Mouse M100]"
    return build_judge_prompt("下单无线鼠标", steps, final)


def test_mock_judge_yes_on_completed_flow():
    verdict = MockWebJudge().judge(_prompt_with(order_placed=True))
    assert verdict.startswith("YES")


def test_mock_judge_no_when_marker_missing():
    verdict = MockWebJudge().judge(_prompt_with(order_placed=False))
    assert verdict.startswith("NO")


def test_judge_prompt_contains_required_sections():
    p = build_judge_prompt("g", ["s1"], "final page")
    for token in ("任务目标", "操作步骤", "最终页面", "判定"):
        assert token in p
