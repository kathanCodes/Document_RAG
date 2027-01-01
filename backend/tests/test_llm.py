"""GroqLLM against a fake client: no network, no key."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.llm import GroqLLM, LLMError


class GroqError(Exception):
    def __init__(self, status_code: int, code: str = ""):
        super().__init__(f"{status_code} {code}")
        self.status_code = status_code
        self.body = {"error": {"message": "…", "code": code}}


class FakeGroq:
    """Replies per model: a string is the answer, an exception is raised."""

    def __init__(self, replies: dict):
        self.replies = replies
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies[kwargs["model"]]
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])


def make(replies: dict) -> tuple[GroqLLM, FakeGroq]:
    client = FakeGroq(replies)
    return GroqLLM(api_key="test", models=list(replies), client=client), client


@pytest.mark.parametrize("error", [GroqError(400, "model_decommissioned"), GroqError(404, "model_not_found")])
def test_a_retired_model_is_replaced_by_the_next_one(error):
    llm, client = make({"old-model": error, "openai/gpt-oss-20b": " Yes. "})
    assert llm.generate_answer("Q?", "context") == "Yes."
    assert llm.model_name == "openai/gpt-oss-20b"
    llm.generate_answer("Q?", "context")
    assert [c["model"] for c in client.calls] == ["old-model", "openai/gpt-oss-20b", "openai/gpt-oss-20b"]


def test_reasoning_is_kept_out_of_gpt_oss_answers_only():
    llm, client = make({"openai/gpt-oss-20b": "A"})
    llm.generate_answer("Q?", "context")
    assert client.calls[0]["include_reasoning"] is False
    llm, client = make({"other-model": "A"})
    llm.generate_answer("Q?", "context")
    assert "include_reasoning" not in client.calls[0]


@pytest.mark.parametrize(
    ("reply", "status", "message"),
    [
        (GroqError(401, "invalid_api_key"), 503, "rejected"),
        (GroqError(429, "rate_limit_exceeded"), 429, "busy"),
        (GroqError(500), 502, "failed"),
        (GroqError(400, "model_decommissioned"), 503, "no longer available"),
        ("", 502, "empty"),
    ],
)
def test_failures_become_readable_errors(reply, status, message):
    llm, _ = make({"only-model": reply})
    with pytest.raises(LLMError, match=message) as info:
        llm.generate_answer("Q?", "context")
    assert info.value.status_code == status


def test_a_key_is_required():
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        GroqLLM(api_key="")
