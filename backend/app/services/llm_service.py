"""Isolated Google Gemini LLM provider service using google-genai SDK (Stage 8)."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Load backend/.env safely if present (never log secret values).
_BACKEND_ENV = Path(__file__).resolve().parent.parent.parent / ".env"
if _BACKEND_ENV.exists():
    load_dotenv(dotenv_path=_BACKEND_ENV)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_OUTPUT_TOKENS = 1024


class LLMConfig(BaseModel):
    """Environment-driven configuration for the Gemini LLM service."""

    api_key: str | None = Field(default=None, repr=False)
    model_name: str = Field(default=DEFAULT_GEMINI_MODEL)
    temperature: float = Field(default=DEFAULT_TEMPERATURE, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=DEFAULT_MAX_OUTPUT_TOKENS, gt=0)

    @classmethod
    def from_env(cls) -> "LLMConfig":
        raw_key = os.getenv("GEMINI_API_KEY", "").strip()
        api_key = raw_key if raw_key and raw_key != "your_api_key_here" else None
        model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        temperature = float(os.getenv("LLM_TEMPERATURE", str(DEFAULT_TEMPERATURE)))
        max_tokens = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", str(DEFAULT_MAX_OUTPUT_TOKENS)))
        return cls(
            api_key=api_key,
            model_name=model_name,
            temperature=temperature,
            max_output_tokens=max_tokens,
        )


def handle_llm_error(error: Exception) -> dict[str, Any]:
    """Classify and sanitize LLM errors without leaking API keys or internals."""
    raw_msg = str(error)
    lower = raw_msg.lower()

    if "api key" in lower or "credential" in lower or "unauthorized" in lower or "401" in lower:
        category = "authentication_error"
        message = "LLM authentication failed. Verify GEMINI_API_KEY in backend/.env."
    elif "rate limit" in lower or "quota" in lower or "429" in lower or "resource exhausted" in lower:
        category = "rate_limit_error"
        message = "LLM rate limit or quota exceeded. Please try again shortly."
    elif "timeout" in lower or "timed out" in lower or "deadline" in lower:
        category = "timeout_error"
        message = "The LLM request timed out. Please try again."
    else:
        category = "provider_error"
        message = "The LLM service encountered an error while generating a response."

    logger.error("LLM error [%s]: %s", category, message)
    return {"status": "llm_error", "error_type": category, "message": message}


def initialize_llm(config: LLMConfig | None = None) -> tuple[Any, LLMConfig]:
    """Initialize a Google Gen AI client using configured environment variables."""
    cfg = config or LLMConfig.from_env()
    if not cfg.api_key:
        raise ValueError(
            "GEMINI_API_KEY is missing or still set to a placeholder. "
            "Configure it in backend/.env before making live LLM calls."
        )

    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError(
            "google-genai SDK is not installed. Run: pip install google-genai"
        ) from exc

    client = genai.Client(api_key=cfg.api_key)
    logger.info("Initialized Google Gen AI client for model '%s'.", cfg.model_name)
    return client, cfg


def validate_llm_response(response: Any) -> str:
    """Validate and extract non-empty generated text from a Gemini response object."""
    if response is None:
        raise ValueError("LLM returned an empty response object.")

    text: str | None = None
    if isinstance(response, str):
        text = response
    elif hasattr(response, "text") and isinstance(response.text, str):
        text = response.text

    if text is None or not text.strip():
        raise ValueError("LLM returned no usable text content.")
    return text.strip()


def generate_response(
    prompt: str,
    system_instruction: str | None = None,
    client: Any | None = None,
    config: LLMConfig | None = None,
) -> dict[str, Any]:
    """Call Gemini to generate a response and return a predictable result dict."""
    try:
        if client is None:
            active_client, active_cfg = initialize_llm(config)
        else:
            active_client = client
            active_cfg = config or LLMConfig.from_env()

        from google.genai import types

        gen_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=active_cfg.temperature,
            max_output_tokens=active_cfg.max_output_tokens,
        )
        raw_response = active_client.models.generate_content(
            model=active_cfg.model_name,
            contents=prompt,
            config=gen_config,
        )
        answer_text = validate_llm_response(raw_response)
        return {
            "status": "success",
            "text": answer_text,
            "model": active_cfg.model_name,
        }
    except ValueError as exc:
        if "GEMINI_API_KEY" in str(exc):
            return {
                "status": "llm_error",
                "error_type": "missing_credentials",
                "message": str(exc),
            }
        return {
            "status": "llm_error",
            "error_type": "invalid_response",
            "message": str(exc),
        }
    except Exception as exc:
        return handle_llm_error(exc)
