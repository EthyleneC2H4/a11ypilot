"""Phase C 报告页：主表 + 分任务热力图 + 失败案例附录（静态 HTML，零依赖）。

诚实口径（写进报告页脚）：
- token = chars//4 代理；
- ScriptedPolicy 下每回合确定性 → bootstrap CI 退化（宽度≈0），分化结论以
  离线确定性机制演示为准，真模型数字待 LLMPolicy 实测；
- anchors_lost 与失败的相关性为观察性统计，不构成因果断言。
"""

from __future__ import annotations

import html as _html

from .harness import ARMS, SuiteReport

ARM_LABELS = {
    "no-compress": "no-compress（逐字历史）",
    "naive-summarize": "naive-summarize（阈值全量摘要）",
    "a11ypilot": "a11ypilot（锚定+去重+句柄）",
}
ARM_COLORS = {
    "no-compress": "#b91c1c",
    "naive-summarize": "#b45309",
    "a11ypilot": "#15803d",
}

_CSS = """
body{font-family:-apple-system,'PingFang SC','Segoe UI',sans-serif;margin:2rem;
     color:#111827;max-width:72rem}
h1{font-size:1.5rem} h2{font-size:1.15rem;margin-top:2rem}
table{border-collapse:collapse;width:100%;margin:0.8rem 0;font-size:0.92rem}
th,td{border:1px solid #e5e7eb;padding:0.4rem 0.6rem;text-align:left}
th{background:#f9fafb} td.num{text-align:right;font-variant-numeric:tabular-nums}
.ok{background:#dcfce7;color:#166534;text-align:center}
.bad{background:#fee2e2;color:#991b1b;text-align:center}
.note{color:#6b7280;font-size:0.85rem;line-height:1.5}
.meta{color:#374151;background:#f3f4f6;padding:0.7rem 1rem;border-radius:6px;
      font-size:0.88rem}
code{background:#f3f4f6;padding:0.05rem 0.3rem;border-radius:4px;font-size:0.85em}
"""


def _fmt_ci(ci: tuple[float, float] | None) -> str:
    if ci is None:
        return "—"
    return f"[{ci[0]:.2f}, {ci[1]:.2f}]"


def _fmt_llm_calls(v: float | None) -> str:
    return "—" if v is None else f"{v:.1f}"


