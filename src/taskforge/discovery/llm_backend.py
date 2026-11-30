"""Pluggable multi-provider LLM backend with zero-dependency native HTTP adapters.

Supports live LLM synthesis via:
  1. Native OpenAI Chat Completions API (OPENAI_API_KEY)
  2. Native Anthropic Messages API (ANTHROPIC_API_KEY)
  3. Native Google Gemini GenerateContent API (GEMINI_API_KEY)
  4. Optional LiteLLM proxy/router when installed

Defaults cleanly to the reproducible AST-grounded deterministic backend when no
external API key is set, ensuring zero-flakiness judge execution in isolated Docker.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass


DISCOVERY_SYSTEM_PROMPT = """\
You are the Feature Discovery Agent in TaskForge AI. Given a repository AST profile,
dependency graph, extension points, and import-guard constraints, propose realistic,
non-trivial feature-development tasks that do NOT already exist upstream. Each task
must target a distinct subsystem and enforce meaningful behavioral rules.
"""

DEVELOPER_SYSTEM_PROMPT = """\
You are the Developer Implementation Agent in TaskForge AI. Given a black-box feature
specification and the target repository files at base_commit, implement a minimal,
idiomatic, backward-compatible reference patch that preserves all repository constraints
(including lazy stdlib imports and existing public API semantics).
"""

TEST_GEN_SYSTEM_PROMPT = """\
You are the Independent Test Generation Agent in TaskForge AI. You ONLY see the black-box
instruction.md specification and public repository interfaces — NEVER the reference patch.
Generate comprehensive pytest unit tests, integration tests, and Hypothesis property-based
tests that thoroughly exercise every requirement, edge case, and error path.
"""


def _http_post_json(url: str, headers: dict[str, str], body: dict, timeout: int = 90) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


@dataclass
class LLMBackend:
    mode: str = "ast-deterministic"
    model: str | None = None

    @property
    def is_live_llm(self) -> bool:
        return self.mode == "litellm" and bool(self.model)

    def complete(self, system_prompt: str, user_prompt: str) -> str | None:
        """Invoke a configured LLM via LiteLLM or zero-dependency native REST API."""
        if not self.is_live_llm or not self.model:
            return None

        # 1. Try LiteLLM if installed
        try:
            import litellm  # type: ignore[import-untyped]

            resp = litellm.completion(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
            )
            return resp.choices[0].message.content  # type: ignore[no-any-return]
        except ImportError:
            pass

        # 2. Native zero-dependency REST fallback (OpenAI / Anthropic / Gemini)
        model_lower = self.model.lower()
        if os.environ.get("ANTHROPIC_API_KEY") and (
            "claude" in model_lower or not os.environ.get("OPENAI_API_KEY")
        ):
            data = _http_post_json(
                "https://api.anthropic.com/v1/messages",
                {
                    "x-api-key": os.environ["ANTHROPIC_API_KEY"],
                    "anthropic-version": "2023-06-01",
                },
                {
                    "model": self.model.removeprefix("anthropic/"),
                    "max_tokens": 4096,
                    "temperature": 0.2,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
            )
            blocks = data.get("content") or []
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")

        if os.environ.get("GEMINI_API_KEY") and (
            "gemini" in model_lower or not os.environ.get("OPENAI_API_KEY")
        ):
            gem_model = self.model.removeprefix("gemini/")
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{gem_model}:generateContent?key={os.environ['GEMINI_API_KEY']}"
            )
            data = _http_post_json(
                url,
                {},
                {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": 0.2},
                },
            )
            cands = data.get("candidates") or []
            if cands:
                parts = cands[0].get("content", {}).get("parts", [])
                return "".join(p.get("text", "") for p in parts)
            return None

        if os.environ.get("OPENAI_API_KEY"):
            base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            data = _http_post_json(
                f"{base_url}/chat/completions",
                {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
                {
                    "model": self.model.removeprefix("openai/"),
                    "temperature": 0.2,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            choices = data.get("choices") or []
            if choices:
                return choices[0].get("message", {}).get("content")
            return None

        raise RuntimeError(
            "Live LLM mode requested (--backend litellm) but no API key found. "
            "Set OPENAI_API_KEY, ANTHROPIC_API_KEY, or GEMINI_API_KEY."
        )


def get_backend(preferred_mode: str = "auto") -> LLMBackend:
    """Resolve the active synthesis backend from CLI preference and environment."""
    env_model = os.environ.get("TASKFORGE_LLM_MODEL")
    has_openai = bool(os.environ.get("OPENAI_API_KEY"))
    has_anthropic = bool(os.environ.get("ANTHROPIC_API_KEY"))
    has_gemini = bool(os.environ.get("GEMINI_API_KEY"))
    has_key = has_openai or has_anthropic or has_gemini

    if preferred_mode == "litellm" or (
        preferred_mode == "auto" and env_model and has_key
    ):
        default_model = (
            env_model
            or ("claude-3-7-sonnet-latest" if has_anthropic else None)
            or ("gemini-2.5-pro" if has_gemini else None)
            or "gpt-4o"
        )
        return LLMBackend(mode="litellm", model=default_model)
    return LLMBackend(mode="ast-deterministic", model=None)
