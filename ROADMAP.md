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
  并行于 BM25：compare_methods 同查询集命中率对比
  （历史实测 embedding 100% vs bm25 75% @hit3；注：C2 扩评测集至 12 条后两路均
  12/12——当前口径以 demo 第⑥幕输出与 test_phase_d 断言为准）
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

## 8. 完成度盘点与改进清单（2026-08-25，Phase A–D 收工时点）

> 本节写给下一个接手者：哪些是真完成、哪些是「结构完成但数字待补」、
> 哪些是已知缺陷。按严重程度分级；每条给现象 → 影响 → 建议修法。

### 8.1 完成度矩阵

| 事项 | 状态 | 说明 |
|---|---|---|
| v1.0-① 真浏览器双轨 | ✅ 完成 | DoD 双跑通过；冒烟测试默认排除、手动触发 |
| v1.0-② LLMPolicy 分化数据 | ◐ 套件级数字已出 | 代码/管线/离线分化表 ✅；2026-08-26 **套件级真模型数字**（nemotron-3-ultra-free，8 任务子集 ×3 臂）：ours **38%**(3/8) vs 逐字/naive 各 **25%**(2/8)；no-compress 溢出率首现 **25%**、naive 锚点丢失均值 **6.4**（长轨迹摘要触发后单回合丢 13/22 条锚点——蒸发机制首次实测）。方向与假设一致但 n=8 差 1 个任务，**仍不足以下因果结论**；残余失败以多约束验收下的模型能力为主（三臂齐挂）；prompt 版本 v2（输出纪律硬化 + max_tokens=1024），数字随版本绑定。全量 25 任务首跑因 Zen 429 配额打满污染作废（52/75 回合 provider_error，未引用）；已加连续 provider_error 中止护栏，待额度恢复 `--full` 重跑（缓存使前 8 任务零成本） |
| v1.0-③ 真 WebJudge 校准 | ◐ 结构完成 | RealWebJudge 已实现 + 离线解析测试；**与人工判定一致率待真模型** |
| v1.0-④ 完整对比报告 | ✅ 完成 | 25 任务 × bootstrap CI × HTML 报告页；CI 退化诚实标注 |
| v1.0-⑤ WebArena 子集 | ⬜ 未动 | Phase E，等云主机批准（§2.2） |
| Phase D 经验库升级 | ✅ 完成 | 双检索对比 + 自动归档进 demo 第⑥幕 |
| Phase F 可选深化 | ⬜ 未动 | SoM 兜底 / chrome-devtools-mcp / 上游 PR / MCP server 化 |

### 8.2 阻塞待办（需要用户动作）

1. **配置 `A11YPILOT_API_KEY` 后跑 `uv run a11ypilot experiment --live`**
   ——补真模型成功率分化表（v1.0-② 的最后一步）。免费端点 ~40 req/min，
   repeats 从 1 起步；响应磁盘缓存已内建，重跑不重复计费额度。
   （✅ 首批数字已出 2026-08-26：单任务 n=1 + 套件级 8 任务子集，见 §8.1
   v1.0-② 行；套件级命令 `experiment --live --tasks N`。剩余提方差路径：
   扩全量 25 任务、换采样参数、加 repeats——均属后续工作，当前数字不足以
   下因果结论的口径不变。）
2. **WebArena 云主机批准**——Phase E 开工前提；未批准前只做准备不租用。
3. **judge 一致率小样本标注**——需要人工对 ~20 条轨迹给出 YES/NO 标签，
   与 RealWebJudge 输出对账（v1.0-③ 收口）。

### 8.3 已知缺陷与技术债

**A 级（影响实验口径的诚实性，优先修）**

| # | 缺陷 | 影响 | 建议 | 状态 |
|---|---|---|---|---|
| A1 | **NaiveSummarizer stub 摘要触发后不滚动**（compressor.py）：为保护 NaiveLLMSummarizer 不被覆盖，`if self.summary is None` 使 stub 也固定为首次文本，但 summarized_upto 继续推进 | 长任务 naive 臂的「摘要」内容陈旧——被摘要区在增长而摘要文本停在第一次触发时刻；对照臂语义有偏差 | stub 路径恢复每次 render 重算（仅 LLM 版受 None 保护），或摘要带 `(as of Sxx)` 戳并加测试固化 whichever 语义 | ✅ 已修 2026-08-26（stub 每次 render 重算 + `summary_frozen` 冻结保护 LLM 版） |
| A2 | **套件级无 llm_calls 汇总**（harness.py ArmReport）：EpisodeResult.llm_calls 已埋点但 run_suite 未透出到臂级报告 | 违反 §2.4 对照公平性审计要求——naive-LLM 臂比 a11ypilot 臂多付的摘要调用次数不可见 | ArmReport 加 avg_llm_calls 字段，run_suite 汇总，report.py 主表加列 | ✅ 已修 2026-08-26（avg_llm_calls + avg_summary_llm_calls 分列透出；压缩器侧计数全链路接入；make_naive_llm_arm 落地并修复 stub 抢占槽位致 LLM 摘要永不触发的潜伏缺陷） |
| A3 | **重试迭代不计 prompt_tokens**（loop.py 记账契约）：错误→重试期间不渲染不计数（MVP 遗留语义）；LLMPolicy 下重试真实发生 API 调用（llm_calls 已计）但 token 账未计 | 真模型实验的成本口径低估重试开销；脚本策略无感 | 二选一：保持并在报告口径注明「重试步不计」，或重试也渲染计数（会改招牌数字，需走数字变更流程） | ✅ 已修 2026-08-26（取「保持 + 口径注明」路线：loop docstring 与报告页口径说明同步） |

