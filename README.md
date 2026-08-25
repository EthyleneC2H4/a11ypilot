# A11yPilot

> **浏览器 Agent 的上下文不是越全越好，而是越「可检索」越好。**
> 本仓库把 headroomd 式上下文压缩移植为 **GUI 观察历史压缩器**，并用三方对比实验
> （无压缩 vs browser-use 式通用摘要 vs 本压缩器）量化它的贡献。

A11yPilot（MVP）= aria snapshot 感知 + 五原语受限动作空间 + 显式失败恢复状态机 +
**观察历史压缩器**（锚点白名单 / 两级哈希去重 / retrieve 回放句柄）+ 三方对比评测 harness。
MVP 全程离线确定性（FakeBrowser 回放确定性站点图）；Playwright/WebArena 接入位见路线图。

## 30 秒跑起来

```bash
uv sync
uv run pytest -q          # 离线确定性测试
uv run a11ypilot demo     # 五幕演示（EXIT 0 即通过）
```

demo 五幕：① aria snapshot 解析与 grounding → ② 失败恢复状态机（注入一次性故障，
报错→diff→重 grounding→重试） → ③ ★ 压缩器渲染结果与 retrieve 句柄 →
④ **三方对比表**（15 步任务 × 每臂 3 重复）→ ⑤ WebJudge 裁判管线（Mock 版）。

## 招牌实验：压缩器三方对比（W3-4 完整版的设计骨架）

同一 15 步下单任务、同一收紧预算（450 tok 代理口径），三个配置臂：

| 配置臂 | 溢出率 | 锚点丢失 | prompt 成本 | 一句话 |
|---|---|---|---|---|
| no-compress（逐字历史） | **100%** | 0 | 最高 | 长程必撞窗口上限 |
| naive-summarize（browser-use 式阈值摘要） | 0 | **>0** | 最低 | 最省但关键状态蒸发 |
| a11ypilot（本仓库） | 0 | **0** | 中间 | 用少量 token 溢价买回锚点+句柄 |

- **溢出率形式化定义**：模型实际收到的上下文超过预算（触达窗口上限或触发截断事件）的任务占比。
- **锚点丢失埋点**：原始历史中出现过、渲染结果中消失的 `URL:/CART:/FORM:/ERROR:` 行数——
  这是「通用摘要会丢什么」的机器可查证据。
- MVP 的策略层为脚本策略（不读上下文），故三臂成功率相同；接真模型后成功率分化是 W1 实验。
  token 口径 = chars//4 代理，诚实标注；每臂重复次数参数化，bootstrap CI 在真模型阶段启用。

## 压缩器的三条机制级差异（对 browser-use 内置 compaction）

1. **两级哈希内容寻址去重**：同文本快照折叠为一行 `[dup×N obs-xxxx]`——compaction 是
   全量 LLM 摘要，没有去重语义，绕路/刷新页面产生的重复观察全部照付 token。
2. **FTS5/BM25 失败经验结构化检索**（`failure_kb.py`）：mem0 是通用记忆层；
   这里是 (任务, 报错原文, 解法) 的专用索引，重试前用当前报错查历史相似失败。
3. **可复现量化闭环**：anchors_lost / dups_collapsed / raw→rendered tokens 等埋点内建，
   直接进评测报告——上游没有这套对比协议。

信息保留三层防线（应对「压缩=丢信息」质疑）：锚点白名单永不压缩 → 被压缩原文保留
`obs-*` 句柄可显式 retrieve → 预注册负结果预案（若长程成功率反降，报告转为
成本-性能前沿分析，负结果仍是贡献）。详见 `../proposals/04-a11y-pilot.md` §4.3。

## 结构

```
src/a11ypilot/
├── obs.py            # aria snapshot 解析 / ref grounding / dom_diff
├── fake_browser.py   # 确定性站点图回放（Playwright 替身，接口对齐）
├── compressor.py     # ★ HistoryCompressor + 对照臂 NaiveSummarizer/NullCompressor
├── failure_kb.py     # FTS5/BM25 失败经验检索（无 FTS5 构建降级 LIKE）
├── loop.py           # 五原语动作空间 + 重试状态机 + run_task
├── harness.py        # 三方对比评测（成功率/步数/token/溢出率/锚点丢失）
├── webjudge.py       # WebJudge 骨架（Mock 确定性裁判；真模型接入位）
└── cli.py            # task / demo
```

## 路线图

W1：Playwright executor（替换 FakeBrowser）+ LLMPolicy（免费节点）；10 任务录屏。
W2：WebArena 自托管子集 + BrowserGym 适配 + 真 WebJudge。W3-4：完整三方对比 +
SoM 视觉兜底通道。W5-8：chrome-devtools-mcp 开发者视角工具集；向上游 browser-use 提 PR。

## 成本纪律

一切演示离线可跑；真实模型调用只走免费节点（NVIDIA 托管 Nemotron 端点，
key 经环境变量注入）——禁止任何付费 API。见工作区根 README。
