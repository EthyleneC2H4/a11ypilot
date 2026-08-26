"""Phase B：Policy 协议统一 / LLMPolicy 管线 / 分化实验 / RealWebJudge。

分化实验校准依据（DIVERGENCE_BUDGET=400 的两端约束）：
- gate 决策时 naive raw≈329t > 0.8*400=320 ⇒ 必然触发摘要，"CART: 1" 被推出
  keep_last=2 尾部窗口 ⇒ gate 失败；
- ours 全程 rendered 峰值≈328t ≤ 400 ⇒ 不溢出（锚点区随状态增长是已知租金）；
- no-compress 全程逐字 ⇒ gate 通过但溢出。
任何一侧改动站点图/计划/预算都可能破坏窗口——先跑本文件。
"""

from __future__ import annotations

import pytest

from a11ypilot.compressor import HistoryCompressor, NaiveLLMSummarizer
from a11ypilot.fake_browser import BrowserState, FakeBrowser
from a11ypilot.harness import (
    ARMS,
    DIVERGENCE_BUDGET,
    evaluate_divergence,
    evaluate_llm,
    make_naive_llm_arm,
    run_divergence_episode,
)
from a11ypilot.loop import ScriptedPolicy, run_task
from a11ypilot.policy import LLMPolicy
from a11ypilot.provider import (
    FakeProvider,
    OpenAICompatProvider,
    ProviderError,
    provider_from_env,
)
from a11ypilot.webjudge import RealWebJudge


def _run(policy, plan, budget=450, compressor=None):
    return run_task(
        FakeBrowser(BrowserState()), policy, "phase-b", budget,
        compressor if compressor is not None else HistoryCompressor(budget),
        goal="下单无线鼠标",
    )


# ---- Policy 协议与 LLMPolicy ----

def test_llm_policy_drives_task_via_fake_provider():
    """FakeProvider 回放五原语 JSON → LLMPolicy 完整驱动任务（离线管线证明）。"""
    replies = [
        '{"action": "goto", "arg": "search"}',
        '{"action": "click", "arg": "Wireless Mouse M100"}',
        '{"action": "click", "arg": "Add to cart"}',
        '{"action": "click", "arg": "View cart"}',
        '{"action": "click", "arg": "Checkout"}',
        '{"action": "type", "arg": "email", "text": "buyer@example.com"}',
        '{"action": "click", "arg": "Place order"}',
        '{"action": "done"}',
    ]
    policy = LLMPolicy(FakeProvider(replies=replies))
    res = _run(policy, None)
    assert res.success is True
    assert res.llm_calls == len(replies)
    assert policy.exhausted


def test_llm_policy_unparsable_output_recovers_via_state_machine():
    """第一次输出垃圾 → unparsable error → 重试状态机 → 第二次给出合法动作。"""
    provider = FakeProvider(replies=[
        "我觉得应该先看看页面……(非 JSON)",
        '{"action": "goto", "arg": "search"}',
        '{"action": "done"}',
    ])
    res = _run(LLMPolicy(provider), None)
    assert any(t.obs_kind == "error" for t in res.traces)
    assert "unparsable" in res.raw_history               # 报错观察进入历史
    assert any(t.obs_kind == "snapshot" for t in res.traces)   # 恢复动作成功执行
    assert len(provider.seen) == 3                       # 报错反馈后重新询问


def test_llm_policy_parse_all_verbs():
    parse = LLMPolicy._parse
    assert parse('{"action":"goto","arg":"home"}') == "goto:home"
    assert parse('{"action":"click","arg":"Go"}') == "click:Go"
    assert parse('{"action":"type","arg":"email","text":"a@b.c"}') == "type:email|a@b.c"
    assert parse('{"action":"extract","arg":"order id"}') == "extract:order id"
    assert parse('{"action":"done"}') == "done"
    assert parse('{"action":"fail"}') == "fail"
    assert parse('{"action":"teleport","arg":"moon"}') == "teleport:moon"


def test_llm_policy_provider_failure_degrades_to_fail_primitive():
    class BoomProvider:
        def complete(self, *a, **k):
            raise RuntimeError("endpoint down")

    res = _run(LLMPolicy(BoomProvider()), None)
    assert res.success is False
    assert res.traces[-1].obs_kind == "terminal"         # fail 原语诚实终止


# ---- 分化实验（Phase B 离线核心证据）----

