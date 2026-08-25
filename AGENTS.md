# AGENTS.md — A11yPilot

面向 AI 编码代理与本仓库贡献者的工程约定。

## 项目定位

带观察历史压缩器的浏览器 Agent（MVP）。核心命题：**压缩器的贡献可量化、可对比**——
任何改动不得破坏 `test_three_arm_tradeoff_story` 固化的三方关系
（溢出率：no-compress=1、两压缩臂=0；锚点丢失：ours=0、naive>0）。

## 技术栈与命令

- Python ≥3.11；运行依赖仅 typer/rich；包管理 uv；构建 hatchling。
- 测试必须离线、确定、无网络：`uv run pytest -q`（FakeBrowser 禁止引入随机性/时间戳）
- 风格：`uv run ruff check --fix .`（line-length 100，select E/F/I/W）
- demo：`uv run a11ypilot demo`

## 架构不变量（改代码前必读）

1. **三臂接口一致**：NullCompressor / NaiveSummarizer / HistoryCompressor 必须共享
   ingest/render/stats/retrieve 协议——对照臂缺失或不对等会让对比失去说服力。
2. **锚点白名单只增不减**：ANCHOR_PREFIXES 新增前缀须同时补测试
   `test_anchor_whitelist_covers_all_prefixes` 的覆盖自动生效。
3. **溢出口径统一**：overflow = rendered_tokens > budget 或 stats.truncated；
   不要在 harness 之外另立标准。
4. **FakeBrowser 是 Playwright 的替身**：方法签名保持对齐
   （snapshot/click/type/goto），接入真浏览器时只换 executor 层，loop/harness 不动。
5. **确定性优先**：站点图、故障注入、order id、judge 词表全部确定性；
   需要随机性的实验在 harness 层以 seed 参数引入，不许散落各处。
6. **埋点即契约**：RenderStats 字段语义写进 docstring；报告页直接消费这些字段。

## 诚实口径

- MVP 策略层为脚本策略，不读上下文——README 已注明三臂成功率相同的原因；
  任何「压缩提升成功率」的表述在真模型实验完成前不得出现。
- token 数一律标注 chars//4 代理口径；重复次数与 CI 状况如实报告。

## 提交约定

小步提交；commit message 说明动了哪条不变量或新增了哪个消融维度。
