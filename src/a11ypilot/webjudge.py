"""WebJudge 评分管线骨架（Online-Mind2Web 思想：步骤级 LLM 裁判比旧自动指标可信）。

MVP 提供：裁判 prompt 模板 + 确定性 MockJudge（离线测试/演示用）。
真模型接入位：RealJudge 走 OpenAI-compatible 免费节点（NVIDIA 托管 Nemotron 端点），
实现模式复用 agent-lens 的 provider 协议——本仓库不重复实现，W2 接入。
"""

from __future__ import annotations

import hashlib

JUDGE_SYSTEM = """你是网页 Agent 轨迹裁判。给定任务目标与逐步操作记录，
判断最终页面状态是否真正完成了目标。只回答一行：
YES —— 目标达成 / NO —— 未达成 / UNCLEAR —— 证据不足。再给一句理由。"""


def build_judge_prompt(goal: str, steps: list[str], final_page_text: str) -> str:
    step_lines = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
    return (
        f"参考评分规则: 完成判定只看最终页面证据，不看 agent 自述。\n"
        f"任务目标: {goal}\n\n操作步骤:\n{step_lines}\n\n"
        f"最终页面:\n{final_page_text[:1200]}\n\nAgent 输出: (见最终页面)\n判定:"
    )


class MockWebJudge:
    """确定性裁判：最终页含 order id 且步骤含 Place order → YES。

    词表法与 agent-lens 的 MockProvider 同族——可复现、零成本、语义可解释。
    """

    def __init__(self, success_markers: tuple[str, ...] = ("order id:",)) -> None:
        self.success_markers = success_markers
        self._vocab = sorted(
            {"place order", "checkout", "confirmed", "add to cart"}
        )  # sha256 词表占位：保证接口与真 judge 对齐（当前未用到）

    def judge(self, prompt: str) -> str:
        final = prompt.split("最终页面:")[-1]
        steps = prompt.split("操作步骤:")[-1].split("最终页面:")[0]
        has_marker = any(m in final for m in self.success_markers)
        acted = any(v in steps.lower() for v in ("place order",))
        if has_marker and acted:
            return "YES — 最终页面出现订单号且执行过下单动作"
        if has_marker:
            return f"UNCLEAR — 页面有订单痕迹但未见下单动作 [{self._fingerprint(prompt)}]"
        return "NO — 最终页面无完成标记"

    @staticmethod
    def _fingerprint(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()[:8]


class RealWebJudge:
    """真模型裁判（Phase B 接入）：免费端点 + 判定解析 + UNCLEAR 处理规则。

    UNCLEAR 规则（诚实口径）：严格成功率口径下 UNCLEAR ≠ 成功，但单独计数
    unclear——与 YES/NO 并列报告，避免把证据不足硬算成失败。
    """

    def __init__(self, provider) -> None:
        self.provider = provider
        self.llm_calls = 0

    def judge(self, prompt: str) -> str:
        self.llm_calls += 1
        try:
            raw = self.provider.complete(JUDGE_SYSTEM, prompt, temperature=0.0,
                                         max_tokens=64)
        except Exception as exc:
            return f"UNCLEAR — judge endpoint error: {exc}"
        return self.parse_verdict(raw)

    @staticmethod
    def parse_verdict(raw: str) -> str:
        """从补全中提取判定；找不到合法判定词 → UNCLEAR（不猜测）。"""
        head = raw.strip().upper()
        for verdict in ("YES", "NO", "UNCLEAR"):
            if head.startswith(verdict):
                reason = raw.strip()[len(verdict):].lstrip(" ——-—:：")
                return f"{verdict} — {reason[:120]}" if reason else verdict
        return f"UNCLEAR — 无法解析判定: {raw.strip()[:80]}"