def test_divergence_three_arm_success_split():
    """同一上下文读取策略下：压缩质量决定成功率（离线确定性）。"""
    reports = {r.arm: r for r in evaluate_divergence(repeats=2)}
    naive, ours = reports["naive-summarize"], reports["a11ypilot"]
    no_comp = reports["no-compress"]
    assert naive.success_rate == 0.0            # CART 锚点被摘要蒸发 → gate 失败
    assert ours.success_rate == 1.0             # 锚点白名单保住关键状态
    assert no_comp.success_rate == 1.0          # 逐字历史不丢信息（但溢出）
    assert ours.avg_anchors_lost == 0 and naive.avg_anchors_lost > 0
    assert no_comp.overflow_rate == 1.0
    assert ours.overflow_rate == 0.0 and naive.overflow_rate == 0.0
    assert set(reports) == set(ARMS)


def test_divergence_is_deterministic():
    r1 = run_divergence_episode("naive-summarize")
    r2 = run_divergence_episode("naive-summarize")
    assert r1.success == r2.success and r1.steps == r2.steps
    assert r1.final_context == r2.final_context


def test_divergence_budget_calibration_window():
    """预算窗口哨兵：ours 渲染峰值必须留有余量，破坏校准的改动在此显式失败。"""
    res = run_divergence_episode("a11ypilot")
    assert res.overflow is False
    assert DIVERGENCE_BUDGET >= 360             # 当前峰值 ~328t；窗口见模块 docstring


# ---- NaiveLLMSummarizer / RealWebJudge / provider ----

def test_naive_llm_summarizer_calls_fn_and_falls_back():
    calls = []

    def fn(raw):
        calls.append(raw)
        return "用户搜索了鼠标并加入购物车"

    n = NaiveLLMSummarizer(budget_tokens=60, keep_last=1, summarize_fn=fn)
    for i in range(4):
        n.ingest(i + 1, "snapshot", f"URL: https://shop.local/p{i}\nCART: {i} item(s)")
    out = n.render()
    assert calls and n.llm_calls == 1
    assert "用户搜索了鼠标" in out

    def boom(_raw):
        raise RuntimeError("endpoint down")

    n2 = NaiveLLMSummarizer(budget_tokens=60, keep_last=1, summarize_fn=boom)
    for i in range(4):
        n2.ingest(i + 1, "snapshot", f"URL: https://shop.local/p{i}\nCART: {i} item(s)")
    out2 = n2.render()
    assert n2.llm_calls == 0 and "[summary]" in out2     # 降级 stub 路径


def test_make_naive_llm_arm_wires_provider_summarizer():
    """A2 闭环：make_naive_llm_arm 真实存在（此前仅在 evaluate_llm docstring
    中被引用而无定义），工厂产物为接好 provider 的 NaiveLLMSummarizer，
    摘要调用独立埋点、摘要前缀标注来源模型。"""
    provider = FakeProvider(rule=lambda s, u: "要点摘要")
    comp = make_naive_llm_arm(provider, budget=60)()
    assert isinstance(comp, NaiveLLMSummarizer) and comp.summarize_fn is not None

    for i in range(4):
        comp.ingest(i + 1, "snapshot",
                    f"URL: https://shop.local/p{i}\nCART: {i} item(s)")
    out = comp.render()
    assert comp.llm_calls == 1
    assert "[summary by llm]" in out                     # FakeProvider 无 .model → 'llm'
    assert provider.seen                                 # 摘要请求确实经 provider 发出


def test_summary_llm_calls_surface_in_episode_result():
    """A2 闭环：压缩器侧摘要调用经 run_task 透出 EpisodeResult.summary_llm_calls
    ——「naive 多付的摘要成本」有了完整数据通路（compressor → result → 报告）。"""
    def fn(_raw):
        return "压缩后的语义摘要"

    comp = NaiveLLMSummarizer(budget_tokens=60, keep_last=1, summarize_fn=fn)
    res = _run(ScriptedPolicy(["goto:home", "click:Search products",
                               "type:query|wireless mouse", "click:Go", "done"]),
               None, budget=60, compressor=comp)
    assert comp.llm_calls >= 1
    assert res.summary_llm_calls == comp.llm_calls

    null_res = _run(ScriptedPolicy(["goto:home", "done"]), None)   # 默认 HistoryCompressor
    assert null_res.summary_llm_calls == 0


