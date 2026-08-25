# ROADMAP §8 技术债清偿（第一批）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 清偿 ROADMAP §8.3 中可在无 key、无云主机条件下完成的 A 级缺陷全项（A1/A2/A3）+ 双轨对等关键项 B1（含 B2 的 skip 降级）+ C2，为 §8.4.1 的 `experiment --live` 钉死成本口径。

**Architecture:** 全部改动遵循既有分层——compressor/harness/report 是数据流上下游；examples/shop 与 fake_browser 站点图逐字对齐（只增不改）。每任务独立 TDD 循环 + 小步提交，收尾全量验证（pytest 绿 + demo EXIT 0）后同步 ROADMAP 台账。

**Tech Stack:** Python ≥3.11 / uv / pytest / ruff(E,F,I,W; line-length 100) / Playwright(chromium, 仅冒烟) / SQLite FTS5。

**Spec:** ROADMAP.md §8.3 缺陷台账（A1/A2/A3/B1/B2/C2 条目）、§8.4 改进建议 1–2、AGENTS.md 架构不变量 1–6。

## Global Constraints

- 一切演示离线确定：`uv run pytest -q` 全绿 + `uv run a11ypilot demo` EXIT=0 是每任务收工条件。
- 三臂共享 ingest/render/stats/retrieve 协议（不变量#1）；对照臂语义改动必须双向对齐。
- 锚点白名单 `ANCHOR_PREFIXES` 只增不减（不变量#2）；溢出口径 `rendered_tokens > budget or stats.truncated` 不得另立（不变量#3）。
- FakeBrowser 与 PlaywrightBrowser 方法签名/观察语义对齐（不变量#4）；站点图与店面 HTML **只增不改**（招牌数字存续前提）。
- 确定性优先：测试禁随机性/时间戳（不变量#5）；RenderStats 字段是报告页消费的契约（不变量#6）。
- token 口径 chars//4 且诚实标注；「压缩提升成功率」表述禁止（真模型数字缺位）。
- 小步提交；commit message 说明动了哪条不变量/清偿哪个台账编号。

---

### Task 1: A1 —— NaiveSummarizer stub 摘要随历史滚动重算

**Files:**
- Modify: `src/a11ypilot/compressor.py`（NaiveSummarizer.__init__ / render、NaiveLLMSummarizer.render）
- Test: `tests/test_compressor.py`

**Interfaces:**
- Produces: `NaiveSummarizer.summary_frozen: bool`（False=stub 每次 render 重算并覆盖；True=render 不覆盖现有摘要，仅 NaiveLLMSummarizer 在成功调用后置位）。

- [x] **Step 1: 写失败测试**（追加到 tests/test_compressor.py）

```python
def test_naive_stub_summary_tracks_history_growth():
    """A1：stub 摘要每次 render 重算——被摘要区增长后覆盖范围跟进（不再停在首触时刻）。"""
    n = NaiveSummarizer(budget_tokens=60, keep_last=1)
    n.ingest(1, "snapshot", SNAP_HOME)
    n.render()
    assert n.summary is None                       # 未触发阈值
    n.ingest(2, "snapshot", SNAP_ITEM)
    first = n.render()
    assert "前 1 步" in first
    n.ingest(3, "snapshot", SNAP_ITEM.replace("1 item", "9 items"))
    second = n.render()
    assert "前 2 步" in second                     # 覆盖范围随历史推进
    assert "前 1 步" not in second


def test_naive_llm_summary_frozen_against_stub_overwrite():
    """LLM 版真摘要一次生成后冻结（llm_calls 对称性）；stub 降级路径不受影响。"""
    def fn(_raw):
        return "压缩后的语义摘要"

    n = NaiveLLMSummarizer(budget_tokens=60, keep_last=1, summarize_fn=fn)
    n.ingest(1, "snapshot", SNAP_HOME)
    n.ingest(2, "snapshot", SNAP_ITEM)
    out1 = n.render()
    assert n.llm_calls == 1 and "压缩后的语义摘要" in out1
    n.ingest(3, "snapshot", SNAP_ITEM.replace("1 item", "2 items"))
    out2 = n.render()
    assert n.llm_calls == 1                        # 不重复调用
    assert "压缩后的语义摘要" in out2              # 真摘要不被 stub 覆盖
```

（文件头 import 处补 `NaiveLLMSummarizer`。）

- [x] **Step 2: 跑测试确认失败**

