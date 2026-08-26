# A11yPilot

> **浏览器 Agent 的上下文不是越全越好，而是越「可检索」越好。**
> 本仓库把 headroomd 式上下文压缩移植为 **GUI 观察历史压缩器**，并用三方对比实验
> （无压缩 vs browser-use 式通用摘要 vs 本压缩器）量化它的贡献。

A11yPilot = aria snapshot 感知 + 五原语受限动作空间 + 显式失败恢复状态机 +
**观察历史压缩器**（锚点白名单 / 两级哈希去重 / retrieve 回放句柄）+ 三方对比评测 harness。
双轨执行：FakeBrowser 离线确定性回放（默认测试路径）+ PlaywrightBrowser 真浏览器
executor（`-m real_browser` 冒烟）。

## 30 秒跑起来

```bash
uv sync
uv run pytest -q          # 离线确定性测试（80 passed）
uv run a11ypilot demo     # 六幕演示（EXIT 0 即通过）
```

demo 六幕：① aria snapshot 解析与 grounding → ② 失败恢复状态机（注入一次性故障，
报错→diff→重 grounding→重试） → ③ ★ 压缩器渲染结果与 retrieve 句柄 →
④ **三方对比表**（canonical 15 步任务 × 每臂 3 重复）→ ⑤ WebJudge 裁判管线 →
⑥ ★ 失败经验库（自动归档 + BM25/embedding 检索对比表）。

更多命令：

```bash
uv run a11ypilot report                    # 25 任务套件 × bootstrap CI → report.html
uv run a11ypilot experiment                # 分化实验（离线确定性版）
uv run a11ypilot experiment --live         # 同上，走免费端点真模型（需 key）
uv run a11ypilot experiment --live --tasks 8   # 套件级：8 任务子集 ×3 臂 → report-live.html
uv run playwright install chromium         # 真浏览器冒烟的一次性准备
uv run pytest -q -m real_browser           # 真浏览器冒烟（15 步任务 file:// 店面跑通）
```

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
- 策略层三档（诚实口径）：ScriptedPolicy 不读上下文 ⇒ 三臂成功率相同；
  **AnchorGatePolicy 读上下文** ⇒ 分化表已出（naive 臂成功率 0%——CART 锚点被摘要
  蒸发后策略诚实放弃；`uv run a11ypilot experiment` 可复现）；**LLMPolicy 套件级
  真模型数字已出**（2026-08-26，nemotron-3-ultra-free 免费档，8 任务子集 ×3 臂）：
  a11ypilot 臂 **38%**（3/8）vs 逐字/naive 各 **25%**（2/8）；no-compress 溢出率
  首现 25%，naive 锚点丢失均值 6.4（摘要触发回合单次丢 13–22 条锚线——蒸发机制
  首次实测）。方向与假设一致但 n=8 差 1 个任务、不足以下因果结论；残余失败以
  多约束验收下的模型能力为主（三臂齐挂）。复现：`uv run a11ypilot experiment
  --live --tasks 8`（prompt v2 口径：输出纪律硬化 + max_tokens=1024，数字随
  prompt 版本绑定）。
  token 口径 = chars//4 代理，诚实标注（重试步不计入 prompt
  token，重试成本由 llm_calls 埋点另计）；bootstrap CI 已内建。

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
├── obs.py               # aria snapshot 解析 / ref grounding / dom_diff
├── browser.py           # ★ Browser 协议（Fake 与 Playwright 双实现的契约）
├── fake_browser.py      # 确定性站点图回放（Playwright 替身，接口对齐）
├── playwright_browser.py# 真浏览器 executor（ref 注入适配层）
├── compressor.py        # ★ HistoryCompressor + 对照臂（含 LLM 摘要选项）
├── failure_kb.py        # FTS5/BM25 + HashingEmbedder 双检索 + 命中率对比
├── loop.py              # 五原语动作空间 + 重试状态机 + run_task（kb 自动归档钩子）
├── policy.py            # Policy 协议 + LLMPolicy + AnchorGatePolicy（分化演示）
├── provider.py          # OpenAI-compatible 免费端点客户端（stdlib、缓存、退避）
├── tasks.py             # 25 任务套件（goal/gold 计划/fail_once/验收断言）
├── harness.py           # canonical 三方对比 + run_suite（bootstrap CI）
├── report.py            # 静态 HTML 报告页（主表/热力图/失败附录）
├── webjudge.py          # WebJudge（Mock 词表 + RealWebJudge 免费端点版）
└── cli.py               # task / demo / report / experiment
```

## 路线图

Phase A–D 已完成（真浏览器双轨、LLMPolicy 管线与离线分化实验、25 任务套件 +
CI 报告页、经验库双检索与自动归档）。当前待办：配置 `A11YPILOT_API_KEY` 后跑
`experiment --live` 真模型分化数据；WebArena 自托管（Phase E）需批准云主机后执行。
详见 `ROADMAP.md`。

## 成本纪律

一切演示离线可跑；真实模型调用只走免费节点（NVIDIA 托管 Nemotron 端点，
key 经环境变量注入）——禁止任何付费 API。经用户明确提供的等价免费端点亦可用
（2026-08-26 起实测：OpenCode Zen 免费档 `nemotron-3-ultra-free`，
`A11YPILOT_BASE_URL=https://opencode.ai/zen/v1` + `A11YPILOT_MODEL` 覆盖即可；
响应磁盘缓存默认开启，重跑不重复消耗额度）。见工作区根 README。
