"""
gemini_client.py — Unified async Gemini client helpers.

Provides:
    - gemini_call()       : Single streaming call → full response string
    - load_prompt()       : Load prompt template from /prompts directory
"""

import asyncio
import logging
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import types

from config import PROMPTS_DIR
from utils.cost_tracker import get_tracker

log = logging.getLogger("gemini_client")

_RETRY_DELAY = 5  # seconds
_MAX_RETRIES = 2


class RateLimitError(RuntimeError):
    """Raised when Gemini returns a 429 / quota-exceeded response."""
    pass


def _is_rate_limit(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(k in msg for k in ("429", "quota", "rate limit", "resource_exhausted", "too many requests"))


def load_prompt(filename: str) -> str:
    """Load a prompt template from the /prompts directory by filename."""
    path = PROMPTS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8")


def _build_config(
    thinking_level: str = "MEDIUM",
    use_url_context: bool = False,
) -> types.GenerateContentConfig:
    """Build GenerateContentConfig with optional url_context tool."""
    tools = []
    if use_url_context:
        tools.append(types.Tool(url_context=types.UrlContext()))

    return types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
        tools=tools if tools else None,
    )


def gemini_call_sync(
    prompt: str,
    api_key: str,
    model: str,
    thinking_level: str = "MEDIUM",
    use_url_context: bool = False,
    phase_label: str = "unknown",
) -> str:
    """
    Synchronous streaming Gemini call. Returns full concatenated response.
    Used by company_profiler (sync context).
    """
    client = genai.Client(api_key=api_key)
    config = _build_config(thinking_level=thinking_level, use_url_context=use_url_context)

    contents = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt)],
        )
    ]

    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            full_response = ""
            for chunk in client.models.generate_content_stream(
                model=model,
                contents=contents,
                config=config,
            ):
                if chunk.text:
                    full_response += chunk.text
            get_tracker().add_gemini_call(
                phase=phase_label,
                model=model,
                input_text=prompt,
                output_text=full_response,
                thinking_level=thinking_level,
                use_url_context=use_url_context,
            )
            return full_response
        except Exception as exc:
            if _is_rate_limit(exc):
                log.error(f"[gemini_call_sync] Rate-limit/quota alcanzado: {exc}")
                raise RateLimitError(f"Gemini rate-limit: {exc}") from exc
            log.warning(f"[gemini_call_sync] attempt {attempt}/{_MAX_RETRIES} failed: {exc}")
            if attempt < _MAX_RETRIES:
                import time
                time.sleep(_RETRY_DELAY * attempt)
            else:
                raise exc

    return ""


async def gemini_call(
    prompt: str,
    api_key: str,
    model: str,
    thinking_level: str = "MEDIUM",
    use_url_context: bool = False,
    phase_label: str = "unknown",
) -> str:
    """
    Async wrapper around gemini_call_sync using run_in_executor.
    Used by async phases (3, 6, 6b, 7, 9, 10).
    """
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None,
        lambda: gemini_call_sync(
            prompt=prompt,
            api_key=api_key,
            model=model,
            thinking_level=thinking_level,
            use_url_context=use_url_context,
            phase_label=phase_label,
        ),
    )
