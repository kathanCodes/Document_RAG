"""
llm.py — Answer generation with Groq (Llama 3)
================================================
Groq's free tier is enough for a demo: https://console.groq.com/keys
Errors are raised as LLMError with a user-friendly message and an HTTP status,
instead of being returned as if they were answers.
"""

from __future__ import annotations

import logging
from typing import Protocol

from .config import RAG_PROMPT_TEMPLATE, settings

logger = logging.getLogger(__name__)


class LLMError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class AnswerGenerator(Protocol):
    model_name: str

    def generate_answer(self, question: str, context: str) -> str: ...


class GroqLLM:
    def __init__(self, api_key: str = settings.groq_api_key, model_name: str = settings.groq_model):
        if not api_key:
            raise LLMError("The server has no GROQ_API_KEY configured.", status_code=503)
        from groq import Groq

        self.client = Groq(api_key=api_key)
        self.model_name = model_name

    def generate_answer(self, question: str, context: str) -> str:
        prompt = RAG_PROMPT_TEMPLATE.format(context=context, question=question)
        logger.info(f"Sending prompt to {self.model_name} (context={len(context)} chars)")
        try:
            completion = self.client.chat.completions.create(
                messages=[{"role": "user", "content": prompt}],
                model=self.model_name,
                temperature=settings.llm_temperature,
                max_tokens=settings.llm_max_tokens,
            )
        except Exception as exc:
            message = str(exc).lower()
            logger.error(f"Groq API error: {exc}")
            if "authentication" in message or "401" in message or "invalid api key" in message:
                raise LLMError("The server's Groq API key was rejected.", status_code=503) from exc
            if "rate limit" in message or "429" in message:
                raise LLMError("The AI service is busy (rate limit). Try again in a minute.", 429) from exc
            raise LLMError("The AI service failed to answer. Please try again.") from exc
        return (completion.choices[0].message.content or "").strip()
