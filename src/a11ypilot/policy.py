"""策略层协议与 LLMPolicy（Phase B）：策略第一次真正读上下文。

Policy 协议统一脚本策略与 LLM 策略（三臂对照公平性的接口前提，AGENTS.md #1）：
- next_action(context)：context 为压缩器当前渲染结果——压缩质量由此第一次
  能影响决策质量；
- observe_error：报错反馈给策略（重试状态机不推进计划指针的语义不变）。

LLMPolicy 输出五原语 JSON；非法输出走既有重试状态机（unparsable→error→重试）。
模型调用只经 provider 层（免费端点红线见 provider.py）。
"""

from __future__ import annotations

import json
import re
from typing import Protocol

ACTION_SYSTEM = """你是浏览器 Agent 的决策器。根据任务目标与当前观察历史，
选择下一个动作。只输出一行 JSON，格式：
{"action": "goto|click|type|extract|done|fail",
 "arg": "元素名或页面名", "text": "type 动作的输入文本"}
规则：
- click 的 arg 必须是观察中出现的可交互元素的可访问名（如 "Add to cart"）；
- type 需要同时给 arg（文本框名）和 text（要输入的内容）；
- 任务目标已达成才允许 done；无法继续时用 fail。
输出纪律：回复的第一个字符必须是 { ，最后一个字符必须是 } 。禁止输出任何
解释、思考过程或 markdown 代码块——违反即判定动作失败。
不要输出多余字段。"""


class Policy(Protocol):
    """策略接口（Phase B 冻结）：ScriptedPolicy / LLMPolicy 共同实现。"""

    def start(self, goal: str) -> None:
        """回合开始：注入任务目标。"""
        ...

    def next_action(self, context: str = "") -> str:
        """给出五原语动作串；context 为压缩后的观察历史渲染。"""
        ...

    def observe_error(self, obs_text: str) -> None:
        """上一步动作产生报错观察。"""
        ...

    def advance(self) -> None:
        """上一步动作成功执行。"""
        ...

    @property
    def exhausted(self) -> bool:
        """True 后主环停止询问策略。"""
        ...


JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


class AnchorGatePolicy:
    """上下文读取型确定性策略（Phase B 离线分化演示）。

    与 ScriptedPolicy 的机制差异：在 @ANCHOR_GATE 检查点，下一步动作取决于
    渲染上下文中是否仍能看到必需锚点行——压缩器丢不丢关键状态，第一次直接
    决定成功率。诚实口径：这是确定性 stub 策略（读上下文但不推理），用于
    离线演示「压缩质量 → 成功率」的因果通路；真模型数字以 LLMPolicy 实测为准。
    """

    def __init__(self, actions: list[str], required_anchor: str) -> None:
        self.actions = list(actions)
        self.required = required_anchor       # 例："CART: 1"
        self.i = 0
        self._exhausted = False

    def start(self, goal: str) -> None:
        return

    def next_action(self, context: str = "") -> str:
        if self.i >= len(self.actions):
            self._exhausted = True
            return "fail:plan exhausted"
        act = self.actions[self.i]
        if act == "@ANCHOR_GATE":
            if self.required in context:
                self.i += 1
                return self.next_action(context)
            self._exhausted = True
            return f"fail:required state '{self.required}' not visible in context"
        return act

    def observe_error(self, obs_text: str) -> None:
        return

    def advance(self) -> None:
        self.i += 1

    @property
    def exhausted(self) -> bool:
        return self._exhausted


class LLMPolicy:
    """免费端点 LLM 策略：读渲染上下文产出五原语动作。

    确定性纪律：temperature 固定 0；同 prompt 响应由 provider 缓存复用；
    调用次数埋点进 EpisodeResult（三臂成本对称性审计用）。
    """

    def __init__(self, provider, max_history: int = 6) -> None:
        self.provider = provider
        self.max_history = max_history     # 内部对话轮次上限（防爆上下文）
        self.goal = ""
        self._turns: list[tuple[str, str]] = []   # (user, assistant)
        self._exhausted = False
        self.llm_calls = 0

    # ---- Policy 协议 ----
    def start(self, goal: str) -> None:
        self.goal = goal
        self._turns = []
        self._exhausted = False

    def next_action(self, context: str = "") -> str:
        user = (
            f"任务目标: {self.goal or '(未指定)'}\n\n"
            f"观察历史（已压缩）:\n{context or '(空——这是第一步)'}\n\n"
            "请输出下一动作 JSON。"
        )
        try:
            raw = self.provider.complete(
                ACTION_SYSTEM, user + self._history_tail(), temperature=0.0,
                # 推理型模型（如 nemotron-3-ultra）：思维链走独立字段、正文只含
                # 最终 JSON，但套件级中文长目标下思维链显著变长——512 会截断在
                # 思维链中途致正文零 JSON（2026-08-26 套件冒烟实测），1024 实证
                # 恢复多数回合的格式遵循；免费端点无成本约束，余量换稳健。
                max_tokens=1024,
            )
        except Exception as exc:           # 端点故障 → 走 fail 原语而非崩溃
            self.llm_calls += 1
            self._exhausted = True
            return f"fail:provider_error:{exc}"
        self.llm_calls += 1
        action = self._parse(raw)
        self._turns.append((user, raw))
        if action.split(":")[0] in ("done", "fail"):
            self._exhausted = True
        return action

    def observe_error(self, obs_text: str) -> None:
        if self._turns:
            u, a = self._turns[-1]
            self._turns[-1] = (u, f"{a}\n(该动作报错: {obs_text[:120]})")

    def advance(self) -> None:
        return

    @property
    def exhausted(self) -> bool:
        return self._exhausted

    # ---- 内部 ----
    def _history_tail(self) -> str:
        if not self._turns:
            return ""
        tail = self._turns[-self.max_history:]
        lines = [f"历史决策: {a.splitlines()[0][:80]}" for _u, a in tail]
        return "\n" + "\n".join(lines)

    @staticmethod
    def _parse(raw: str) -> str:
        m = JSON_RE.search(raw)
        if not m:
            return raw.strip()[:60] or "fail"      # 非法输出 → unparsable 错误路径
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            return raw.strip()[:60]
        act = str(obj.get("action", "")).strip().lower()
        arg = str(obj.get("arg", "")).strip()
        text = str(obj.get("text", "")).strip()
        if act == "goto":
            return f"goto:{arg}"
        if act == "click":
            return f"click:{arg}"
        if act == "type":
            return f"type:{arg}|{text}"
        if act in ("extract",):
            return f"extract:{arg}"
        if act in ("done", "fail"):
            return act
        return f"{act}:{arg}".strip(":")           # 未知动词 → unparsable 错误路径
