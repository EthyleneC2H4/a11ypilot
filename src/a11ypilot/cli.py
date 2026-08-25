"""A11yPilot CLI —— demo / task。全程离线确定性。"""

from __future__ import annotations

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

    console.rule("[bold]4. 三方对比（招牌实验骨架）：15 步 × 每臂 3 重复[/bold]")
    table = Table(show_lines=False)
    for col in ("配置臂", "成功率", "平均步数", "prompt tok", "溢出率", "锚点丢失"):
        table.add_column(col)
    for r in evaluate(repeats=3):
        table.add_row(
            r.arm, f"{r.success_rate:.0%}", f"{r.avg_steps:.1f}",
            str(r.avg_prompt_tokens), f"{r.overflow_rate:.0%}",
            f"{r.avg_anchors_lost:.1f}",
        )
    console.print(table)
    console.print("[dim]预算=450tok（刻意收紧）；token=chars//4 代理口径；"
                  "接真模型后补 bootstrap CI[/dim]")

    console.rule("[bold]5. WebJudge 裁判管线（Mock，W2 接免费节点真模型）[/bold]")
    from .webjudge import MockWebJudge, build_judge_prompt

    steps = [t.action for t in res3.traces]
    prompt = build_judge_prompt("在 ShopLocal 下单一只无线鼠标", steps,
                                b3.snapshot())
    verdict = MockWebJudge().judge(prompt)
    color = "green" if verdict.startswith("YES") else "yellow"
    console.print(f"[{color}]判定: {verdict}[/{color}]")
    console.print("\n[green]demo 完成（全程离线，EXIT 0 即通过）[/green]")


if __name__ == "__main__":
    app()
