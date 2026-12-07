"""Provider-reported cached input tokens, or None if unmeasured."""
from typing import Any


def provider_cached_tokens(usage: dict[str, Any]) -> int | None:
    details = usage.get("prompt_tokens_details")
    details = details if isinstance(details, dict) else {}
    for value in (usage.get("prompt_cache_hit_tokens"), details.get("cached_tokens"), usage.get("cached_tokens")):
        if type(value) is int and value >= 0:
            total = usage.get("prompt_tokens")
            return None if type(total) is int and value > total else value
    return None
