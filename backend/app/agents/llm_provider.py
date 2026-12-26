"""Configurable LLM provider supporting Google Gemini API and OpenAI-compatible endpoints."""

from __future__ import annotations

import logging
from typing import AsyncIterator, Optional

import httpx
from fastapi import HTTPException

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Retry transient upstream server errors, not invalid API keys or quota errors.
_RETRYABLE_STATUS_CODES = (500, 502, 503, 504, 529)
_FALLBACK_STATUS_CODES = (*_RETRYABLE_STATUS_CODES, 404)


def _gemini_http_error(exc) -> HTTPException:
    """Translate upstream API failures without exposing keys or raw provider errors."""
    code = getattr(exc, "code", None)
    if code in _RETRYABLE_STATUS_CODES:
        return HTTPException(
            status_code=503,
            detail="Gemini is temporarily unavailable due to high demand or a server error. Please try again shortly.",
        )
    if code == 429:
        return HTTPException(
            status_code=429,
            detail="Gemini rate limit or API quota reached. Check your API usage and try again later.",
        )
    if code == 404:
        return HTTPException(
            status_code=502,
            detail="The configured Gemini model is unavailable. Check the model name and access in Settings.",
        )
    if code in (401, 403):
        return HTTPException(
            status_code=502,
            detail="Gemini authentication or permission error. Check the configured API key and model access.",
        )
    return HTTPException(
        status_code=502,
        detail="Gemini could not complete this request. Check the backend logs and provider configuration.",
    )


class LLMClient:
    """Thin abstraction over configured LLM provider; never fabricates responses if unconfigured."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def provider(self) -> str:
        return self.settings.llm_provider.lower().strip()

    @property
    def model(self) -> str:
        if self.provider == "gemini":
            return self.settings.gemini_model
        if self.provider == "openai_compatible":
            return self.settings.openai_model
        return "none"

    @property
    def is_configured(self) -> bool:
        return self.settings.llm_configured

    def _gemini_models(self) -> list[str]:
        primary = self.settings.gemini_model.strip()
        fallback = self.settings.gemini_fallback_model.strip()
        # Avoid duplicate requests when both names refer to the same model.
        if fallback and fallback.removeprefix("models/") != primary.removeprefix("models/"):
            return [primary, fallback]
        return [primary]

    def _create_gemini_client(self):
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore

        # Let the SDK perform the retries instead of nesting another retry loop.
        return genai.Client(
            api_key=self.settings.gemini_api_key.strip(),
            http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(
                    attempts=self.settings.gemini_retry_attempts,
                    initial_delay=1.0,
                    exp_base=2.0,
                    max_delay=8.0,
                    jitter=1.0,
                    http_status_codes=list(_RETRYABLE_STATUS_CODES),
                ),
            ),
        )

    def generate_json_or_text(self, system_prompt: str, user_prompt: str, json_mode: bool = False) -> Optional[str]:
        if not self.is_configured:
            return None

        if self.provider == "gemini":
            from google.genai import errors, types  # type: ignore

            cfg = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.15,
                max_output_tokens=2048,
                response_mime_type="application/json" if json_mode else "text/plain",
            )
            models = self._gemini_models()
            with self._create_gemini_client() as client:
                for index, model_name in enumerate(models):
                    try:
                        resp = client.models.generate_content(
                            model=model_name,
                            contents=user_prompt,
                            config=cfg,
                        )
                        return (resp.text or "").strip()
                    except errors.APIError as exc:
                        code = getattr(exc, "code", None)
                        logger.warning("Gemini generation failed (HTTP %s).", code)
                        if code in _FALLBACK_STATUS_CODES and index + 1 < len(models):
                            logger.warning("Trying the configured fallback Gemini model.")
                            continue
                        raise _gemini_http_error(exc) from None

        if self.provider == "openai_compatible":
            url = self.settings.openai_base_url.rstrip("/") + "/chat/completions"
            headers = {
                "Authorization": f"Bearer {self.settings.openai_api_key.strip()}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": self.settings.openai_model,
                "temperature": 0.15,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            with httpx.Client(timeout=60.0) as client:
                r = client.post(url, headers=headers, json=payload)
                r.raise_for_status()
                data = r.json()
                return (data["choices"][0]["message"]["content"] or "").strip()

        return None

    async def stream_text(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        """Yield text chunks from the configured LLM provider."""
        if not self.is_configured:
            return

        if self.provider == "gemini":
            from google.genai import errors, types  # type: ignore

            cfg = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.15,
                max_output_tokens=2048,
            )
            models = self._gemini_models()
            with self._create_gemini_client() as client:
                for index, model_name in enumerate(models):
                    emitted_text = False
                    try:
                        stream = client.models.generate_content_stream(
                            model=model_name,
                            contents=user_prompt,
                            config=cfg,
                        )
                        for chunk in stream:
                            txt = getattr(chunk, "text", None)
                            if txt:
                                emitted_text = True
                                yield txt
                        return
                    except errors.APIError as exc:
                        code = getattr(exc, "code", None)
                        logger.warning("Gemini stream failed (HTTP %s).", code)
                        # Never replay or switch models after text has been delivered.
                        if not emitted_text and code in _FALLBACK_STATUS_CODES and index + 1 < len(models):
                            logger.warning("Trying the configured fallback Gemini model.")
                            continue
                        # The SSE route must handle failures after streaming begins.
                        raise _gemini_http_error(exc) from None
            return

        # Fallback: single response for OpenAI-compatible
        txt = self.generate_json_or_text(system_prompt, user_prompt, json_mode=False)
        if txt:
            yield txt


def get_llm_client() -> LLMClient:
    return LLMClient()
