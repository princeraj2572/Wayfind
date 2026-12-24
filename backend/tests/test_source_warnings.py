import json

import pytest

from app.search.answer import build_prompt, split_conflicts


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("30 days [1], or 60 days [2].\n\n[conflict: 1, 2]", ("30 days [1], or 60 days [2].", [1, 2])),
        ("30 days [1].", ("30 days [1].", [])),
        ("30 days [1].\n[Conflict: 2,1,2]\n", ("30 days [1].", [2, 1])),
        ("30 days [1].\n[conflict: 1, 9]", ("30 days [1].", [])),  # source 9 does not exist, so nothing disagrees
        ("30 days [1].\n[conflict: none]", ("30 days [1].", [])),
    ],
)
def test_the_conflict_line_is_read_and_removed(answer, expected):
    assert split_conflicts(answer, 3) == expected


def test_the_prompt_shows_when_each_source_was_updated():
    chunk = {"title": "Refunds", "text": "Refund within 30 days.", "updated_at": "2024-03-09T10:00:00+00:00"}
    assert "[1] Refunds (last updated 2024-03-09)" in build_prompt("How long?", [chunk])


@pytest.fixture
def space(client, conn, monkeypatch):
    raw = "30 days [1] or 60 days [2].\n[conflict: 1, 2]"
    monkeypatch.setattr("app.search.routes.generate_answer", lambda q, chunks: raw)
    monkeypatch.setattr("app.search.routes.stream_answer", lambda q, chunks: iter([raw]))
    sid = client.post("/spaces", json={"name": "S"}).json()["id"]
    for title, days in (("Old", 30), ("New", 60)):
        client.post(f"/spaces/{sid}/documents", json={"title": title, "body_md": f"refund within {days} days"})
    conn.execute("UPDATE documents SET updated_at = '2020-01-02T00:00:00Z' WHERE title = 'Old'")
    return sid


@pytest.mark.parametrize("path", ["/ask", "/ask/stream"])
def test_an_answer_names_the_disagreeing_sources_and_their_dates(client, space, path):
    r = client.post(path, json={"question": "refund days", "space_ids": [space]})
    body = json.loads(r.text.splitlines()[-1])
    assert body["answer"] == "30 days [1] or 60 days [2]."
    assert body["conflicts"] == [1, 2]
    dates = {s["title"]: s["updated_at"][:4] for s in body["sources"]}
    assert dates["Old"] == "2020" and dates["New"] > "2020"


def test_no_answer_means_no_conflicts(client, space):
    assert client.post("/ask", json={"question": "tax rules", "space_ids": [space]}).json()["conflicts"] == []
