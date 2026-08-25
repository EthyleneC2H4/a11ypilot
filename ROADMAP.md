# ROADMAP —— A11yPilot：MVP → v1.0 阶段性开发路径

> 本文档写给**零上下文接手本仓库的开发者（人类或 agent）**。
> 阅读顺序：`README.md`（定位与招牌实验）→ `AGENTS.md`（工程规约与不变量）→ 本文（做什么、按什么顺序、怎么算完成）。
> 工作方式：按 Phase 顺序推进；每个 Phase 的 DoD 全部满足才算关闭；任务逐项勾选，勾选状态随代码一起提交。

## 0. 一句话与完成态定义

**一句话**：浏览器 Agent 的观察历史压缩器——上下文不是越全越好，而是越「可检索」越好。用三方对比实验（无压缩 vs browser-use 式通用摘要 vs 本压缩器）量化贡献。

**v1.0 完成态（以下全部满足即封版打 tag）**：
1. ✅ Playwright 真浏览器 executor 替换 FakeBrowser（`Browser` 接口零破坏），15 步下单任务在真浏览器跑通；
2. ◐ LLMPolicy（免费端点 Nemotron）接入——代码与离线分化实验已完成；**待用户配置 key 后跑真模型成功率分化数据**；
3. ◐ 真 WebJudge 判定管线已实现——待真模型校准基础数字（与人工判定的一致率）；
4. ✅ 25 任务 × 每臂 N 重复的完整三方对比报告（bootstrap CI 置信区间，HTML 报告页）；
5. （可选加分）WebArena 自托管子集部署一次（Phase E，需用户批准云主机）。

## 1. 当前状态快照（Phase A–D 已执行，commit 见 git log，2026-08-25）

85 个测试全绿（80 离线确定性 + 5 真浏览器冒烟）；`uv run a11ypilot demo` EXIT=0。

| 模块 | 内容 | 状态 |
|---|---|---|
| `obs.py` | aria snapshot 解析 / `[ref=eN]` grounding / dom_diff；两级消歧（精确名优先于子串、interactive 优先） | ✅ |
| `browser.py` | ★ Browser 协议冻结（snapshot/goto/click/type_text/order_placed/close） | ✅ Phase A |
| `fake_browser.py` | 确定性站点图回放（Playwright 替身）+ 6 个扩展页面（只增不改） | ✅ |
| `playwright_browser.py` | 真浏览器 executor（ref 注入适配层在 executor 消化） | ✅ Phase A |
| `compressor.py` | ★ HistoryCompressor + 对照臂（含 NaiveLLMSummarizer 升级选项） | ✅ |
| `failure_kb.py` | FTS5/BM25 + HashingEmbedder 余弦检索对照 + 命中率对比 | ✅ Phase D |
| `loop.py` | 五原语动作空间 + 失败恢复状态机 + kb 自动归档钩子 | ✅ |
| `harness.py` | canonical 三方对比 + run_suite（25 任务×臂×重复 + bootstrap CI） | ✅ Phase C |
| `tasks.py` | 25 任务套件（七类，各配 goal/gold 计划/fail_once/验收断言） | ✅ Phase C |
| `report.py` | 静态 HTML 报告页（主表+CI+热力图+失败附录） | ✅ Phase C |
| `provider.py` | OpenAI-compatible 免费端点客户端（stdlib 零依赖、缓存、种子退避） | ✅ Phase B |
| `policy.py` | Policy 协议 + LLMPolicy（读渲染上下文出五原语 JSON）+ AnchorGatePolicy | ✅ Phase B |
| `webjudge.py` | WebJudge（Mock 词表裁判 + RealWebJudge 免费端点接入位已实现） | ✅ |

**招牌数字（demo 三方对比表实测，不许无声退化——复验无损）**：
15 步任务 ×3 重复——溢出率 no-compress **100%** / naive **0%** / a11ypilot **0%**；
锚点丢失 **0 / 19.0 / 0**；prompt tokens 3602 / 1931 / 2675。一句话：用少量 token
溢价买回锚点与回放句柄。

**Phase B 分化数字（AnchorGatePolicy 离线确定性，`uv run a11ypilot experiment`）**：
同一上下文读取型策略下成功率 naive **0%**（CART 锚点被摘要蒸发）/ no-compress
100%（但溢出 100%）/ a11ypilot **100%**（溢出 0）——压缩质量第一次直接决定成功率。

**Mock 边界诚实清单（更新后）**：
- FakeBrowser 是确定性站点图回放，不是真浏览器（真浏览器通路已通，冒烟测试 `-m real_browser`）；
- 策略层：ScriptedPolicy 不读上下文（三臂成功率相同）；AnchorGatePolicy 读上下文
  但不推理（分化是机制演示）；LLMPolicy 真模型数字待免费端点 key 配置后实测；
- token 口径是 chars//4 代理（诚实标注）；WebJudge 词表 mock 保留用于离线测试。

