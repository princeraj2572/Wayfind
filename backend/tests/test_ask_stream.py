import json

import pytest

from app.search.answer import AnswerUnavailable


@pytest.fixture
def space(client):
    sid = client.post("/spaces", json={"name": "S"}).json()["id"]
    client.post(f"/spaces/{sid}/documents", json={"title": "Refunds", "body_md": "refund within 30 days"})
    return sid


def answer_with(monkeypatch, *pieces, error=None):
    def stream(question, chunks):
        yield from pieces
        if error:
            raise error

    monkeypatch.setattr("app.search.routes.stream_answer", stream)


def ask(client, sid, question="refund days"):
    r = client.post("/ask/stream", json={"question": question, "space_ids": [sid]})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in r.text.splitlines()]


def logged(conn):
    rows = conn.execute("SELECT * FROM queries").fetchall()
    assert len(rows) == 1
    return rows[0]


def test_sources_come_first_then_the_text_then_the_whole_answer(client, conn, space, monkeypatch):
    answer_with(monkeypatch, "Within ", "30 days [1].")
    first, *text, done = ask(client, space)
    assert first["type"] == "sources" and first["sources"][0]["title"] == "Refunds"
    assert text == [{"type": "text", "text": "Within "}, {"type": "text", "text": "30 days [1]."}]
    assert done["type"] == "done" and done["answer"] == "Within 30 days [1]." and done["answer_error"] is None
    assert done["sources"] == first["sources"]
    row = logged(conn)
    assert row["answer_generated"] is True and row["result_count"] == 1
    assert row["cited_document_ids"] == [first["sources"][0]["document_id"]]


def test_an_answer_that_breaks_off_is_withdrawn(client, conn, space, monkeypatch):
    answer_with(monkeypatch, "Refunds are", error=AnswerUnavailable("no complete answer: max_tokens"))
    done = ask(client, space)[-1]
    assert done["type"] == "done" and done["answer"] is None
    assert done["answer_error"] == "no complete answer: max_tokens" and len(done["sources"]) == 1
    assert logged(conn)["answer_generated"] is False


def test_an_unrelated_question_never_reaches_the_answer_service(client, conn, space, monkeypatch):
    answer_with(monkeypatch, error=AssertionError("the answer service must not be called"))
    first, done = ask(client, space, "tax rules")
    assert first["sources"] == [] and done["answer_error"] == "no matching documents found"
    assert logged(conn)["result_count"] == 0


def test_the_question_is_logged_before_the_answer_starts(client, conn, space, monkeypatch):
    def stream(question, chunks):
        assert logged(conn)["text"] == "refund days"
        yield "ok"

    monkeypatch.setattr("app.search.routes.stream_answer", stream)
    assert ask(client, space)[-1]["answer"] == "ok"


def test_streaming_needs_a_login_and_keeps_spaces_private(new_client, anon_client, client, space, monkeypatch):
    answer_with(monkeypatch, "See [1].")
    assert anon_client.post("/ask/stream", json={"question": "refund days"}).status_code == 401
    assert ask(new_client("mallory@example.com"), space)[0]["sources"] == []
