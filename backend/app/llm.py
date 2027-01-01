"""
llm.py — Answer generation with Groq
======================================
Groq's free tier is enough for a demo: https://console.groq.com/keys
Errors are raised as LLMError with a user-friendly message and an HTTP status.
The pipeline then answers with the best-matching passages instead of failing.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from .config import RAG_PROMPT_TEMPLATE, settings

logger = logging.getLogger(__name__)


class LLMError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class AnswerGenerator(Protocol):
    @property
    def model_name(self) -> str: ...

    def generate_answer(self, question: str, context: str) -> str: ...


def _model_retired(exc: Exception) -> bool:
    """True when Groq says the model no longer exists (HTTP 400/404 with one of these codes)."""
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, dict) else {}
    return isinstance(error, dict) and error.get("code") in {"model_decommissioned", "model_not_found"}


def _model_options(model: str) -> dict[str, Any]:
    """gpt-oss models reason before they answer: keep that short and out of the reply."""
    return {"reasoning_effort": "low", "include_reasoning": False} if "gpt-oss" in model else {}


class GroqLLM:
    def __init__(self, api_key: str = settings.groq_api_key, models: list[str] | None = None, client: Any = None):
        if not api_key:
            raise LLMError("The server has no GROQ_API_KEY configured.", status_code=503)
        if client is None:
            from groq import Groq

            client = Groq(api_key=api_key)
        self.client = client
        self.models = list(models or settings.groq_models)

    @property
    def model_name(self) -> str:
        return self.models[0]

    def generate_answer(self, question: str, context: str) -> str:
        prompt = RAG_PROMPT_TEMPLATE.format(context=context, question=question)
        for model in list(self.models):
            logger.info(f"Sending prompt to {model} (context={len(context)} chars)")
            try:
                completion = self.client.chat.completions.create(
                    messages=[{"role": "user", "content": prompt}],
                    model=model,
                    temperature=settings.llm_temperature,
                    max_completion_tokens=settings.llm_max_tokens,
                    **_model_options(model),
                )
            except Exception as exc:
                logger.error(f"Groq API error: {exc}")
                if _model_retired(exc):
                    if len(self.models) > 1 and model in self.models:
                        self.models.remove(model)  # do not try it again
                    continue
                raise self._readable(exc) from exc
            answer = (completion.choices[0].message.content or "").strip()
            if not answer:
                raise LLMError("The AI service returned an empty answer.")
            return answer
        raise LLMError("The configured AI model is no longer available.", status_code=503)

    @staticmethod
    def _readable(exc: Exception) -> LLMError:
        status = getattr(exc, "status_code", None)
        if status in (401, 403):
            return LLMError("The server's Groq API key was rejected.", status_code=503)
        if status == 429:
            return LLMError("The AI service is busy (rate limit).", status_code=429)
        return LLMError("The AI service failed to answer.")
