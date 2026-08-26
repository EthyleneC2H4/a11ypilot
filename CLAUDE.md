# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目定位

浏览器 Agent 的观察历史压缩器研究仓库（MVP）。核心命题：**上下文不是越全越好，而是越「可检索」越好**——用三方对比实验量化压缩器贡献：

| 配置臂 | 压缩器 | 预期特征 |
|---|---|---|
| no-compress | `NullCompressor` 逐字历史 | 长程必溢出（溢出率 100%） |
| naive-summarize | `NaiveSummarizer` 阈值全量摘要 | 最省 token 但锚点丢失 >0 |
| a11ypilot | `HistoryCompressor` 锚点白名单+去重+句柄 | 溢出 0 且锚点丢失 0 |

这套三方关系由哨兵测试固化（如 `test_three_arm_tradeoff_story`、`test_canonical_evaluate_numbers_unchanged`）。**任何改动不得破坏它**；哨兵红了说明你改了口径，不许靠弱化断言变绿。

必读文档（按序）：`AGENTS.md`（工程规约与架构不变量）→ `ROADMAP.md`（§2 硬约束、§8 已知缺陷台账）→ `README.md`（定位与招牌数字）。仓库语言为中文：文档、代码注释、commit message 均用中文。**例外（用户指定，2026-08-26）**：公开门面 `README.md` 默认英文，中文对映版在 `README.zh-CN.md`——两版内容须保持同步，改动任一版必须对映另一版。

## 常用命令

```bash
uv sync                                   # 安装依赖（Python ≥3.11，src 布局，uv.lock 入库）
uv run pytest -q                          # 全部离线确定性测试（默认排除 real_browser）
uv run pytest tests/test_compressor.py -q             # 单文件
uv run pytest tests/test_loop.py::test_giveup_after_max_retry -v   # 单个测试函数

# 真浏览器冒烟（默认被 pyproject addopts 排除，手动触发）
uv run playwright install chromium        # 一次性准备（本机曾卡下载，手动装法见 ROADMAP §8.3-B2）
uv run pytest -m real_browser

uv run ruff check --fix .                 # 风格检查（line-length=100，select E/F/I/W）

uv run a11ypilot demo                     # 六幕演示；EXIT 0 即通过（收工验收项）
uv run a11ypilot task --arm a11ypilot     # 单任务轨迹 + 压缩统计
uv run a11ypilot report                   # 25 任务套件 × bootstrap CI → report.html
uv run a11ypilot experiment               # 分化实验（离线确定性版）
A11YPILOT_API_KEY=… uv run a11ypilot experiment --live   # 真模型版（免费端点）
```

## 架构

一次执行的完整数据流（跨 6 个模块）：

```
tasks.py (goal/gold计划/fail_once/accept)
  → harness.py 选臂建压缩器 + FakeBrowser(fail_once 注入)
    → loop.run_task 主环：
        policy.next_action(rendered_context)      ← 压缩质量在这里第一次影响决策
          → resolve_and_execute: obs.find_ref 名字→[ref=eN] grounding
            → Browser.goto/click/type_text 返回 (kind, text) 观察
              → mem.ingest(step, kind, text)
                ├─ kind=="error" → dom_diff 定位变化，不推进计划指针重试同一意图
                │   （MAX_RETRY=2 次后 giveup；kb 在 giveup/重试成功时自动归档经验）
                └─ 成功 → mem.render() 的输出 = 下一步的 context，
                    同时计入 prompt_tokens；rendered>budget 或 truncated ⇒ overflow
```

关键分层：

