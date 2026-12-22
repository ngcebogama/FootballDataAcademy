"""Provider abstraction over any OpenAI-compatible chat-completions endpoint.

DeepSeek is the default `SFD_AI_BASE_URL`, but OpenAI, Groq, Together, a local
vLLM or Ollama's OpenAI shim all work with the same client. When no API key is
configured the deterministic `OfflineTutorProvider` answers so the platform
remains usable without an external dependency.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import ProviderError

OFFLINE_MODE = "offline"


@dataclass
class ChatMessage:
    role: str
    content: str


@dataclass
class ChatResult:
    text: str
    model: str
    provider: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


class ChatProvider(Protocol):
    name: str
    model: str

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult: ...


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.ai_base_url.rstrip("/")
        self.api_key = settings.ai_api_key
        self.model = settings.ai_model
        self.timeout = settings.ai_timeout_seconds
        self.temperature = settings.ai_temperature
        self.max_tokens = settings.ai_max_tokens

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        payload = {
            "model": model or self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": self.max_tokens if max_tokens is None else max_tokens,
            "stream": False,
        }
        started = time.perf_counter()
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout,
            )
        except httpx.TimeoutException as exc:
            raise ProviderError("The AI provider timed out.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"The AI provider could not be reached: {exc}") from exc
        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise ProviderError(
                "The AI provider rejected the request.",
                details={"status_code": response.status_code, "body": response.text[:500]},
            )
        data = response.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("The AI provider returned an unexpected payload.") from exc
        usage = data.get("usage") or {}
        return ChatResult(
            text=text.strip(),
            model=str(data.get("model") or payload["model"]),
            provider=self.name,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=latency_ms,
            raw={"id": data.get("id")},
        )


class OfflineTutorProvider:
    """Deterministic, lesson-grounded stand-in used when no API key is set.

    It never pretends to be a language model: it restates the lesson focus,
    proposes a next step and a practice exercise, which keeps the end-to-end
    flow (context assembly, persistence, usage accounting) fully testable.
    """

    name = OFFLINE_MODE

    def __init__(self, settings: Settings) -> None:
        self.model = "offline-rules-v1"
        self.settings = settings

    def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        started = time.perf_counter()
        system = "\n".join(m.content for m in messages if m.role == "system")
        user_messages = [m.content for m in messages if m.role == "user"]
        question = user_messages[-1] if user_messages else ""
        focus = _extract_line(system, "LESSON FOCUS:") or "general football data practice"
        objective = _extract_line(system, "LESSON OBJECTIVE:") or ""
        text = self._grading_reply(question, system) if "GRADING TASK" in system else self._tutor_reply(
            question, focus, objective
        )
        prompt_tokens = sum(estimate_tokens(m.content) for m in messages)
        completion_tokens = estimate_tokens(text)
        return ChatResult(
            text=text,
            model=self.model,
            provider=self.name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=int((time.perf_counter() - started) * 1000),
            raw={"offline": True},
        )

    @staticmethod
    def _tutor_reply(question: str, focus: str, objective: str) -> str:
        asked = " ".join(question.split())[:240]
        lines = [
            "**Offline tutor mode.** No `SFD_AI_API_KEY` is configured, so this reply is generated "
            "locally from your lesson context instead of a language model.",
            "",
            f"**Lesson focus:** {focus}",
        ]
        if objective:
            lines.append(f"**Objective:** {objective}")
        if asked:
            lines.append(f"**Your question:** {asked}")
        lines += [
            "",
            "**Work through it one step at a time:**",
            "1. Name the concept in one sentence, in your own words.",
            "2. Map it to one football object you already know (player, match, event, metric).",
            "3. Write the smallest Python snippet that proves you understand it, then run it in the lab.",
            "",
            "**Practice:** open the exercise block below, attempt it in the code lab, then ask me to "
            "review your code. Set `SFD_AI_API_KEY` (DeepSeek or any OpenAI-compatible endpoint) to "
            "switch to full conversational tutoring.",
        ]
        return "\n".join(lines)

    @staticmethod
    def _grading_reply(question: str, system: str) -> str:
        max_points = _extract_line(system, "MAX POINTS:") or "1"
        try:
            ceiling = float(max_points)
        except ValueError:
            ceiling = 1.0
        proposal = round(ceiling * 0.5, 2)
        feedback = (
            "Offline grading proposal: compare the answer against the rubric criteria in the "
            "lesson context and confirm whether it states the concept, the football example and "
            "the reasoning steps."
        )
        return json.dumps({"awarded_points": proposal, "feedback": feedback})


def _extract_line(system: str, marker: str) -> str:
    for line in system.splitlines():
        if line.strip().startswith(marker):
            return line.split(marker, 1)[1].strip()
    return ""


_PROVIDERS: dict[tuple, ChatProvider] = {}


def get_provider(settings: Settings | None = None) -> ChatProvider:
    settings = settings or get_settings()
    key = (
        settings.ai_base_url,
        settings.ai_api_key,
        settings.ai_model,
        settings.ai_timeout_seconds,
        settings.ai_max_tokens,
    )
    if key not in _PROVIDERS:
        if settings.ai_api_key.strip():
            _PROVIDERS[key] = OpenAICompatibleProvider(settings)
        else:
            _PROVIDERS[key] = OfflineTutorProvider(settings)
    return _PROVIDERS[key]


def clear_provider_cache() -> None:
    """Test hook."""
    _PROVIDERS.clear()