**B 级（双轨不对等与覆盖缺口）**

| # | 缺陷 | 影响 | 建议 | 状态 |
|---|---|---|---|---|
| B1 | **HTML 店面缺 6 个扩展页面**（examples/shop/ 仅原始 7 页）：deals/filter/login/wishlist/orders/review 只有 FakeBrowser 实现 | 25 任务套件只能在 Fake 跑；真浏览器仅 canonical 任务可达——双轨覆盖不对等，「套件级真浏览器验证」暂不可能 | 补 6 个 HTML（data-anchor 锚点声明照 item/cart 模式）；冒烟测试扩一个扩展页代表（如 login 流） | ✅ 已修 2026-08-26（6 页补齐 + login 成功/失败双路径冒烟；失败路径 error 观察语义已在 executor 层对齐——点击后可见 ERROR 探测降级） |
| B2 | **chromium 二进制安装不可复现风险**：本机 playwright install 官方下载器卡死，实为 curl 并行分块手动装至 `~/Library/Caches/ms-playwright/chromium-1234` | 换机/CI 上 `-m real_browser` 可能因下载问题失败；INSTALLATION_COMPLETE 手工 touch | 文档化手动安装路径；或 CI 里预装浏览器缓存；考虑把 channel=chromium 的依赖写进冒烟测试 skipif 探测 | ◐ 部分（2026-08-26）：chromium 缺失 → fixture try/except 降级 SKIP 已做；手动安装路径文档化未做（转下一批） |
| B3 | **SHOP_DIR 相对 repo 布局硬编码**（playwright_browser.py parents[2]）：wheel 安装后 examples/shop 不随包分发 | pip 安装场景下 PlaywrightBrowser 默认构造直接 unknown page | examples 进 hatch 强制包含，或 SHOP_DIR 找不到时给出明确报错提示 | — |

**C 级（健壮性与小瑕疵，顺手修）**

| # | 缺陷 | 影响 | 建议 | 状态 |
|---|---|---|---|---|
| C1 | PlaywrightBrowser ref 反查依赖快照时的 role/name/nth 三元组缓存，DOM 变化后 nth 错位可能误点同名元素 | 真复杂页面误操作风险（本店面可控） | 升级为 playwright-mcp 式逐元素唯一 selector 快照 | — |
| C2 | failure_kb 向量缓存纯内存、EVAL_SET 固定 4 条偏小 | 磁盘库重开重算（确定性无损，仅性能）；命中率结论样本量弱 | EVAL_SET 扩到 ≥12 条；向量化挪到 record 时持久化 | ◐ 部分清偿（2026-08-26）：EVAL_SET 扩至 12 条 + SEED_RECORDS 规范语料 ✅（实测两路 12/12，警报线钉 ≥0.9）；向量化持久化未做（转下一批） |
| C3 | report 失败附录截断 20 条、deep-navigation-tour 等 navigation 任务 accept 恒真 | 大规模失败时附录不全；导航类验收弱 | 附录分页或全量输出开关；navigation 类至少断言终点 URL/状态字段 | — |
| C4 | MockWebJudge._vocab 占位未使用（代码注释已声明） | 无功能影响 | 真模型接入稳定后删除占位或落实词表逻辑 | — |
| C5 | AnchorGatePolicy 校准窗口 [360,452] 与站点图/计划三方耦合，改动任一侧需重新校准（哨兵测试会拦，但要手工重调） | 维护摩擦 | 可写一个自动扫预算窗口的小工具，校准从手工变半自动 | — |

### 8.4 改进方向建议（衔接 Phase F 与新发现）

1. **A2+A3 修完后先跑 `experiment --live`**——真模型数字落地前把成本口径钉死，避免出数字后再返工口径。
   （✅ 前置已清偿 2026-08-26：A1/A2/A3 已修，策略层与摘要层调用分列审计、重试口径已注明——key 配置后可直接开跑。）
2. **B1 补齐后做「套件级真浏览器抽检」**：25 任务中随机 5 个在 PlaywrightBrowser 跑通即可宣称双轨套件对等。
   （◐ 页面与失败路径语义已对齐（2026-08-26）；随机 5 任务抽检仍未做，做完前不得宣称「套件级双轨对等」。）
3. **分化表的三点增强**（离线侧仍可做）：多 gate（FORM:/ERROR: 各一）、跨任务聚合分化率、gate 通过率与 anchors_lost 的剂量关系曲线。
4. Phase F 原有项不变（SoM / chrome-devtools-mcp / 上游 PR / MCP server 化）；其中「向上游 browser-use 提 compaction 改进 PR」现在有了更强的弹药——离线分化表 + 套件报告可直接作附证。