def build_html_report(report: SuiteReport, title: str = "A11yPilot 三方对比报告") -> str:
    """SuiteReport → 完整 HTML 文档字符串。"""
    e = _html.escape
    by_arm = {r.arm: r for r in report.arms}

    rows = []
    for arm in ARMS:
        r = by_arm[arm]
        color = ARM_COLORS[arm]
        rows.append(
            f'<tr><td style="color:{color};font-weight:600">{e(ARM_LABELS[arm])}</td>'
            f'<td class="num">{r.success_rate:.0%}</td>'
            f'<td class="num">{_fmt_ci(r.success_ci)}</td>'
            f'<td class="num">{r.avg_steps:.1f}</td>'
            f'<td class="num">{r.avg_prompt_tokens:,}</td>'
            f'<td class="num">{r.overflow_rate:.0%}</td>'
            f'<td class="num">{_fmt_ci(r.overflow_ci)}</td>'
            f'<td class="num">{r.avg_anchors_lost:.1f}</td>'
            f'<td class="num">{_fmt_llm_calls(r.avg_llm_calls)}</td>'
            f'<td class="num">{_fmt_llm_calls(r.avg_summary_llm_calls)}</td></tr>'
        )

    # 分任务热力图：行=任务，列=臂；单元格=成功/失败 + 溢出标记
    tasks_order: list[str] = []
    cell: dict[tuple[str, str], object] = {}
    for rec in report.records:
        if rec.task not in tasks_order:
            tasks_order.append(rec.task)
        cell[(rec.task, rec.arm)] = rec
    heat_rows = []
    for t in tasks_order:
        tds = [f"<td>{e(t)}</td>"]
        for arm in ARMS:
            recs = [c for (tt, a), c in cell.items() if tt == t and a == arm]
            n_ok = sum(1 for c in recs if c.success)
            n_ovf = sum(1 for c in recs if c.overflow)
            cls = "ok" if n_ok == len(recs) else ("bad" if n_ok == 0 else "")
            mark = "✓" if n_ok == len(recs) else ("✗" if n_ok == 0 else "~")
            if n_ovf:
                mark += f"<br><small>溢出 {n_ovf}/{len(recs)}</small>"
            tds.append(f'<td class="{cls}">{mark}</td>')
        heat_rows.append("<tr>" + "".join(tds) + "</tr>")
    heat_header = "".join(
        f"<th>{e(ARM_LABELS[a].split('（')[0])}<br><small>{a}</small></th>"
        for a in ARMS
    )

    failures = report.failures()
    fail_rows = []
    for f in failures[:20]:
        fail_rows.append(
            "<tr>"
            f"<td>{e(f.task)}</td><td>{e(f.arm)}</td>"
            f'<td class="num">{f.steps}</td>'
            f'<td class="num">{f.anchors_lost}</td>'
            f"<td><code>{e(f.traces_summary)}</code></td>"
            "</tr>"
        )
    fail_body = (
        ("<table><tr><th>任务</th><th>配置臂</th><th>步数</th>"
         "<th>anchors_lost</th><th>末段轨迹</th></tr>"
         + "".join(fail_rows) + "</table>")
        if failures
        else "<p>本回合无失败案例。</p>"
    )
    fail_section = f"<h2>失败案例附录</h2>{fail_body}"

    # anchors_lost 与失败的相关性（组间均值对比，非因果）
    fail_lost = [r.anchors_lost for r in report.records if not r.success]
    ok_lost = [r.anchors_lost for r in report.records if r.success]
    corr_note = (
        f"<p class='note'>失败组平均 anchors_lost = "
        f"{sum(fail_lost) / len(fail_lost):.1f}"
        if fail_lost else ""
    )
    if ok_lost:
        corr_note += (
            f"；成功组平均 anchors_lost = {sum(ok_lost) / len(ok_lost):.1f}"
        )
    if fail_lost or ok_lost:
        corr_note += "（观察性对比，不构成因果断言）</p>"

    return f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<title>{e(title)}</title><style>{_CSS}</style></head>
<body>
<h1>{e(title)}</h1>
<div class="meta">
预算 {report.budget} tok ｜ 每臂重复 {report.repeats} × 任务 {report.n_tasks}
× 配置臂 {len(ARMS)} ｜ bootstrap 种子 {report.seed}
</div>

<h2>主表（臂级汇总）</h2>
<table>
<tr><th>配置臂</th><th>成功率</th><th>95% CI</th><th>平均步数</th>
<th>prompt tok</th><th>溢出率</th><th>95% CI</th><th>锚点丢失</th>
<th>avg LLM 调用</th><th>avg 摘要调用</th></tr>
{''.join(rows)}
</table>

<h2>分任务热力图</h2>
<table>
<tr><th>任务 / 臂</th>{heat_header}</tr>
{''.join(heat_rows)}
</table>

{fail_section}
{corr_note}

<h2>口径说明</h2>
<p class="note">
· 溢出率 = rendered_tokens &gt; 预算 或 截断标志置位的任务占比（提案 §4.4）。<br>
· 锚点丢失 = 原始历史出现过、渲染结果中消失的 URL:/CART:/FORM:/ERROR: 行数。<br>
· token 口径为 chars//4 代理，非真实 tokenizer 计数。<br>
· avg LLM 调用 = 每回合策略层模型调用次数均值：脚本/门控策略恒为 0。<br>
· avg 摘要调用 = 每回合压缩器侧模型调用次数均值——naive 臂升级真 LLM
  摘要后（experiment --live 通路）多付的摘要成本在此独立可见，与策略层
  调用分列计数以满足对照公平性埋点审计；离线 stub 摘要及其余两臂恒为 0。<br>
· prompt token 账不含重试迭代与终态步（期间不渲染）；LLM 策略的重试调用
  次数由 avg LLM 调用列单独审计（A3 口径，引用 token 数时须注明）。<br>
· 当前策略层为脚本/门控确定性策略：同配置各重复结果一致 ⇒ CI 宽度退化为 0，
  属预期现象；真模型方差数据待 LLMPolicy 接入免费端点后补充。<br>
· 真实模型调用仅走 NVIDIA 托管 Nemotron 免费端点（成本纪律见 README）。
</p>
</body></html>"""
