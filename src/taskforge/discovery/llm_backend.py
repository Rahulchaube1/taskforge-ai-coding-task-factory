"""Pluggable LLM provider with deterministic AST-guided fallback.

Supports live LLM synthesis via LiteLLM / OpenAI-compatible endpoints when
TASKFORGE_LLM_MODEL and an API key are configured, while defaulting to a
reproducible AST-grounded deterministic backend for zero-flakiness CI &
judge execution in isolated Docker environments.
"""

from __future__ import annotations

import os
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


@dataclass
class LLMBackend:
    mode: str = "ast-deterministic"
    model: str | None = None

    @property
    def is_live_llm(self) -> bool:
        return self.mode == "litellm" and bool(self.model)

    def complete(self, system_prompt: str, user_prompt: str) -> str | None:
        """Invoke a configured LLM if live mode is active; otherwise return None."""
        if not self.is_live_llm or not self.model:
            return None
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
        except Exception:
            return None


def get_backend(preferred_mode: str = "auto") -> LLMBackend:
    """Resolve the active synthesis backend from CLI preference and environment."""
    env_model = os.environ.get("TASKFORGE_LLM_MODEL")
    has_key = any(
        os.environ.get(k)
        for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY")
    )
    if preferred_mode == "litellm" or (
        preferred_mode == "auto" and env_model and has_key
    ):
        return LLMBackend(mode="litellm", model=env_model or "gpt-4o-mini")
    return LLMBackend(mode="ast-deterministic", model=None)
