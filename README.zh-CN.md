<div align="center">

# A11yPilot

**浏览器智能体逛了许多页面后，还能找回购物车的状态吗？** 对比三种保存和检索无障碍树历史观察的策略。

[运行对照](#运行对照) · [示例商店](examples/shop/) · [实验指南](docs/guide.zh-CN.md) · [English](README.md)

</div>

## 在有限上下文中完成结账

固定脚本走 15 步，单次上下文预算为 450 个估算 token，每组重复 3 次。图中显示**累计输入量**，使用 `字符数 // 4` 估算。

[![完整历史累计 3602 个估算 token 且溢出。简单摘要为 1931，丢失 19 个状态锚点。A11yPilot 为 2675，无溢出或锚点丢失。](docs/assets/history-budget.svg)](src/a11ypilot/harness.py)

完整历史超出窗口，简单摘要丢失 19 个锚点。A11yPilot 保留了锚点和检索早期细节的句柄。脚本策略不读取压缩历史，因此三组在这个实验里都能完成任务。

## 运行对照

离线路径使用 Python 3.11+ 和 uv。

```bash
git clone https://github.com/EthyleneC2H4/a11ypilot.git
cd a11ypilot
uv sync --frozen
uv run a11ypilot demo
uv run a11ypilot experiment
```

第二个实验加入依赖历史状态的策略。要查看更大一组离线任务，运行 `uv run a11ypilot report` 并打开 `report.html`。

## 选择浏览器后端

| 后端 | 适用场景 |
| --- | --- |
| [FakeBrowser](src/a11ypilot/fake_browser.py) | 在确定性的站点图上重复运行同一任务。 |
| [Playwright](src/a11ypilot/playwright_browser.py) | 使用 Chromium 操作[本地商店](examples/shop/home.html)。 |

在 [8 个任务的真实模型试验](docs/guide.zh-CN.md#实验结果)中，A11yPilot 成功 3 次，另外两组各成功 2 次。样本量有限，尚不足以判断效果能否推广。

[压缩器](src/a11ypilot/compressor.py) · [策略](src/a11ypilot/policy.py) · [任务集](src/a11ypilot/tasks.py) · [路线图](ROADMAP.md)