**压缩器三条机制级差异（答辩弹药，改动时不得弱化）**：
1. 两级哈希内容寻址去重（compaction 是全量 LLM 摘要，无去重语义）；
2. 锚点白名单 `URL:/CART:/FORM:/ERROR:` 永不压缩 + 被压原文保留 `obs-*` 句柄可显式 retrieve（三层防线）；
3. anchors_lost / dups_collapsed / raw→rendered tokens 埋点内建，直接进评测报告。
溢出率形式化口径：rendered > budget 或 truncated 标志置位。

## 2. 硬约束（不可协商）

1. **免费资源红线**：禁止一切付费 API。真实模型只走 NVIDIA 托管 Nemotron 免费端点（OpenAI-compatible：base_url=`https://integrate.api.nvidia.com/v1`，key 从环境变量读取）。Playwright 本地使用零成本。
2. **云主机租金属现金支出，动之前必须获得用户明确批准**（WebArena 自托管预估 ¥150–400，提案 §7）。未批准前 Phase E 只做准备不执行。
3. **mock-first 与双轨制**：FakeBrowser 永远保留为测试替身；真浏览器通路不得破坏离线确定性——任何改动后 `uv run pytest -q` 全绿、`uv run a11ypilot demo` EXIT=0。
4. **对照公平性**：三方对比臂必须接口对齐、预算一致；naive 臂升级为真模型摘要后，其余臂的模型调用条件必须对称（这是实验效度的命门）。
5. **工程规格**：Python ≥3.11；src 布局；uv 管理（uv.lock 入库）；ruff `line-length=100`、`select=["E","F","I","W"]`；CLI 用 Typer（保留 `@app.callback()`）+ rich（输出含 `[ref=eN]`/`[dup×N]` 字面量时注意 markup 吞括号陷阱，详见 AGENTS.md）。playwright 等新依赖进主 deps 并在 commit message 说明。
6. **提交纪律**：`git -c user.name="EthyleneC2H4" -c user.email="ethylene@users.noreply.github.com"`；每 Phase 至少一个 commit；收工时更新本文勾选一并提交。

## 3. 阶段总览

| Phase | 名称 | 依赖 | 现金支出 | 核心产出 |
|---|---|---|---|---|
| A | Playwright executor | 无 | ¥0 | 真浏览器通路，Fake 双轨保留 |
| B | LLMPolicy + 真 WebJudge | A | ¥0（免费端点） | 成功率分化数据 |
| C | 任务集扩展 + 完整对比报告 | B | ¥0 | ≥20 任务 × ≥5 重复 + CI 报告页 |
| D | 失败经验库升级 | C 可并行 | ¥0 | BM25 → 本地 embedding 对照 |
| E | WebArena 子集（可选）+ 封版 | 用户批准云主机 | 视情况 | 外部效度 + tag v1.0 |
| F | 可选深化 | E | 视情况 | SoM 兜底 / chrome-devtools-mcp / 上游 PR |

## 4. 各 Phase 详情

### Phase A：Playwright executor（纯本地）——✅ 已完成
- [x] 定义并冻结 `Browser` 协议（snapshot/goto/click/type_text/order_placed/close），FakeBrowser 与 PlaywrightBrowser 双实现（`browser.py`）
- [x] aria snapshot 获取：`locator.aria_snapshot()`（≥1.49）；ref 注入适配层在 executor 消化，obs.py 解析器零改动
- [x] 确定性策略：固定 viewport 1280×720 / locale / 时区 / reduced-motion；file:// 本地店面零网络
- [x] 测试：离线套件全走 Fake；`@pytest.mark.real_browser` 冒烟测试默认排除、手动触发
**DoD 达成**：同一 15 步下单任务 Fake 与真浏览器（examples/shop file:// mock 店面）双跑通过；
pytest 默认路径不变绿（80 passed, 5 deselected）。
**执行备注**：真浏览器 aria YAML 比 Fake 文本长 ⇒ 冒烟预算放大至 1200（450 是 Fake
套件实验参数）；channel="chromium" 复用完整 CFT 二进制免装 headless-shell。

### Phase B：LLMPolicy + 真 WebJudge——✅ 结构完成（真模型数字待 key）
- [x] `policy.py`：Policy 协议统一 + LLMPolicy 读压缩后渲染上下文选下一动作（五原语 JSON 输出）；非法动作走既有重试状态机
- [x] 三臂在同一策略下重跑：**AnchorGatePolicy 离线分化实验已出表**（naive 成功率 0%，机制级证明「压缩质量→成功率」因果通路；哨兵测试固化校准窗口）
- [x] NaiveSummarizer 升级选项：NaiveLLMSummarizer（同模型同预算，llm_calls 埋点保证对照公平可审计）
- [x] WebJudge 接真模型：RealWebJudge 已实现（provider + 判定解析 + UNCLEAR≠成功单独计数）
- [ ] **待办（需用户配置 key）**：`A11YPILOT_API_KEY=… uv run a11ypilot experiment --live`
  跑真模型分化表 + judge 与人工判定一致率小样本