- **Browser 协议双轨**（`browser.py` 冻结）：`FakeBrowser`（确定性站点图回放，默认测试路径）与 `PlaywrightBrowser`（真 chromium 跑 `examples/shop` file:// 店面）签名对齐——接真浏览器只换 executor 层，loop/harness 不动。error 观察必须以 `ERROR:` 开头（锚点白名单成员，重试状态机靠它识别报错）。
- **三臂共享协议**（不变量）：NullCompressor / NaiveSummarizer / HistoryCompressor 必须同具 ingest/render/stats/retrieve。溢出口径唯一：`rendered_tokens > budget or stats.truncated`，harness 之外不得另立标准。
- **HistoryCompressor 三机制**（`compressor.py`，答辩弹药不得弱化）：① 锚点白名单 `ANCHOR_PREFIXES = ("URL:", "CART:", "FORM:", "ERROR:")` 永不压缩；② 两级哈希内容寻址去重（同文本快照折叠 `[dup×N]`）；③ 被压原文保留 `obs-<sha8>` 句柄可显式 retrieve。
- **Policy 协议**（`policy.py`）：ScriptedPolicy 不读上下文（⇒ 三臂成功率相同）；AnchorGatePolicy 读上下文但不推理（离线分化实验：naive 臂 CART 锚点被摘要蒸发后诚实放弃）；LLMPolicy 经 provider 出五原语 JSON，temperature=0。
- **provider.py**：stdlib urllib 的 OpenAI-compatible 客户端（零新增依赖），磁盘缓存 + 种子化退避保实验可复现。
- **failure_kb.py**：SQLite FTS5/BM25 与 HashingEmbedder（char 3-gram，纯 stdlib）双检索对照；`run_task(kb=…)` 在重试成功/giveup 时自动归档 (任务, 报错原文, 解法)。
- **确定性纪律**：离线路径禁随机性与时间戳；实验随机性只在 harness 层以 seed 参数引入（bootstrap `DEFAULT_SEED`）。

## 硬约束（不可协商，详见 ROADMAP §2）

1. **免费资源红线**：禁止一切付费 API。真模型默认走 NVIDIA Nemotron 免费端点（base_url/model 可经 `A11YPILOT_BASE_URL`/`A11YPILOT_MODEL` 覆盖为用户明确提供的等价免费端点，如 OpenCode Zen 免费档），key 只从环境变量读取，任何代码路径不得硬编码。云主机租用须先获用户明确批准。
2. **mock-first 双轨制**：FakeBrowser 永远保留为测试替身；任何改动后 `uv run pytest -q` 全绿 + `uv run a11ypilot demo` EXIT=0 才算收工。
3. **对照公平性**：三臂接口对齐、预算一致；naive 臂升级真模型摘要后其余臂模型调用条件必须对称（llm_calls 埋点审计）。
4. **站点图只增不改**：既有页面元素表逐字冻结——招牌数字的存续前提。item 页无返回链接，脚本里跨页跳转一律用 `goto` 原语（写 `click:Back to search` 会触发 giveup）。
5. **埋点即契约**：RenderStats 字段语义写在 docstring 里，report.py 直接消费；token 口径一律是 chars//4 代理并诚实标注。
6. **提交纪律**：小步提交；commit message 说明动了哪条不变量或新增了哪个消融维度。每 Phase 至少一个 commit，收工时同步更新 ROADMAP 勾选。

## 诚实口径（表述红线)

- ScriptedPolicy 不读上下文 ⇒ MVP 三臂成功率相同；「压缩提升成功率」的说法在真模型实验完成前不得出现（目前唯一的分化证据是 AnchorGatePolicy 离线机制演示）。
- bootstrap CI 在确定性策略下方差为零而退化——如实报告，不要包装成显著性。

## 本仓库特有的坑

- **rich markup 吞括号**：console.print 含 `[ref=eN]`、`[dup×N]` 字面量时必须 `markup=False`，否则被当样式标签吞掉。
- **AnchorGatePolicy 校准窗口**（DIVERGENCE_BUDGET=400，可行窗口约 [230,415]）与站点图/分化计划三方耦合——改动任一侧哨兵测试会拦，需按 test_phase_b 注释重新校准。
- **预算双口径**：套件实验预算 450 是 Fake 文本口径；真浏览器 aria YAML 更长，冒烟预算放大到 1200。
- **SHOP_DIR 硬编码**（playwright_browser.py `parents[2]`）：wheel 安装场景下找不到 examples/shop（已知债 B3）。

## 当前状态与待办（2026-08-26 时点）

Phase A–D 已完成；套件级 LLMPolicy 真模型评测通路已建（`experiment --live --tasks N/--full`，含连续 provider_error 中止护栏）。当前门禁：94 离线测试 + 7 真浏览器冒烟全绿 + demo EXIT=0。动手改代码前先读 `ROADMAP.md` §8 的 A/B/C 三级缺陷台账——那里列了已知技术债（chromium 手动安装文档化、向量持久化未做等），避免重复踩坑或与既定修法冲突。

阻塞待办（需用户动作，agent 不要自行尝试）：① Zen 免费档配额恢复后重跑 `--full` 全量套件（首跑因 429 污染作废，见 ROADMAP §8.1）；② WebArena 云主机批准（未批准只做准备）；③ judge 一致率小样本人工标注。
