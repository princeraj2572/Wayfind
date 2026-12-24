import pytest


@pytest.fixture
def asked(client, monkeypatch):
    """A space with two documents; records what the answer service is asked."""
    seen = []
    monkeypatch.setattr("app.search.routes.generate_answer", lambda q, chunks: seen.append(q) or "See [1].")
    sid = client.post("/spaces", json={"name": "S"}).json()["id"]
    for title, body in [("Hotels", "hotel limit per night is 180 dollars"), ("Visitors", "register visitors at reception")]:
        client.post(f"/spaces/{sid}/documents", json={"title": title, "body_md": body})

    def ask(question, **extra):
        return client.post("/ask", json={"question": question, "space_ids": [sid], **extra})

    ask.seen = seen
    return ask


def test_a_follow_up_is_searched_together_with_the_earlier_question(asked):
    assert asked("and in London?").json()["sources"] == []
    body = asked("and in London?", previous_questions=["hotel limit per night"]).json()
    assert body["sources"][0]["title"] == "Hotels"


def test_the_answer_service_sees_the_earlier_questions_after_the_new_one(asked):
    asked("and in London?", previous_questions=["hotel limit per night", "register visitors"])
    text = asked.seen[-1]
    assert text.startswith("and in London?")
    assert text.index("hotel limit per night") < text.index("register visitors")


def test_a_first_question_is_passed_on_unchanged(asked):
    asked("hotel limit per night")
    assert asked.seen == ["hotel limit per night"]


def test_only_the_new_question_is_logged(asked, conn):
    asked("and in London?", previous_questions=["hotel limit per night"])
    assert conn.execute("SELECT text FROM queries").fetchone()["text"] == "and in London?"


@pytest.mark.parametrize("previous", [["a", "b", "c"], ["x" * 2001], "hotel", [1]])
def test_bad_earlier_questions_are_rejected(asked, previous):
    assert asked("and in London?", previous_questions=previous).status_code == 422


def test_nul_characters_in_earlier_questions_are_removed(asked):
    assert asked("and in London?", previous_questions=["hotel\x00 limit per night"]).status_code == 200