def test_real_webjudge_parses_verdicts():
    judge = RealWebJudge(FakeProvider())
    assert judge.parse_verdict("YES — 页面有订单号").startswith("YES")
    assert judge.parse_verdict("NO — 未达成").startswith("NO")
    assert judge.parse_verdict("UNCLEAR — 证据不足").startswith("UNCLEAR")
    assert judge.parse_verdict("我觉得吧……").startswith("UNCLEAR")   # 不猜测


def test_real_webjudge_endpoint_error_is_unclear_not_crash():
    class BoomProvider:
        def complete(self, *a, **k):
            raise RuntimeError("503")

    verdict = RealWebJudge(BoomProvider()).judge("prompt")
    assert verdict.startswith("UNCLEAR")


def test_provider_cache_key_deterministic():
    p1 = OpenAICompatProvider(api_key="k")
    p2 = OpenAICompatProvider(api_key="k")
    assert p1._cache_key("s", "u", 0.0, 128) == p2._cache_key("s", "u", 0.0, 128)


def test_provider_from_env_requires_key(monkeypatch):
    monkeypatch.setenv("A11YPILOT_API_KEY", "")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    from a11ypilot.provider import provider_from_env

    with pytest.raises(ProviderError):
        provider_from_env()


def test_provider_from_env_wires_disk_cache(monkeypatch, tmp_path):
    """ROADMAP §8.2「响应磁盘缓存已内建」承诺落地：默认接盘，路径可覆盖。

    免费额度纪律：同 prompt 重跑命中缓存不重复消耗额度；缓存键含模型名，
    换模型互不污染（_cache_key 哈希口径见 test_provider_cache_key_deterministic）。
    """
    monkeypatch.setenv("A11YPILOT_API_KEY", "k")
    monkeypatch.setenv("A11YPILOT_CACHE_PATH", str(tmp_path / "cache.json"))
    p = provider_from_env()
    assert p.cache_path == tmp_path / "cache.json"

    monkeypatch.delenv("A11YPILOT_CACHE_PATH")
    default_p = provider_from_env()
    assert default_p.cache_path is not None and "a11ypilot" in str(default_p.cache_path)


def test_evaluate_llm_plumbing_with_fake_provider():
    """三臂共享同一 provider 的 LLM 评测管线（真模型前先验证管道对称）。"""
    provider = FakeProvider(rule=lambda s, u: '{"action": "fail"}')
    reports = evaluate_llm(provider, repeats=1)
    assert {r.arm for r in reports} == set(ARMS)
    assert all(r.success_rate == 0.0 for r in reports)   # fail 原语诚实终止
    # A2：LLM 策略的调用次数透出到臂级（每回合至少一次询问 ⇒ >0）
    assert all(r.avg_llm_calls is not None and r.avg_llm_calls > 0
               for r in reports)
    # A2 闭环：摘要调用列同表透出；fail 原语首步即终止 ⇒ 摘要未触发恒 0（诚实呈现）
    assert all(r.avg_summary_llm_calls is not None
               and r.avg_summary_llm_calls == 0.0 for r in reports)


# ---- 套件级 LLMPolicy 评测（v1.0-② 扩样本量通路）----

def test_evaluate_llm_suite_structure_and_counters():
    """套件级评测管线：记录数 = 任务×臂×重复；llm_calls 分列透出；accept 生效。

    stub 恒答 done JSON ⇒ 每回合恰 1 次策略调用即终局；成败由任务 accept
    断言决定（一真一假两条路径都覆盖）。与 run_suite 共用 SuiteReport 聚合，
    report.py 可直接渲染。
    """
    from a11ypilot.harness import evaluate_llm_suite
    from a11ypilot.tasks import Task

    ok = Task("t-ok", "purchase", "目标A", ["done"], lambda st: True)
    bad = Task("t-bad", "filter", "目标B", ["done"], lambda st: False)
    sr = evaluate_llm_suite(
        FakeProvider(rule=lambda s, u: '{"action": "done"}'),
        tasks=[ok, bad], budget=450, repeats=2,
    )
    assert sr.n_tasks == 2
    assert len(sr.records) == 2 * 3 * 2
    for rep in sr.arms:
        assert rep.avg_llm_calls == 1.0           # 每回合一次策略调用
        assert rep.avg_summary_llm_calls == 0.0   # 首步终局 ⇒ 摘要未触发
        assert rep.success_ci is not None         # bootstrap CI 管线接通
    succ = {(r.arm, r.task): r.success for r in sr.records}
    assert all(v for (_, t), v in succ.items() if t == "t-ok")
    assert not any(v for (_, t), v in succ.items() if t == "t-bad")


