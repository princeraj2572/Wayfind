from contextlib import contextmanager
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app.search.answer import AnswerUnavailable, build_prompt, cited_indices, generate_answer, stream_answer

CHUNKS = [
    {"id": 10, "title": "Refunds", "text": "Refund within 30 days.", "updated_at": "2026-01-05"},
    {"id": 11, "title": "SLA", "text": "99.9 percent uptime.", "updated_at": "2026-01-05"},
]


def test_prompt_numbers_sources_and_includes_question():
    p = build_prompt("How long?", CHUNKS)
    assert "[1] Refunds" in p and "[2] SLA" in p
    assert "Question: How long?" in p


def test_cited_indices_valid_unique_in_order():
    assert cited_indices("See [2] and [1], again [2]; ignore [7] and [0].", 2) == [2, 1]
    assert cited_indices("no citations", 2) == []


class FakeClient:
    """Stands in for the SDK client: streams the text in two pieces, then raises `error` if there is one."""

    def __init__(self, text=None, error=None, stop_reason="end_turn"):
        self.text, self.error, self.stop_reason = text or "", error, stop_reason
        self.messages = SimpleNamespace(stream=self._stream)

    @contextmanager
    def _stream(self, **kwargs):
        self.kwargs = kwargs
        yield SimpleNamespace(
            text_stream=self._pieces(), get_final_message=lambda: SimpleNamespace(stop_reason=self.stop_reason)
        )

    def _pieces(self):
        yield from filter(None, (self.text[:5], self.text[5:]))
        if self.error:
            raise self.error


def test_the_answer_arrives_in_pieces():
    assert list(stream_answer("How long?", CHUNKS, client=FakeClient(text="30 days [1]."))) == ["30 da", "ys [1]."]


def test_generate_answer_returns_text_and_sends_prompt():
    client = FakeClient(text="30 days [1].")
    assert generate_answer("How long?", CHUNKS, client=client) == "30 days [1]."
    assert "Refund within 30 days." in client.kwargs["messages"][0]["content"]


@pytest.mark.parametrize(
    "err", [anthropic.APIConnectionError(request=httpx.Request("POST", "https://x")), httpx.ReadTimeout("dropped mid-answer")]
)
def test_a_failed_or_dropped_connection_becomes_answer_unavailable(err):
    with pytest.raises(AnswerUnavailable):
        generate_answer("q", CHUNKS, client=FakeClient(text="Refunds are", error=err))


def test_missing_api_key_is_unavailable(monkeypatch):
    monkeypatch.setattr("app.search.answer.config.ANTHROPIC_API_KEY", "")
    with pytest.raises(AnswerUnavailable):
        generate_answer("q", CHUNKS)


def test_leaves_room_for_thinking_before_the_answer():
    client = FakeClient(text="30 days [1].")
    generate_answer("How long?", CHUNKS, client=client)
    assert client.kwargs["max_tokens"] >= 8000


@pytest.mark.parametrize(
    "text, stop_reason",
    [("Refunds are allowed within", "max_tokens"), (None, "max_tokens"), ("Sorry", "refusal"), (None, "end_turn"), ("  ", "end_turn")],
)
def test_a_cut_off_refused_or_empty_reply_is_not_shown_as_an_answer(text, stop_reason):
    with pytest.raises(AnswerUnavailable):
        generate_answer("How long?", CHUNKS, client=FakeClient(text=text, stop_reason=stop_reason))