**DoD**：分化表已出（离线确定性版）；真模型版命令就绪。
**方案改进记录**：provider 层用 stdlib urllib 而非 openai SDK（零新增依赖、供应链面最小）；
响应磁盘缓存 + 种子化退避保实验可复现。

### Phase C：任务集扩展 + 完整对比报告——✅ 已完成
- [x] 任务集 10→**25**：购买/导航/筛选/表单/心愿单/错误恢复/购后七类；每任务配 gold 计划与 BrowserState 验收断言（`tasks.py`）
- [x] 每臂 ≥5 重复（`run_suite(repeats=…)`）；bootstrap CI（percentile、种子化）进报告；埋点齐全
- [x] 报告页升级：主表 + 分任务热力图 + 失败案例附录 + anchors_lost 分组对比（`report.py`，`uv run a11ypilot report`）
**DoD 达成**：25 任务套件级三方关系逐任务成立（哨兵测试固化）；可对外展示 HTML 报告；
结论段诚实标注 CI 退化（确定性策略方差为零）。demo 招牌数字经 evaluate() canonical
口径复验无损。
**执行备注**：站点图扩展严格「只增不改」——既有页面元素表逐字冻结是招牌数字的
存续前提；item 页无返回链接，跨页跳转一律 goto 原语（tasks.py 文件头备忘）。

### Phase D：失败经验库升级——✅ 已完成
- [x] 本地免费 embedding：HashingEmbedder（char 3-gram 哈希向量，stdlib 零下载确定性）
  并行于 BM25：compare_methods 同查询集命中率对比（demo 实测 embedding 100% vs bm25 75% @hit3）
- [x] 经验库写入时机自动化：run_task(kb=…) 在重试成功 / giveup 时归档 (任务, 报错原文, 解法) 三元组
**DoD 达成**：检索质量对比小表进 demo 第⑥幕；经验库在重试中的实际命中演示。
**方案改进记录**：fastembed 因 ONNX 模型需首次联网下载违反离线红线，降为可选插槽
（try_neural_embedder，本地安装后自动生效），默认实现纯 stdlib。

### Phase E：WebArena 子集（可选，需用户批准云主机）+ 封版
- [ ] Linux 云主机部署 WebArena 子集（踩坑笔记入库）；跑通 ≥5 个站点内任务
- [ ] README 数字区换实测值；`git tag v1.0`
**DoD**：外部效度证据（非自建站点的任务也能跑）；录屏或截图入库。

### Phase F：可选深化
SoM（Set-of-Mark）视觉兜底通道（aria 不可用时的降级感知）；chrome-devtools-mcp 开发者视角工具集；向上游 browser-use 提 compaction 改进 PR（带我们的对比数据）；MCP server 化。

## 5. 明确不做（v1.0 scope 之外）

视觉优先的全模态 agent（本仓库立场是 a11y 树文本表征优先）；通用浏览器自动化 RPA 产品化；多 agent 协作；移动端自动化。

## 6. 新会话上手清单

1. `cd a11ypilot && uv sync && uv run pytest -q && uv run a11ypilot demo` —— 确认基线全绿（80 tests / EXIT=0），重点看第④幕三方对比表三个数字与第⑥幕检索对比表；
2. 通读 `AGENTS.md` 与本文 §1–§2（尤其对照公平性与三层防线）；
3. `git log --oneline` + 本文勾选状态 ⇒ 定位当前 Phase；
4. 当前待办：① 用户配置 `A11YPILOT_API_KEY` 后跑 `uv run a11ypilot experiment --live`（真模型分化数据）；② Phase E 云主机需用户批准，未批准只做准备；
5. 真浏览器冒烟：`uv run playwright install chromium && uv run pytest -q -m real_browser`；
6. 收工：pytest 绿 → 更新本文勾选 → commit。

## 7. 执行记录（2026-08-25，Phase A–D 一揽子执行）

对原方案的四点改善（其余按原文执行）：
1. **Browser 协议补 `order_placed()`**——loop.py 原直接读 `browser.state.order_id`
   （FakeBrowser 内部），真浏览器 executor 无法等价提供；协议层抽象后双轨零破坏。
2. **provider 层 stdlib urllib**——不引 openai SDK：零新增运行依赖、供应链面最小，
   与「免费红线」的工程重量匹配；缓存+种子退避保确定性纪律。
3. **demo 第④幕钉死 canonical 口径**——evaluate() 收敛为单任务招牌数字口径，
   25 任务套件走 `run_suite`/`report` 命令；「不许无声退化」由测试契约化
   （test_canonical_evaluate_numbers_unchanged）。
4. **Phase D 默认 embedding 改为 HashingEmbedder**——fastembed 需联网下载模型，
   违反离线确定性红线；哈希向量纯 stdlib 且在本场景（短报错文本模糊匹配）
   实测优于 BM25（100% vs 75% @hit3）。

新增的关键实验资产：AnchorGatePolicy 离线分化表——在无 key 环境下把
「压缩质量→成功率」因果通路做成确定性、可哨兵化的机制证明。
