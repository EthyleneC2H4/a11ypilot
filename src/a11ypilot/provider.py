"""OpenAI-compatible 免费端点 provider 层（Phase B）。

硬约束（ROADMAP §2.1）：禁止付费 API——默认指向 NVIDIA 托管 Nemotron 免费端点；
key 只从环境变量读取，任何代码路径不得硬编码。实现刻意只用 stdlib urllib：
零新增第三方依赖，供应链面最小；限流退避以 seed 参数确定性化（AGENTS.md #5），
同 prompt 的响应可落盘缓存（实验可复现、免重复消耗免费额度）。
"""

from __future__ import annotations

import hashlib
import json
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "nvidia/llama-3.1-nemotron-70b-instruct"


class ProviderError(RuntimeError):
    pass


@dataclass
class ProviderStats:
    calls: int = 0            # 实际发出的 HTTP 请求次数（缓存命中不计）
    cache_hits: int = 0
    retries: int = 0
    errors: list[str] = field(default_factory=list)


class OpenAICompatProvider:
    """最小 chat/completions 客户端：重试退避 + 磁盘缓存 + 调用埋点。"""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        api_key: str = "",
        model: str = DEFAULT_MODEL,
        timeout_s: int = 60,
        max_retries: int = 4,
        backoff_base_s: float = 1.0,
        seed: int = 20260825,
        cache_path: str | Path | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self._rng = random.Random(seed)
        self.stats = ProviderStats()
        self.cache_path = Path(cache_path) if cache_path else None
        self._cache: dict[str, str] = {}
        if self.cache_path and self.cache_path.exists():
            self._cache = json.loads(self.cache_path.read_text())

    # ---- 响应缓存 ----
    def _cache_key(self, system: str, user: str, temperature: float, max_tokens: int) -> str:
        blob = json.dumps(
            [self.model, system, user, temperature, max_tokens], ensure_ascii=False
        )
        return hashlib.sha256(blob.encode()).hexdigest()

    def _cache_save(self) -> None:
        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(
                json.dumps(self._cache, ensure_ascii=False, indent=0)
            )

    # ---- 主入口 ----
    def complete(
        self, system: str, user: str, temperature: float = 0.0, max_tokens: int = 512
    ) -> str:
        key = self._cache_key(system, user, temperature, max_tokens)
        if key in self._cache:
            self.stats.cache_hits += 1
            return self._cache[key]

        payload = json.dumps({
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "seed": 0,
        }).encode()

        last_err = ""
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                f"{self.base_url}/chat/completions",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.api_key}",
                    # 部分网关（如 OpenCode Zen）的 WAF 拦截默认 Python-urllib UA
                    # （403 Forbidden）；显式声明客户端身份
                    "User-Agent": "a11ypilot/0.1 (stdlib-urllib)",
                },
                method="POST",
            )
            try:
                self.stats.calls += 1
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    body = json.loads(resp.read())
                text = body["choices"][0]["message"]["content"] or ""
                self._cache[key] = text
                self._cache_save()
                return text
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError,
                    KeyError, IndexError, json.JSONDecodeError) as exc:
                last_err = repr(exc)
                self.stats.retries += 1
                if attempt < self.max_retries:
                    time.sleep(self.backoff_base_s * (2 ** attempt) * self._rng.uniform(0.5, 1.5))
        self.stats.errors.append(last_err)
        raise ProviderError(f"LLM endpoint failed after retries: {last_err}")


class FakeProvider:
    """离线确定性 provider：按规则表回放响应（测试专用，零网络）。"""

    def __init__(self, replies: list[str] | None = None,
                 rule=None) -> None:
        self.replies = list(replies or [])
        self.rule = rule                      # Callable[[system,user], str]
        self.seen: list[tuple[str, str]] = []
        self.stats = ProviderStats()

    def complete(self, system: str, user: str, temperature: float = 0.0,
                 max_tokens: int = 512) -> str:
        self.seen.append((system, user))
        if self.rule is not None:
            return self.rule(system, user)
        return self.replies.pop(0) if self.replies else "done"


def provider_from_env(environ: dict[str, str] | None = None) -> OpenAICompatProvider:
    """从环境变量装配：A11YPILOT_BASE_URL / A11YPILOT_MODEL /
    A11YPILOT_API_KEY（兼容 NVIDIA_API_KEY）。缺 key 时抛 ProviderError。

    响应磁盘缓存默认开启（ROADMAP §8.2 承诺）：路径 ~/.cache/a11ypilot/llm-cache.json，
    可用 A11YPILOT_CACHE_PATH 覆盖——同 prompt 重跑不重复消耗免费额度。
    """
    import os
    from pathlib import Path

    env = environ if environ is not None else os.environ
    key = env.get("A11YPILOT_API_KEY") or env.get("NVIDIA_API_KEY") or ""
    if not key:
        raise ProviderError(
            "缺少 API key：请设置 A11YPILOT_API_KEY（或 NVIDIA_API_KEY）。"
            "免费端点申请见 build.nvidia.com；本仓库禁止付费 API。"
        )
    cache = env.get("A11YPILOT_CACHE_PATH") or str(
        Path.home() / ".cache" / "a11ypilot" / "llm-cache.json"
    )
    return OpenAICompatProvider(
        base_url=env.get("A11YPILOT_BASE_URL", DEFAULT_BASE_URL),
        api_key=key,
        model=env.get("A11YPILOT_MODEL", DEFAULT_MODEL),
        cache_path=cache,
    )
