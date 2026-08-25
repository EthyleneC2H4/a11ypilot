# ROADMAP —— A11yPilot：MVP → v1.0 阶段性开发路径

> 本文档写给**零上下文接手本仓库的开发者（人类或 agent）**。
> 阅读顺序：`README.md`（定位与招牌实验）→ `AGENTS.md`（工程规约与不变量）→ 本文（做什么、按什么顺序、怎么算完成）。
> 工作方式：按 Phase 顺序推进；每个 Phase 的 DoD 全部满足才算关闭；任务逐项勾选，勾选状态随代码一起提交。

## 0. 一句话与完成态定义

**一句话**：浏览器 Agent 的观察历史压缩器——上下文不是越全越好，而是越「可检索」越好。用三方对比实验（无压缩 vs browser-use 式通用摘要 vs 本压缩器）量化贡献。

**v1.0 完成态（以下全部满足即封版打 tag）**：
1. Playwright 真浏览器 executor 替换 FakeBrowser（`Browser` 接口零破坏），15 步下单任务在真浏览器跑通；
2. LLMPolicy（免费端点 Nemotron）接入后，三方对比出现**成功率分化**数据——补上 MVP「三臂成功率相同」的缺口；
3. 真 WebJudge 判定管线跑通并给出校准基础数字（与人工判定的一致率）；
4. ≥20 任务 × 每臂 ≥5 重复的完整三方对比报告（bootstrap CI 置信区间）;
5. （可选加分）WebArena 自托管子集部署一次。

## 1. 当前状态快照（MVP，commit `fe78a71`，2026-08-25）

48 个离线确定性测试全绿；`uv run a11ypilot demo` EXIT=0。

| 模块 | 内容 | 状态 |
|---|---|---|
| `obs.py` | aria snapshot 解析 / `[ref=eN]` grounding / dom_diff；两级消歧（精确名优先于子串、interactive 优先） | ✅ |
| `fake_browser.py` | 确定性站点图回放（Playwright 替身，接口对齐） | ✅ |
| `compressor.py` | ★ HistoryCompressor + 对照臂 NaiveSummarizer / NullCompressor | ✅ |
| `failure_kb.py` | FTS5/BM25 失败经验检索（无 FTS5 构建降级 LIKE） | ✅ |
| `loop.py` | 五原语动作空间（goto/click/type/extract/done-fail）+ 显式失败恢复状态机（error→diff→重 grounding→MAX_RETRY=2→giveup） | ✅ |
| `harness.py` | 三方对比评测（成功率/步数/token/溢出率/锚点丢失），BUDGET_TOKENS=450 | ✅ |
| `webjudge.py` | WebJudge 骨架（Mock 词表裁判；真模型接入位已留） | ✅ |

**招牌数字（demo 三方对比表实测，不许无声退化）**：
15 步任务 ×3 重复——溢出率 no-compress **100%** / naive **0%** / a11ypilot **0%**；锚点丢失 **0 / 19.0 / 0**；prompt tokens 3602 / 1931 / 2675。一句话：用少量 token 溢价买回锚点与回放句柄。

**Mock 边界诚实清单**：
- FakeBrowser 是确定性站点图回放，不是真浏览器；
- 策略层是脚本策略（不读上下文）⇒ 三臂成功率相同——这是 MVP 已声明的缺口，Phase B 补上；
- token 口径是 chars//4 代理（诚实标注）；WebJudge 是词表 mock。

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

### Phase A：Playwright executor（纯本地，立即开工）
- [ ] 定义并冻结 `Browser` 协议（snapshot/goto/click/type/extract/close…），FakeBrowser 与 PlaywrightBrowser 双实现
- [ ] aria snapshot 获取：Playwright 的 `page.accessibility.snapshot` 或 `locator.aria_snapshot()`，输出格式对齐现有解析器（必要时在 obs.py 加适配层而非改解析器语义）
- [ ] 确定性策略：固定 viewport / 时钟 / 种子化等待，把真浏览器的非确定性关进 executor 层
- [ ] 测试：离线套件继续全走 Fake；新增标记 `@pytest.mark.real_browser` 的冒烟测试（本地手动触发）
**DoD**：同一 15 步下单任务在 Fake 与真浏览器（本地电商 mock 页或真实站点沙箱页）双跑通过；pytest 默认路径不变绿。
**风险**：aria snapshot 格式与 Fake 版本差异大 → 以 obs.py 适配层消化，禁止为迁就真浏览器放松压缩器不变量。

