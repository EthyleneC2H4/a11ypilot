<div align="center">

# A11yPilot

### 对浏览器 Agent 而言，上下文不是越全越好——而是越「可检索」越好。

**无障碍树（accessibility tree）浏览器 Agent 的观察历史压缩器，以三方对照实验量化其贡献。**

[English](README.md) · 简体中文

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![uv](https://img.shields.io/badge/uv-managed-DE5FE9)
![Tests](https://img.shields.io/badge/tests-offline%20deterministic%20%C2%B7%20green-16a34a)
![Playwright](https://img.shields.io/badge/browser-dual--track%20(Fake%20%7C%20Playwright)-ca8a04)
![Cost](https://img.shields.io/badge/LLM-free--tier%20only-f97316)
![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)

</div>

---

LLM 浏览器 Agent 把每一步观察都堆进不断增长的上下文。长程任务上，这个上下文要么
**撑爆窗口**，要么用陈旧快照**淹没模型注意力**。标准解法——周期性通用摘要——省了
token，却会悄悄蒸发掉 Agent 稍后最需要的状态：购物车里有什么、表单已填了什么、
哪个 URL 失败过、上一条报错是什么。

A11yPilot 把「历史压缩」当作一等研究对象：不靠嘴上说"我们的压缩器更好"，而是把
主张钉在**三方对照实验**上——机器可查的指标、固化臂间关系的哨兵测试、以及禁止
过度声称的诚实纪律。

## 三方配置臂

| 配置臂 | 压缩器 | 预期特征 |
|---|---|---|
| `no-compress` | `NullCompressor` 逐字历史 | 长程必溢出 |
| `naive-summarize` | `NaiveSummarizer` 阈值触发全量摘要 | 最省 token，锚点丢失 >0 |
| `a11ypilot` | `HistoryCompressor` 锚点白名单 + 哈希去重 + 检索句柄 | 溢出 0、锚点丢失 0、少量 token 溢价 |

表中每一条关系都由哨兵测试固化（`test_three_arm_tradeoff_story`、
`test_canonical_evaluate_numbers_unchanged`）。改动把哨兵搞红，说明你动的是
测量口径本身——靠弱化断言变绿是不被允许的。

## 实验结果

### ① 离线招牌实验——确定性、可复现

canonical 15 步下单任务 × 每臂 3 重复，刻意收紧的 450 token 预算（`chars//4`
代理口径）：

| 配置臂 | 溢出率 | 锚点丢失 | Prompt tokens |
|---|---|---|---|
| no-compress | **100%** | 0 | 3,602 |
| naive-summarize | 0 | **19.0** | 1,931 |
| a11ypilot | 0 | **0** | 2,675 |

一句话：*用少量 token 溢价，买回全部锚点与回放句柄。*

### ② 策略层分化——压缩质量第一次直接决定成功率

`ScriptedPolicy`（不读上下文）下三臂打平。换成 `AnchorGatePolicy`——一个在
检查点**读取渲染上下文**的确定性策略——压缩质量就直接决定成败：

| 配置臂 | 成功率 | 溢出率 | 机制 |
|---|---|---|---|
| no-compress | 100% | **100%** | 锚点完好但窗口爆掉 |
| naive-summarize | **0%** | 0 | `CART:` 锚点被摘要蒸发 → 策略诚实放弃 |
| a11ypilot | 100% | 0 | 锚点白名单保住关键状态 |

复现：`uv run a11ypilot experiment`

### ③ 真模型套件——首批实测数字（n=8）

`LLMPolicy`（固定原语集上的 JSON 结构化动作，temperature=0）驱动三臂跑
`nemotron-3-ultra-free`（免费 OpenAI-compatible 端点），覆盖七类任务的
8 任务代表性子集：

| 配置臂 | 成功率 | 平均步数 | 溢出率 | 锚点丢失 | 摘要调用 |
|---|---|---|---|---|---|
| no-compress | 25% (2/8) | 9.4 | **25%** | 0 | 0 |
| naive-summarize | 25% (2/8) | 9.5 | 0 | **6.4** | 0.4 |
| a11ypilot | **38%** (3/8) | 10.1 | 0 | 0 | 0 |

这一轮首次拿到了两条成本机制的**真模型活体证据**：逐字历史撞上预算上限
（溢出 25%）；naive 摘要在触发的回合一举蒸发 13–22 条锚点。

> **引用这些数字前先读这段。** n=8、差 1 个任务，构不成因果结论。残余失败以
> 模型能力为主（多约束验收三臂齐挂）；1 个端点错误回合计入失败而非剔除；
> 数字与 prompt 版本 v2 绑定。当前诚实的说法是「方向一致 + 机制证据」，
> 仅此而已。

复现：`A11YPILOT_API_KEY=… uv run a11ypilot experiment --live --tasks 8`
（仅免费档；响应磁盘缓存让重跑近乎零成本）

## 工作原理

```mermaid
flowchart TD
    tasks["tasks.py — goal / gold 计划 / fail_once 注入 / accept 断言"] --> harness
    harness["harness.py — 臂 → 压缩器工厂（同协议同预算）"] --> loop

    subgraph loop ["loop.run_task — planner/executor 主环"]
        policy["policy.next_action(context)<br/>压缩质量由此进入决策"] --> ground["resolve_and_execute()<br/>可访问名 → [ref=eN] grounding"]
        ground --> browser["Browser 双轨：<br/>FakeBrowser ⇄ PlaywrightBrowser"]
        browser --> obs["观察<br/>(snapshot / ERROR: …)"]
        obs --> ingest["mem.ingest(step, kind, text)"]
        ingest -- "报错" --> retry["重试状态机<br/>dom_diff → 重 grounding → 同一意图 ≤2 次"]
        ingest -- "成功" --> render["mem.render() = 下一步上下文<br/>+ prompt token 记账"]
    end

    render --> policy
    retry --> policy
    render --> gate{"rendered > 预算<br/>或截断？"}
    gate -- "是" --> ovf["overflow 标志（回合级）"]
```

### 压缩器的三条机制（对比通用 compaction）

1. **锚点白名单** —— `URL:`、`CART:`、`FORM:`、`ERROR:` 前缀行永不压缩。
   任务关键状态在任何摘要压力下存活。
2. **两级哈希内容寻址去重** —— 相同快照折叠为 `[dup×N obs-xxxx]`。通用
   compaction 对每次绕路和刷新照付全价；这里重复只花一行。
3. **检索句柄** —— 被压缩原文保留为 `obs-<sha8>` 句柄，可显式 `retrieve`。
   压缩从不等于不可逆丢失。

外加结构化**失败经验库**（`failure_kb.py`）：FTS5/BM25 与纯 stdlib 哈希嵌入
双检索通路索引 `(任务, 报错原文, 解法)` 三元组；主环在重试成功与放弃时自动归档。
demo 评测集上两路均为 12/12 @hit-3。

### 双轨执行

`FakeBrowser`（确定性站点图回放，默认测试路径）与 `PlaywrightBrowser`（真
Chromium 跑 `examples/shop/` 本地 `file://` 店面）实现同一冻结的 `Browser`
协议——换真浏览器只动 executor 层，loop、harness、指标零改动。

## 快速开始

```bash
git clone https://github.com/EthyleneC2H4/a11ypilot.git
cd a11ypilot
uv sync                    # Python ≥ 3.11，src 布局，uv.lock 入库

uv run pytest -q           # 离线确定性测试（真浏览器标记测试默认排除）
uv run a11ypilot demo      # 六幕演示——EXIT 0 即通过
```

六幕：aria 快照感知 → 失败恢复状态机 → 压缩器渲染与 retrieve 句柄 →
★ 三方对比表 → WebJudge 裁判管线 → ★ 经验库检索对比。

## CLI

| 命令 | 作用 |
|---|---|
| `uv run a11ypilot demo` | 六幕离线演示，EXIT 0 = 通过 |
| `uv run a11ypilot task --arm a11ypilot` | 单任务轨迹 + 压缩统计 |
| `uv run a11ypilot report` | 25 任务套件 × bootstrap CI → `report.html` |
| `uv run a11ypilot experiment` | AnchorGatePolicy 分化表（离线确定性） |
| `uv run a11ypilot experiment --live` | 同一对比上真模型免费档（需 key） |
| `uv run a11ypilot experiment --live --tasks 8` | 套件级：8 任务子集 × 3 臂 |
| `uv run a11ypilot experiment --live --full` | 全量 25 任务（注意免费档配额） |
| `uv run pytest -m real_browser` | 真 Chromium 冒烟测试（先 `playwright install chromium`） |

## 仓库结构

```
src/a11ypilot/
├── obs.py                # aria 快照解析 / ref grounding / dom_diff
├── browser.py            # ★ Browser 协议冻结（Fake ⇄ Playwright 契约）
├── fake_browser.py       # 确定性站点图回放
├── playwright_browser.py # 真浏览器 executor（ref 注入适配层）
├── compressor.py         # ★ HistoryCompressor + 两个对照臂
├── failure_kb.py         # FTS5/BM25 + 哈希嵌入双检索 + 自动归档钩子
├── loop.py               # 五原语 + 重试状态机 + run_task
├── policy.py             # Policy 协议 + LLMPolicy + AnchorGatePolicy
├── provider.py           # OpenAI-compatible 免费端点客户端（stdlib urllib、缓存、退避）
├── tasks.py              # 25 任务套件（goal / gold 计划 / fail_once / accept）
├── harness.py            # canonical 对比 + run_suite + evaluate_llm_suite
├── report.py             # 静态 HTML 报告页
├── webjudge.py           # WebJudge（mock 词表 + 真模型裁判插槽）
└── cli.py                # task / demo / report / experiment
examples/shop/            # 真浏览器驱动的本地 file:// 店面
tests/                    # 离线确定性套件 + 真浏览器冒烟集
```

## 方法论与诚实纪律

<details>
<summary><b>本仓库给自己立的测量规矩</b></summary>

- **溢出口径唯一**：渲染上下文超过预算 *或* 截断标志置位。没有别的算法，
  也没有别的报法。
- **token 是代理口径**：所有标注 "tokens" 的数字都是 `chars//4`。凡出现处
  皆注明，绝不包装成真实分词器输出。
- **重试成本单独追踪**：重试步不渲染、不计入 `prompt_tokens`；LLMPolicy 下
  重试的真实 API 开销经 `llm_calls` 埋点透出，策略层与摘要层分列审计。
- **确定性策略下 bootstrap CI 退化**（零方差），如实报告——绝不包装成显著性。
- **Mock 边界逐条列明**，不藏：FakeBrowser 是站点图回放；ScriptedPolicy 不读
  上下文；mock 裁判保留用于离线测试。
- **只用免费资源**：永不使用付费 API。真模型走免费档（默认 NVIDIA 托管
  Nemotron 端点；可经环境变量切换到用户明确批准的等价免费端点）。key 只从
  环境变量进入；响应落盘缓存，重跑不烧配额。

</details>

## 项目文档

仓库内部文档以中文书写（本仓库的工作语言）：

- [`AGENTS.md`](AGENTS.md) — 工程规约与不变量
- [`ROADMAP.md`](ROADMAP.md) — 阶段计划、硬约束（§2）、已知缺陷台账（§8）
- [`CLAUDE.md`](CLAUDE.md) — AI 编码助手在本仓库工作的指引

## 当前状态

Phase A–D 已完成（双轨执行、LLMPolicy 管线 + 离线分化实验、25 任务套件 +
CI 报告页、双检索经验库）。当前前沿：套件级真模型评测（上方首批 n=8 数字）、
方差扩展、以及面向外部效度的 WebArena 子集。