Run: `uv run pytest tests/test_compressor.py -q`
Expected: 两个新测试 FAIL（旧实现 summary 冻结在首触文本）

- [x] **Step 3: 最小实现**

NaiveSummarizer.__init__ 加 `self.summary_frozen = False`（注释：A1——True 时 render 不以 stub 覆盖现有摘要）；render 中：

```python
if total > self.budget * self.trigger:
    if self.summary is None or not self.summary_frozen:
        head = " ".join(
            e.text.splitlines()[0] for e in self.entries[: -self.keep_last]
        )
        self.summary = f"[summary] 前 {len(self.entries) - self.keep_last} 步操作记录: " \
                       f"{head[:160]}"
    self.summarized_upto = max(
        self.summarized_upto, len(self.entries) - self.keep_last
    )
```

NaiveLLMSummarizer.render 成功路径加 `self.summary_frozen = True`；两类 docstring 补 A1 语义说明。

- [x] **Step 4: 全量绿**

Run: `uv run pytest -q`（哨兵 test_three_arm_tradeoff_story / test_divergence_* 必须仍绿——stub 文本含首行 URL 拼接，永不出现 "CART: 1"，分化 gate 行为不变）
Expected: PASS 全部

- [x] **Step 5: Commit** `fix(compressor): A1 naive stub 摘要随历史滚动重算；LLM 版冻结保护（对照臂语义修复）`

### Task 2: A2 —— 套件级 avg_llm_calls 透出

**Files:**
- Modify: `src/a11ypilot/harness.py`（ArmReport/EpisodeRecord 字段、run_suite/evaluate/evaluate_divergence/evaluate_llm 聚合）
- Modify: `src/a11ypilot/report.py`（主表列 + 口径说明行）、`src/a11ypilot/cli.py`（report 命令表格列）
- Test: `tests/test_phase_c.py`、`tests/test_phase_b.py`

**Interfaces:**
- Produces: `ArmReport.avg_llm_calls: float | None = None`（None=未采集）；`EpisodeRecord.llm_calls: int = 0`。

- [x] **Step 1: 失败测试**

tests/test_phase_c.py 追加：

```python
def test_suite_report_carries_avg_llm_calls():
    """A2：套件级 llm_calls 审计口径透出（ScriptedPolicy 下恒 0，管道先通）。"""
    sr = run_suite(repeats=1, seed=DEFAULT_SEED)
    assert all(r.avg_llm_calls == 0.0 for r in sr.arms)
    assert all(rec.llm_calls == 0 for rec in sr.records)
```

tests/test_phase_b.py 的 `test_evaluate_llm_plumbing_with_fake_provider` 尾部追加：

```python
    assert all(r.avg_llm_calls is not None and r.avg_llm_calls > 0 for r in reports)
```

- [x] **Step 2: 确认失败** Run: `uv run pytest tests/test_phase_c.py::test_suite_report_carries_avg_llm_calls -q` → FAIL（字段不存在）

- [x] **Step 3: 实现** ArmReport/EpisodeRecord 加字段；run_suite 构造 EpisodeRecord 时传 `llm_calls=res.llm_calls`，臂级聚合 `sum(r.llm_calls for r in recs)/n`；evaluate/evaluate_divergence/evaluate_llm 同式聚合 episodes。report.py 主表加 `<th>avg LLM 调用</th>` 列（None 渲染 `—`），口径说明加一行「avg LLM 调用 = 每回合策略层模型调用数均值……naive-LLM 臂多付的摘要调用由此可审计」。cli.py report 表格同列。

- [x] **Step 4: 全量绿** `uv run pytest -q`
- [x] **Step 5: Commit** `feat(harness): A2 套件级 avg_llm_calls 透出至 ArmReport/报告页（对照公平性审计口径）`

### Task 3: A3 —— 重试步不计 token 的记账口径注明（文档路线）

**Files:**
- Modify: `src/a11ypilot/loop.py`（run_task docstring 记账语义段）
- Modify: `src/a11ypilot/report.py`（口径说明一行）、`README.md`（token 口径句补半句）

选择 ROADMAP 两案中的「保持并在报告口径注明」——不改计数行为、不动招牌数字；数字变更流程留待真模型实验前统一决策。

