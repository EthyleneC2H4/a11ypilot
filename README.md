<div align="center">

# A11yPilot

### For browser agents, context isn't better when it's bigger — it's better when it's *retrievable*.

**An observation-history compressor for accessibility-tree browser agents,
quantified through a controlled three-arm comparison.**

English · [简体中文](README.zh-CN.md)

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![uv](https://img.shields.io/badge/uv-managed-DE5FE9)
![Tests](https://img.shields.io/badge/tests-offline%20deterministic%20%C2%B7%20green-16a34a)
![Playwright](https://img.shields.io/badge/browser-dual--track%20(Fake%20%7C%20Playwright)-ca8a04)
![Cost](https://img.shields.io/badge/LLM-free--tier%20only-f97316)
![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)

</div>

---

LLM browser agents keep every observation in a growing context. On long tasks that
context either **overflows** the window or **drowns the model's attention** in stale
snapshots. The standard fix — generic periodic summarization — saves tokens but
silently evaporates precisely the state an agent needs hours later: what's in the
cart, what the form already says, which URL failed, what the last error was.

A11yPilot treats history compression as a first-class research object. Instead of
asserting "our compressor is better," it pins the claim to a **three-arm controlled
experiment** with machine-checkable metrics, sentinel tests that freeze the
relations between arms, and an honesty discipline that forbids overclaiming.

## The three arms

| Arm | Compressor | Expected profile |
|---|---|---|
| `no-compress` | `NullCompressor` — verbatim history | must overflow on long tasks |
| `naive-summarize` | `NaiveSummarizer` — threshold-triggered full summary | cheapest tokens, loses anchors (>0) |
| `a11ypilot` | `HistoryCompressor` — anchor whitelist + hash dedup + retrieval handles | zero overflow, zero anchor loss, small token premium |

Every relation in this table is enforced by sentinel tests (`test_three_arm_tradeoff_story`,
`test_canonical_evaluate_numbers_unchanged`). If a change turns a sentinel red, the
change altered the measurement — weakening the assertion to get green is not allowed.

## Results

### ① Offline signature experiment — deterministic, reproducible

Canonical 15-step checkout task × 3 repeats per arm, deliberately tight 450-token
budget (`chars//4` proxy):

| Arm | Overflow rate | Anchors lost | Prompt tokens |
|---|---|---|---|
| no-compress | **100%** | 0 | 3,602 |
| naive-summarize | 0 | **19.0** | 1,931 |
| a11ypilot | 0 | **0** | 2,675 |

One sentence: *a modest token premium buys back every anchor and a replay handle.*

### ② Policy-level divergence — compression quality becomes success rate

With `ScriptedPolicy` (context-blind) all three arms tie. Swap in
`AnchorGatePolicy` — a deterministic policy that *reads* the rendered context at a
checkpoint — and compression quality directly decides success:

| Arm | Success | Overflow | Mechanism |
|---|---|---|---|
| no-compress | 100% | **100%** | anchors intact but window blown |
| naive-summarize | **0%** | 0 | `CART:` anchor summarized away → policy honestly aborts |
| a11ypilot | 100% | 0 | anchor whitelist keeps state visible |

Reproduce: `uv run a11ypilot experiment`

### ③ Live LLM suite — first real-model numbers (n=8)

`LLMPolicy` (structured JSON actions over a fixed primitive set, temperature=0)
driving all three arms on
`nemotron-3-ultra-free` via a free OpenAI-compatible endpoint, across a curated
8-task subset covering all seven task categories:

| Arm | Success | Avg steps | Overflow | Anchors lost | Summary calls |
|---|---|---|---|---|---|
| no-compress | 25% (2/8) | 9.4 | **25%** | 0 | 0 |
| naive-summarize | 25% (2/8) | 9.5 | 0 | **6.4** | 0.4 |
| a11ypilot | **38%** (3/8) | 10.1 | 0 | 0 | 0 |

This round produced the first *live* evidence for both cost mechanisms:
verbatim history hit the budget ceiling (overflow 25%), and naive summaries
evaporated 13–22 anchor lines on the episodes where they triggered.

> **Read this before citing these numbers.** n=8 with a one-task margin is not a
> causal result. Residual failures are dominated by model capability (multi-constraint
> acceptance criteria fail in all three arms alike); one endpoint-error episode is
> counted as a failure rather than dropped; numbers are bound to prompt version v2.
> The honest current claim is directional consistency plus mechanism evidence —
> nothing stronger.

Reproduce: `A11YPILOT_API_KEY=… uv run a11ypilot experiment --live --tasks 8`
(free tier only; disk-cached responses make re-runs essentially free)

## How it works

```mermaid
flowchart TD
    tasks["tasks.py — goal / gold plan / fail_once injection / accept assertion"] --> harness
    harness["harness.py — arm → compressor factory (same protocol, same budget)"] --> loop

    subgraph loop ["loop.run_task — planner/executor main loop"]
        policy["policy.next_action(context)<br/>compression quality enters the decision here"] --> ground["resolve_and_execute()<br/>accessible name → [ref=eN] grounding"]
        ground --> browser["Browser — dual track:<br/>FakeBrowser ⇄ PlaywrightBrowser"]
        browser --> obs["observation<br/>(snapshot / ERROR: …)"]
        obs --> ingest["mem.ingest(step, kind, text)"]
        ingest -- "error" --> retry["retry state machine<br/>dom_diff → re-grounding → same intent, max 2 retries"]
        ingest -- "success" --> render["mem.render() = next step's context<br/>+ prompt-token accounting"]
    end

    render --> policy
    retry --> policy
    render --> gate{"rendered > budget<br/>or truncated?"}
    gate -- "yes" --> ovf["overflow flag (per episode)"]
```

### The compressor's three mechanisms (vs. generic compaction)

1. **Anchor whitelist** — lines prefixed `URL:`, `CART:`, `FORM:`, `ERROR:` are never
   compressed. Task-critical state survives arbitrary summarization pressure.
2. **Two-level hash-based dedup** — identical snapshots collapse into `[dup×N obs-xxxx]`.
   Generic compaction pays full price again for every detour and refresh; here repeats
   cost one line.
3. **Retrieval handles** — compressed originals stay addressable as `obs-<sha8>` and can
   be explicitly `retrieve`d. Compression never means irreversible loss.

Plus a structured **failure knowledge base** (`failure_kb.py`): FTS5/BM25 and a stdlib
hashing embedder index `(task, error text, fix)` triples in parallel retrieval paths;
the loop archives experiences automatically on retry-success and give-up. Both paths
score 12/12 @hit-3 on the demo's evaluation set.

### Dual-track execution

`FakeBrowser` (deterministic site-graph replay, the default test path) and
`PlaywrightBrowser` (real Chromium over a local `file://` storefront in
`examples/shop/`) implement one frozen `Browser` protocol — switching to the real
browser touches only the executor layer; the loop, harness, and metrics don't move.

## Quickstart

```bash
git clone https://github.com/EthyleneC2H4/a11ypilot.git
cd a11ypilot
uv sync                    # Python ≥ 3.11, src layout, uv.lock checked in

uv run pytest -q           # offline deterministic tests (real-browser marked tests excluded)
uv run a11ypilot demo      # six-act demo — exit code 0 means pass
```

The six acts: aria-snapshot perception → failure-recovery state machine → compressor
render + retrieve handles → ★ three-arm comparison table → WebJudge pipeline →
★ failure-KB retrieval comparison.

## CLI

| Command | What it does |
|---|---|
| `uv run a11ypilot demo` | six-act offline demo, EXIT 0 = pass |
| `uv run a11ypilot task --arm a11ypilot` | single-task trace + compression stats |
| `uv run a11ypilot report` | 25-task suite × bootstrap CI → `report.html` |
| `uv run a11ypilot experiment` | AnchorGatePolicy divergence table (offline, deterministic) |
| `uv run a11ypilot experiment --live` | same comparison on a real free-tier model (needs key) |
| `uv run a11ypilot experiment --live --tasks 8` | suite-level: 8-task subset × 3 arms |
| `uv run a11ypilot experiment --live --full` | full 25-task suite (watch the free-tier quota) |
| `uv run pytest -m real_browser` | real-Chromium smoke tests (one-time `playwright install chromium`) |

## Repository layout

```
src/a11ypilot/
├── obs.py                # aria-snapshot parsing / ref grounding / dom_diff
├── browser.py            # ★ frozen Browser protocol (Fake ⇄ Playwright contract)
├── fake_browser.py       # deterministic site-graph replay
├── playwright_browser.py # real-browser executor (ref-injection adapter)
├── compressor.py         # ★ HistoryCompressor + both control arms
├── failure_kb.py         # FTS5/BM25 + hashing embedder, auto-archival hooks
├── loop.py               # five primitives + retry state machine + run_task
├── policy.py             # Policy protocol + LLMPolicy + AnchorGatePolicy
├── provider.py           # OpenAI-compatible free-endpoint client (stdlib urllib, cache, backoff)
├── tasks.py              # 25-task suite (goal / gold plan / fail_once / accept)
├── harness.py            # canonical comparison + run_suite + evaluate_llm_suite
├── report.py             # static HTML report page
├── webjudge.py           # WebJudge (mock vocab + real-model judge slot)
└── cli.py                # task / demo / report / experiment
examples/shop/            # local file:// storefront the real browser drives
tests/                    # offline deterministic suite + real-browser smoke set
```

## Methodology & honesty discipline

<details>
<summary><b>The measurement rules this repo holds itself to</b></summary>

- **Overflow has one definition**: rendered context exceeds budget *or* truncation
  flagged. Nothing else counts; nothing else is reported.
- **Tokens are a proxy**: everything labeled "tokens" is `chars//4`. Stated everywhere
  it matters, never dressed up as real tokenizer output.
- **Retry costs are tracked separately**: retry steps don't render/count into
  `prompt_tokens`; the real API cost of retries under `LLMPolicy` surfaces through
  `llm_calls` instrumentation, split by policy-layer vs. summarizer-layer calls.
- **Bootstrap CIs degenerate under deterministic policies** (zero variance) and are
  reported as such — never packaged as significance.
- **Mock boundaries are enumerated**, not hidden: FakeBrowser is a site-graph replay;
  ScriptedPolicy doesn't read context; the mock judge stays for offline tests.
- **Free resources only**: no paid APIs, ever. Real-model runs go through free tiers
  (default: NVIDIA-hosted Nemotron endpoint; env-overridable to equivalent
  user-approved free endpoints). Keys enter only via environment variables; responses
  are disk-cached so re-runs don't burn quota.

</details>

## Project documents

Internal docs are written in Chinese (the working language of this repo):

- [`AGENTS.md`](AGENTS.md) — engineering invariants & conventions
- [`ROADMAP.md`](ROADMAP.md) — phase plan, hard constraints (§2), known-defect ledger (§8)
- [`CLAUDE.md`](CLAUDE.md) — guidance for AI coding assistants working in this repo

## Status

Phase A–D complete (dual-track execution, LLMPolicy pipeline + offline divergence,
25-task suite with CI reporting, dual-retrieval failure KB). Current frontier:
suite-level live-model evaluation (first n=8 numbers above), variance expansion,
and WebArena subset for external validity.
