"""LLM access for the three roles in ADR 0003: one OpenAI-compatible client, a disk cache and
free-tier limits."""

from mcpgw.llm.client import DailyLimitReached, LLMError, OpenAICompatClient, client_for_role
from mcpgw.llm.limits import RateLimiter

__all__ = ["DailyLimitReached", "LLMError", "OpenAICompatClient", "RateLimiter", "client_for_role"]