- [x] **Step 1:** loop.py run_task docstring「token 记账语义」段末尾追加：重试迭代与终态步不渲染、不计入 prompt_tokens；LLM 策略下重试的真实 API 成本由 `EpisodeResult.llm_calls` 单独体现，引用 token 数时须注明「重试步不计」。
- [x] **Step 2:** report.py 口径说明加「· token 账不含重试迭代与终态步（期间不渲染）；LLM 策略的重试调用次数由 avg LLM 调用列单独审计。<br>」
- [x] **Step 3:** README.md 招牌实验节 token 口径处补「（重试步不计入 prompt token，重试成本由 llm_calls 埋点另计）」。
- [x] **Step 4:** `uv run pytest -q` 全绿（纯文档无行为变化）
- [x] **Step 5: Commit** `docs: A3 注明重试步不计 prompt_tokens 的记账口径（loop/report/README）`

### Task 4: C2 —— 经验库评测集扩到 12 查询 + 规范种子语料

**Files:**
- Modify: `src/a11ypilot/failure_kb.py`（新增 `SEED_RECORDS`、`EVAL_SET` 扩到 12 条）
- Modify: `src/a11ypilot/cli.py`（demo 第⑥幕改用 SEED_RECORDS）
- Test: `tests/test_phase_d.py`

**Interfaces:**
- Produces: `failure_kb.SEED_RECORDS: list[FailureRecord]`（8 条规范语料，覆盖 detached/form 校验/timeout/unknown-page/not-editable/wishlist-empty 错误族）；`EVAL_SET` 12 条 `(query, want 子串)`，want 均为 SEED_RECORDS 某 fix_text 的子串。

- [x] **Step 1: 失败测试**（test_phase_d.py：RECS 换成 SEED_RECORDS 种子；阈值收紧）

```python
from a11ypilot.failure_kb import EVAL_SET, SEED_RECORDS, ...

def _seed(kb):
    for r in SEED_RECORDS:
        kb.record(r)

def test_eval_set_has_twelve_queries():
    assert len(EVAL_SET) >= 12

def test_compare_methods_hits_on_expanded_set():
    kb = FailureKB()
    _seed(kb)
    result = kb.compare_methods(EVAL_SET, k=3)
    assert result["embedding"]["hit@k"] >= 0.75    # 阈值按实测钉住（回归警报线）
    assert result["bm25"]["hit@k"] >= 0.5
```

- [x] **Step 2: 确认失败**（EVAL_SET 只有 4 条 / SEED_RECORDS 不存在）
- [x] **Step 3: 实现** SEED_RECORDS 8 条 + EVAL_SET 12 条（want 与新语料逐条核对子串命中）；demo 第⑥幕 `for rec in SEED_RECORDS: kb.record(rec)` 替换内联 4 条。实测两路命中率后把断言钉在实测值下方留余量。
- [x] **Step 4: 全量绿** `uv run pytest -q && uv run a11ypilot demo`（第⑥幕表更新为 12 查询）
- [x] **Step 5: Commit** `feat(failure-kb): C2 评测集扩至 12 查询 + SEED_RECORDS 规范语料（命中率样本量加固）`

### Task 5: B1 —— 店面补 6 个扩展页 + 登录流真浏览器冒烟（含 B2 skip 降级）

**Files:**
- Create: `examples/shop/{deals,filter,login,wishlist,orders,review}.html`（元素表与 `fake_browser.PAGES` 扩展页逐字对齐：role/name/顺序；data-anchor 按 item/cart 模式声明）
- Modify: `examples/shop/shop.js`（只增不改：getWishlist/setWishlist + initLoginPage/initFilterPage/initWishlistPage/initOrdersPage/initReviewPage）
- Test: `tests/test_real_browser.py`

要点（对齐细节）：
- 可交互元素顺序决定 ref 编号，必须与 PAGES 表一致（如 wishlist: textbox "item name" → button "Save item" → button "Move all to cart"）。
- 锚点格式逐字对齐 Fake `_render`：wishlist 页 `CART: {n} items [{list}]`；orders 页正文 `last order: {oid}` / `no orders yet`。
- login 校验失败文案 `ERROR: form invalid: email and password required`（与 Fake.click 同文）。
- B2-lite：real_browser fixture 构造 PlaywrightBrowser 失败时 `pytest.skip`（chromium 缺失从 ERROR 降级 SKIP）。

- [x] **Step 1: 失败测试**（test_real_browser.py 追加）

