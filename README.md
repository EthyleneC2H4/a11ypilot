<div align="center">

# A11yPilot

**Can a browser agent still find the right cart after a long session?** Compare three ways to keep and retrieve accessibility-tree observations.

[Run the comparison](#run-the-comparison) · [Sample shop](examples/shop/) · [Experiment guide](docs/guide.md) · [简体中文](README.zh-CN.md)

</div>

## A checkout under a tight context budget

The scripted task runs for 15 steps with a budget of 450 estimated tokens per context. Each strategy runs three times. The chart shows **cumulative** prompt estimates using `chars // 4`.

[![Full history uses 3,602 estimated prompt tokens and overflows. Summaries use 1,931 and lose 19 anchors. A11yPilot uses 2,675 with neither loss nor overflow.](docs/assets/history-budget.svg)](src/a11ypilot/harness.py)

Full history overflowed. A short summary dropped 19 state anchors. A11yPilot kept the anchors and retained handles for retrieving older details. The scripted policy completed all three runs in each arm because it did not consult the compressed history.

## Run the comparison

Python 3.11+ and uv are sufficient for the offline track.

```bash
git clone https://github.com/EthyleneC2H4/a11ypilot.git
cd a11ypilot
uv sync --frozen
uv run a11ypilot demo
uv run a11ypilot experiment
```

The second command compares policies that need the stored state. For a broader offline report, run `uv run a11ypilot report` and open `report.html`.

## Pick a browser backend

| Track | What it tests |
| --- | --- |
| [FakeBrowser](src/a11ypilot/fake_browser.py) | Repeat a task against a deterministic site graph. |
| [Playwright](src/a11ypilot/playwright_browser.py) | Exercise real Chromium against the [local storefront](examples/shop/home.html). |

The [eight-task live pilot](docs/guide.md#results) found three successes with A11yPilot and two with each comparison arm. That small sample cannot establish a general improvement.

[Compressor](src/a11ypilot/compressor.py) · [Policy](src/a11ypilot/policy.py) · [Tasks](src/a11ypilot/tasks.py) · [Roadmap](ROADMAP.md)
