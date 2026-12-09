"""Thin wrapper around the Anthropic SDK: configuration, one structured call, errors.

Configuration (environment variables):
    ANTHROPIC_API_KEY      required to enable AI features
    RESYNC_AI_DISABLED=1   turn AI off even when a key is present
    RESYNC_AI_MODEL        default claude-opus-5-5
    RESYNC_AI_EFFORT       default medium (low | medium | high)

Nothing here logs prompts, PDFs or responses.
"""

from __future__ import annotations

import logging
import os
from typing import TypeVar

from pydantic import BaseModel, ValidationError

log = logging.getLogger("resync.ai")

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

T = TypeVar("T", bound=BaseModel)


class AIError(Exception):
    """A user-facing AI problem (not configured, refused, rate limited, ...)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def model_name() -> str:
    return os.environ.get("RESYNC_AI_MODEL", DEFAULT_MODEL)


def effort() -> str:
    value = os.environ.get("RESYNC_AI_EFFORT", "medium")
    return value if value in {"low", "medium", "high", "xhigh", "max"} else "medium"


def ai_available() -> bool:
    if os.environ.get("RESYNC_AI_DISABLED") == "1":
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


_client = None


def _get_client():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic(max_retries=3, timeout=600.0)
    return _client


def call_structured(
    *,
    system: str,
    content: list[dict],
    schema: type[T],
    max_tokens: int = 32000,
) -> T:
    """One streamed Messages call constrained to `schema`; returns the validated object.

    Raises AIError for every failure so the API layer can show a clear message.
    Tests replace this function with a fake.
    """
    if not ai_available():
        raise AIError("ai_not_configured", "AI reading is not configured on this server (no ANTHROPIC_API_KEY).")

    import anthropic

    try:
        with _get_client().beta.messages.stream(
            model=model_name(),
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
            output_format=schema,
            output_config={"effort": effort()},
            # Re-run on a fallback model if a safety classifier declines the request.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        ) as stream:
            message = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise AIError("ai_auth", "The AI service rejected the API key. Check ANTHROPIC_API_KEY on the server.")
    except anthropic.PermissionDeniedError:
        raise AIError("ai_permission", "The API key is not allowed to use the configured model.")
    except anthropic.RateLimitError:
        raise AIError("ai_rate_limited", "The AI service is rate limiting requests. Wait a minute and try again.")
    except anthropic.BadRequestError as exc:
        log.warning("AI bad request (request id %s)", getattr(exc, "request_id", None))
        raise AIError("ai_bad_request", "The AI service could not process this document (it may be too large).")
    except anthropic.APIStatusError as exc:
        log.warning("AI status error %s", exc.status_code)
        raise AIError("ai_unavailable", "The AI service returned an error. Please try again.")
    except anthropic.APIConnectionError:
        raise AIError("ai_unreachable", "Could not reach the AI service. Check the server's internet connection.")

    if message.stop_reason == "refusal":
        raise AIError("ai_refused", "The AI service declined to process this document.")
    if message.stop_reason == "max_tokens":
        raise AIError("ai_too_long", "The AI response was cut off because the document section was too long.")

    text = "".join(block.text for block in message.content if block.type == "text")
    try:
        return schema.model_validate_json(text)
    except ValidationError:
        log.warning("AI output failed schema validation")
        raise AIError("ai_bad_output", "The AI service returned data in an unexpected format. Please try again.")
