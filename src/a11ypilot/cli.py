"""A11yPilot CLI —— demo / task / report / experiment。全程离线确定性。"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .compressor import HistoryCompressor
from .fake_browser import BrowserState, FakeBrowser
from .harness import ARMS, BUDGET_TOKENS, evaluate
from .loop import ScriptedPolicy, run_task
from .obs import find_ref, parse_snapshot

app = typer.Typer(help="A11yPilot：带观察历史压缩器的浏览器 Agent（MVP）")
console = Console()


@app.callback()
def _root() -> None:
    """A11yPilot 命令组。"""


@app.command()
def task(
    arm: str = typer.Option("a11ypilot", help=f"配置臂：{'/'.join(ARMS)}"),
    budget: int = typer.Option(BUDGET_TOKENS, help="上下文预算（token 代理）"),
) -> None:
    """跑一次 15 步下单任务并打印执行轨迹与压缩统计。"""
    from .harness import LONG_TASK_PLAN, run_episode

    result = run_episode(arm, LONG_TASK_PLAN, budget)
    for t in result.traces:
        console.print(f"S{t.step:02d} [{t.obs_kind:8s}] {t.action}")
    console.print(f"success={result.success} steps={result.steps} "
                  f"prompt_tokens={result.prompt_tokens} overflow={result.overflow} "
                  f"anchors_lost={result.anchors_lost}")


@app.command()
def demo() -> None:
    """五幕演示：感知 → 失败恢复 → 压缩器 → 三方对比 → WebJudge。"""
    console.rule("[bold]1. 感知层：aria snapshot 为唯一页面表征[/bold]")
    browser = FakeBrowser(BrowserState())
    snap = parse_snapshot(browser.snapshot())
    console.print(f"URL: {snap.url}")
    for el in list(snap.elements.values())[:4]:
        console.print(f'  <{el.ref}> {el.role} "{el.name}"', markup=False)
    ref = find_ref(snap.text, "Search products")
    console.print(f"grounding 'Search products' → ref={ref}")

    console.rule("[bold]2. 失败恢复状态机：报错 → diff → 重 grounding → 重试[/bold]")
    state = BrowserState(fail_once={"Add to cart"})
    b2 = FakeBrowser(state)
    plan = [
        "goto:search",
        "click:Wireless Mouse M100",
        "click:Add to cart",           # 首次必失败 → 状态机介入
        "click:View cart",
        "click:Checkout",
        "type:email|buyer@example.com",
        "click:Place order",
        "done",
    ]
    res2 = run_task(b2, ScriptedPolicy(plan), "retry-demo",
                    budget_tokens=BUDGET_TOKENS,
                    compressor=HistoryCompressor(BUDGET_TOKENS))
    for t in res2.traces:
        mark = "[red]✗[/red]" if t.obs_kind == "error" else "[green]✓[/green]"
        console.print(f"{mark} S{t.step:02d} {t.action}")
    console.print(f"故障注入下仍完成任务（下单成功）: {bool(b2.state.order_id)}")

    console.rule("[bold]3. ★ 观察历史压缩器：锚点 / 去重 / 句柄[/bold]")
    from .harness import LONG_TASK_PLAN

    comp = HistoryCompressor(BUDGET_TOKENS, keep_last=2)
    b3 = FakeBrowser(BrowserState(fail_once={"Add to cart"}))
    res3 = run_task(b3, ScriptedPolicy(LONG_TASK_PLAN), "compress-demo",
                    budget_tokens=BUDGET_TOKENS, compressor=comp)
    ctx = comp.render()
    head = "\n".join(ctx.splitlines()[:14])
    console.print(head, markup=False)
    handle = next((ln.split("[")[-1].rstrip("]") for ln in ctx.splitlines()
                   if "[" in ln and ln.strip().startswith("- S")), None)
    if handle:
        original = comp.retrieve(handle)
        preview = (original or "")[:60].replace("\n", " ⏎ ")
        console.print(f"retrieve('{handle}') → {preview}…")
    st = res3.stats
    console.print(
        f"压缩统计: raw≈{st.raw_tokens}tok → rendered≈{st.rendered_tokens}tok "
        f"(−{100 - st.rendered_tokens * 100 // max(1, st.raw_tokens)}%), "
        f"去重折叠={st.dups_collapsed}, 归档句柄={st.archived}"
    )

    console.rule("[bold]4. 三方对比（招牌实验骨架）：15 步任务 × 每臂 3 重复[/bold]")
    table = Table(show_lines=False)
    for col in ("配置臂", "成功率", "平均步数", "prompt tok", "溢出率", "锚点丢失"):
        table.add_column(col)
    for r in evaluate(repeats=3):          # canonical 单任务口径（招牌数字契约）
        table.add_row(
            r.arm, f"{r.success_rate:.0%}", f"{r.avg_steps:.1f}",
            str(r.avg_prompt_tokens), f"{r.overflow_rate:.0%}",
            f"{r.avg_anchors_lost:.1f}",
        )
    console.print(table)
    console.print("[dim]预算=450tok（刻意收紧）；token=chars//4 代理口径；"
                  "25 任务套件评测见 a11ypilot report[/dim]")

    console.rule("[bold]5. WebJudge 裁判管线（Mock，W2 接免费节点真模型）[/bold]")
    from .webjudge import MockWebJudge, build_judge_prompt

    steps = [t.action for t in res3.traces]
    prompt = build_judge_prompt("在 ShopLocal 下单一只无线鼠标", steps,
                                b3.snapshot())
    verdict = MockWebJudge().judge(prompt)
    color = "green" if verdict.startswith("YES") else "yellow"
    console.print(f"[{color}]判定: {verdict}[/{color}]")

    console.rule("[bold]6. ★ 失败经验库：自动归档 + BM25/embedding 双检索[/bold]")
    from .failure_kb import EVAL_SET, FailureKB, FailureRecord

    kb = FailureKB()
    for rec in (
        FailureRecord("history", "ERROR: element detached while clicking 'Add to cart'",
                      "等待页面水合后重新 grounding 同一元素"),
        FailureRecord("history", "ERROR: form invalid: email required",
                      "回填表单必填字段再提交"),
        FailureRecord("history", "ERROR: timeout waiting for selector",
                      "改用 a11y 树 ref 而非 CSS 选择器"),
        FailureRecord("history", "ERROR: unknown page", "核对站点图核对页面名"),
    ):
        kb.record(rec)
    run_task(FakeBrowser(BrowserState(fail_once={"Add to cart"})),
             ScriptedPolicy(["goto:search", "click:Wireless Mouse M100",
                             "click:Add to cart", "click:View cart",
                             "done"]),
             "kb-demo", BUDGET_TOKENS,
             HistoryCompressor(BUDGET_TOKENS),
             kb=kb)
    hits = kb.search("element detached clicking")
    top_fix = hits[0].fix_text if hits else "(无命中)"
    console.print(f"库内经验 {len(kb._rows())} 条（含本次重试成功自动归档）；"
                  f"相似失败检索 top-1 fix: [italic]{top_fix}[/italic]")
    cmp_table = Table(show_lines=False)
    for col in ("检索通路", f"hit@3（{len(EVAL_SET)} 查询）"):
        cmp_table.add_column(col)
    for name, metrics in kb.compare_methods(EVAL_SET).items():
        cmp_table.add_row(name, f"{metrics['hit@k']:.0%}")
    console.print(cmp_table)

    console.print("\n[green]demo 完成（全程离线，EXIT 0 即通过）[/green]")


@app.command()
def report(
    out: str = typer.Option("report.html", help="输出 HTML 路径"),
    repeats: int = typer.Option(5, help="每臂每任务重复次数"),
    budget: int = typer.Option(BUDGET_TOKENS, help="上下文预算（token 代理）"),
) -> None:
    """25 任务套件三方对比 + bootstrap CI → 静态 HTML 报告页（离线）。"""
    from .harness import DEFAULT_SEED, run_suite
    from .report import build_html_report

    console.print(f"运行套件评测：25 任务 × 3 臂 × {repeats} 重复 …")
    sr = run_suite(repeats=repeats, budget=budget, seed=DEFAULT_SEED)
    table = Table(show_lines=False)
    for col in ("配置臂", "成功率", "95% CI", "prompt tok", "溢出率", "锚点丢失",
                "LLM调用"):
        table.add_column(col)
    for r in sr.arms:
        ci = (f"[{r.success_ci[0]:.2f}, {r.success_ci[1]:.2f}]"
              if r.success_ci else "—")
        llm_col = "—" if r.avg_llm_calls is None else f"{r.avg_llm_calls:.1f}"
        table.add_row(
            r.arm, f"{r.success_rate:.0%}", ci, f"{r.avg_prompt_tokens:,}",
            f"{r.overflow_rate:.0%}", f"{r.avg_anchors_lost:.1f}", llm_col,
        )
    console.print(table)
    html_text = build_html_report(sr)
    Path(out).write_text(html_text, encoding="utf-8")
    fails = len(sr.failures())
    console.print(
        f"报告已写入 [bold]{out}[/bold] "
        f"（{sr.n_tasks} 任务 × {repeats} 重复，失败案例 {fails} 个）"
    )


@app.command()
def experiment(
    live: bool = typer.Option(False, help="调用真实免费端点（需 A11YPILOT_API_KEY）"),
    repeats: int = typer.Option(3, help="每臂重复次数"),
) -> None:
    """三方分化实验：离线确定性版（默认）或免费端点真模型版（--live）。"""
    from .harness import evaluate_divergence

    if not live:
        console.rule("[bold]分化实验（AnchorGatePolicy 离线确定性版）[/bold]")
        table = Table(show_lines=False)
        for col in ("配置臂", "成功率", "平均步数", "溢出率", "锚点丢失"):
            table.add_column(col)
        for r in evaluate_divergence(repeats=repeats):
            table.add_row(
                r.arm, f"{r.success_rate:.0%}", f"{r.avg_steps:.1f}",
                f"{r.overflow_rate:.0%}", f"{r.avg_anchors_lost:.1f}",
            )
        console.print(table)
        console.print(
            "[dim]同一上下文读取型策略：naive 臂在 gate 检查点已把 CART 锚点"
            "摘要蒸发 → 诚实放弃；a11ypilot 锚点白名单保住关键状态。"
            "真模型版加 --live。[/dim]"
        )
        return

    from .harness import evaluate_llm
    from .provider import provider_from_env

    try:
        provider = provider_from_env()
    except Exception as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2)
    console.rule(f"[bold]LLMPolicy 三方对比（{provider.model} @ 免费端点）[/bold]")
    table = Table(show_lines=False)
    for col in ("配置臂", "成功率", "平均步数", "溢出率", "锚点丢失"):
        table.add_column(col)
    for r in evaluate_llm(provider, repeats=repeats):
        table.add_row(
            r.arm, f"{r.success_rate:.0%}", f"{r.avg_steps:.1f}",
            f"{r.overflow_rate:.0%}", f"{r.avg_anchors_lost:.1f}",
        )
    console.print(table)
    console.print(f"[dim]LLM 调用 {provider.stats.calls} 次，"
                  f"缓存命中 {provider.stats.cache_hits} 次[/dim]")


if __name__ == "__main__":
    app()