### Phase B：LLMPolicy + 真 WebJudge（补 MVP 最大缺口）
- [ ] `policy.py`：LLMPolicy 读压缩后的渲染上下文选下一动作（五原语 JSON 输出）；非法动作走既有重试状态机
- [ ] 三臂在**同一策略**下重跑：no-compress / naive-summarize / a11ypilot——现在策略真的读上下文了，压缩质量第一次能影响成功率
- [ ] NaiveSummarizer 升级选项：LLM 摘要版（与 a11ypilot 臂同模型同预算，保证对照公平）
- [ ] WebJudge 接真模型：JUDGE_SYSTEM prompt 已有骨架，接 provider + 输出解析 + UNCLEAR 处理规则
**DoD**：出现第一张「成功率分化」表（无论分化方向）；judge 与人工判定的初步一致率数字（小样本即可）。
**风险**：免费端点限流 → 重试退避 + 缓存同 prompt 响应；若 LLM 在长上下文臂反而更强，如实报告——负结果转成本-性能前沿分析。

### Phase C：任务集扩展 + 完整对比报告
- [ ] 任务集 10→20+：覆盖搜索/筛选/表单/多步购买/错误恢复等类型；每任务配 gold 路径与验收断言
- [ ] 每臂 ≥5 重复；bootstrap CI 进报告；埋点齐全（溢出率/锚点丢失/dups_collapsed/步数/token）
- [ ] 报告页升级：主表 + 分任务热力图 + 失败案例附录（哪些失败可归因于摘要丢锚点——anchors_lost 与失败的相关性分析）
**DoD**：一份可对外展示的完整对比报告（HTML）；结论段诚实标注统计效力。

### Phase D：失败经验库升级
- [ ] 本地免费 embedding（fastembed/ONNX 小模型）替代或并行于 BM25：同一失败查询两种检索的命中率对比
- [ ] 经验库写入时机自动化：giveup 后自动归档 (任务, 报错原文, 解法) 三元组
**DoD**：检索质量对比小表；经验库在重试中的实际命中演示。

### Phase E：WebArena 子集（可选，需用户批准云主机）+ 封版
- [ ] Linux 云主机部署 WebArena 子集（踩坑笔记入库）；跑通 ≥5 个站点内任务
- [ ] README 数字区换实测值；`git tag v1.0`
**DoD**：外部效度证据（非自建站点的任务也能跑）；录屏或截图入库。

### Phase F：可选深化
SoM（Set-of-Mark）视觉兜底通道（aria 不可用时的降级感知）；chrome-devtools-mcp 开发者视角工具集；向上游 browser-use 提 compaction 改进 PR（带我们的对比数据）；MCP server 化。

## 5. 明确不做（v1.0 scope 之外）

视觉优先的全模态 agent（本仓库立场是 a11y 树文本表征优先）；通用浏览器自动化 RPA 产品化；多 agent 协作；移动端自动化。

## 6. 新会话上手清单

1. `cd a11ypilot && uv sync && uv run pytest -q && uv run a11ypilot demo` —— 确认基线全绿（48 tests / EXIT=0），重点看第④幕三方对比表的三个数字；
2. 通读 `AGENTS.md` 与本文 §1–§2（尤其对照公平性与三层防线）；
3. `git log --oneline` + 本文勾选状态 ⇒ 定位当前 Phase；
4. 从第一个未完成 Phase 开工；涉及云主机租用的先向用户请示；
5. 收工：pytest 绿 → 更新本文勾选 → commit。