def test_evaluate_llm_suite_naive_arm_triggers_real_summarizer():
    """小预算下 naive 臂摘要真实触发：summary_llm_calls > 0 且仅 naive 臂非零。

    stub 规则：摘要系统提示（含「压缩」）回固定要点文本，其余回 goto:search
    ——主环 60 步上限内持续产生观察，迫使 NaiveLLMSummarizer 越过阈值触发
    summarize_fn（此前该通路只在单任务 evaluate_llm 有管道测试、无触发证明）。
    """
    from a11ypilot.harness import evaluate_llm_suite
    from a11ypilot.tasks import Task

    def rule(system, user):
        return ("要点摘要" if "压缩" in system
                else '{"action": "goto", "arg": "search"}')

    t = Task("t-long", "purchase", "持续导航直到上限", ["goto:search"])
    sr = evaluate_llm_suite(FakeProvider(rule=rule), tasks=[t], budget=50)
    by_arm = {r.arm: r.avg_summary_llm_calls for r in sr.arms}
    assert by_arm["naive-summarize"] > 0
    assert by_arm["a11ypilot"] == 0.0             # 锚定+去重零模型调用
    assert by_arm["no-compress"] == 0.0
    # 小预算下逐字臂必然溢出——溢出口径在套件路径同样成立
    ovf = {r.arm: r.overflow_rate for r in sr.arms}
    assert ovf["no-compress"] == 1.0


def test_live_suite_tasks_covers_all_categories():
    """live 子集覆盖任务集全部七个类别（代表性子集的底线契约）。"""
    from a11ypilot.harness import live_suite_tasks

    subset = live_suite_tasks()
    assert len(subset) == 8
    cats = {t.category for t in subset}
    assert cats == {"purchase", "navigation", "filter", "form",
                    "wishlist", "error-recovery", "post-purchase"}


# ---- 套件级端点故障护栏（2026-08-26 429 配额事故的固化）----

def test_evaluate_llm_suite_aborts_on_consecutive_provider_errors():
    """连续 3 回合 provider_error ⇒ EndpointUnavailable 立即中止。

    2026-08-26 全量首跑实测：429 配额打满后 52/75 回合成废数据还烧了半小时
    额度——护栏语义：streak 达限即抛，已完成记录不返回（结果无效勿引用）。
    """
    import pytest as _pytest

    from a11ypilot.harness import EndpointUnavailable, evaluate_llm_suite
    from a11ypilot.provider import ProviderError
    from a11ypilot.tasks import Task

    class DeadProvider(FakeProvider):
        def complete(self, system, user, temperature=0.0, max_tokens=512):
            raise ProviderError("HTTPError 429: Too Many Requests")

    tasks = [Task(f"t{i}", "purchase", f"目标{i}", ["done"]) for i in range(3)]
    with _pytest.raises(EndpointUnavailable, match="provider_error"):
        evaluate_llm_suite(DeadProvider(), tasks=tasks, budget=450)


def test_evaluate_llm_suite_isolated_provider_error_does_not_abort():
    """孤立的单回合 provider_error 不触发中止，照旧诚实计入失败。

    注：streak 按记录序列计、跨任务边界——单任务三臂齐挂（记录连续）就该
    中止，因为 provider_error 只能来自端点层异常（每回合背后是 5 次 HTTP
    重试全灭），与任务难度无关。
    """
    from a11ypilot.harness import evaluate_llm_suite
    from a11ypilot.provider import FakeProvider, ProviderError
    from a11ypilot.tasks import Task

    class FlakyProvider(FakeProvider):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def complete(self, system, user, temperature=0.0, max_tokens=512):
            self.calls += 1
            if self.calls == 2:             # 仅第 2 个回合的调用故障
                raise ProviderError("HTTPError 500")
            return '{"action": "done"}'

    a = Task("t-a", "purchase", "目标A", ["done"], lambda st: True)
    b = Task("t-b", "filter", "目标B", ["done"], lambda st: True)
    sr = evaluate_llm_suite(FlakyProvider(), tasks=[a, b], budget=450)
    assert sr.n_tasks == 2                  # 跑完全程未中止
    bad = [r for r in sr.records if "provider_error" in r.traces_summary]
    assert len(bad) == 1 and not bad[0].success