```python
def test_extension_page_login_flow(real_browser):
    """B1 抽检：扩展页真浏览器可达且语义与 FakeBrowser 对齐（login 流代表）。"""
    kind, _ = real_browser.goto("login")
    assert kind == "snapshot"
    email_ref = find_ref(real_browser.last_snapshot_text, "email")
    assert real_browser.type_text(email_ref, "buyer@example.com")[0] == "snapshot"
    pw_ref = find_ref(real_browser.last_snapshot_text, "password")
    real_browser.type_text(pw_ref, "hunter2")
    sign_ref = find_ref(real_browser.last_snapshot_text, "Sign in")
    kind, _ = real_browser.click(sign_ref)
    assert kind == "snapshot"
    assert real_browser.last_snapshot_text.rstrip().endswith("/home.html")
```

fixture 改造（try/except → skip）见上。

- [x] **Step 2: 确认失败** `uv run pytest -q -m real_browser` → 新测试 FAIL（unknown page 'login'）
- [x] **Step 3: 实现** 6 个 HTML + shop.js init 函数
- [x] **Step 4: 绿** `-m real_browser` 全过（若本机 chromium 可用）；`uv run pytest -q` 离线套件不受影响
- [x] **Step 5: Commit** `feat(examples): B1 补齐 6 扩展页 HTML（锚点对齐 Fake）+ login 真浏览器冒烟 + B2 chromium 缺失降级 SKIP`

### Task 6: 全量验证 + ROADMAP 台账同步

- [x] `uv run ruff check --fix .` 干净
- [x] `uv run pytest -q` 全绿（记录新的通过数）
- [x] `uv run a11ypilot demo` EXIT=0；第④幕三方关系复验无损（溢出 100%/0%/0%，锚丢 0/&gt;0/0）
- [x] `uv run pytest -q -m real_browser`（chromium 可用时）
- [x] ROADMAP §8.3：A1/A2/A3/B1 标「✅ 已修 2026-08-26」；B2、C2 按**部分清偿**如实标注（保留原描述供追溯）；§8.4.1 注明前置已清偿
- [x] 最终 Commit：`docs: ROADMAP §8 缺陷台账状态同步（A1/A2/A3/B1 已修；B2/C2 部分清偿）`

### Task 6 追加：对抗式审查修复轮（同日）

五镜头（invariant/sentinel/parity/honesty/completeness）工作流审查
`310743d~1..HEAD` 全部改动，逐条对抗核实后 6 项确认（去重 5 件）、0 误报，
全部修复并各自提交：

- [x] F1（A·诚实口径）：报告页宣称「naive 多付的摘要调用可审计」但管道只聚合
  policy 层计数 → A2 真闭环：压缩器侧 llm_calls 统一埋点，summary_llm_calls
  经 EpisodeResult→EpisodeRecord→ArmReport 分列透出「avg 摘要调用」列；
  make_naive_llm_arm 落地接入 evaluate_llm；顺带修复 stub 抢占 summary 槽位
  致 LLM 摘要永不触发的潜伏缺陷（守卫改冻结语义）。commit cc9d4e5
- [x] F2（B·对齐）：wishlist/cart 空购物车锚点 `[]` vs Fake `[empty]` →
  JS 与静态 data-anchor 均补兜底。commit 69b17b8
- [x] F3（B·协议）：真轨校验失败恒返回 snapshot，重试状态机与 ERROR: 锚点
  白名单真轨失效 → PlaywrightBrowser.click 后探测可见 ERROR 降级 error 观察 +
  失败路径冒烟。commit dec6fd9
- [x] F4（C·对齐）：filter-status / review 成功提示为真轨独有观察 → 删除
  （HTML+JS 同步），对齐 Fake「动作后快照逐字不变」。commit 69b17b8
- [x] F5（B·完整性）：本台账同步即该项修复。
- 收尾复验：88 离线测试全绿 + 真浏览器冒烟 7/7 + demo EXIT=0 + ruff clean；
  报告 E2E 主表新列就位，套件关系无损（溢出 100%/0%/0%，锚丢 17.7>0）。

## 明确不做（本轮 defer）

- 需用户动作：`experiment --live`（待 key）、WebArena 云主机（待批准）、judge 一致率人工标注。
- 下一批债：B3（SHOP_DIR 打包）、C1（ref 反查升级）、C3（导航类验收强化——动套件语义需单独走数字流程）、C4（Mock 词表占位清理）、C5（校准窗口自动扫描工具）；
  本轮部分清偿残余：B2 手动安装路径文档化、C2 向量化挪到 record 时持久化。
