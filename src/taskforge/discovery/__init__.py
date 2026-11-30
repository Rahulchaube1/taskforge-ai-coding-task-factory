"""Feature discovery and pluggable LLM backend."""

from .catalog import discover_features
from .llm_backend import LLMBackend, get_backend

__all__ = ["discover_features", "LLMBackend", "get_backend"]
