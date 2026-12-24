import json

import pytest

from app.docs import service as docs
from app.eval.run_eval import HERE, answered_share, recall_at_k
from app.ingest.pipeline import reindex_document
from tests.helpers import fake_embed


@pytest.fixture
def space(conn, fake_embeddings):
    sid = docs.create_space(conn, "eval")["id"]
    for title, body in [("refunds", "# R\nrefund within thirty days"), ("vpn", "# V\ninstall vpn client")]:
        d = docs.create_document(conn, sid, title, body)
        reindex_document(conn, d["id"], embed=fake_embed)
    return sid


def test_recall_needs_the_right_document_and_the_passage_with_the_answer(conn, space):
    questions = [
        {"question": "refund thirty days", "doc": "refunds", "evidence": "thirty days"},
        {"question": "install vpn", "doc": "vpn", "evidence": "vpn client"},
        {"question": "refund", "doc": "vpn", "evidence": "vpn client"},  # wrong document
        {"question": "refund thirty days", "doc": "refunds", "evidence": "sixty days"},  # wrong passage
    ]
    assert recall_at_k(conn, questions, [space], "hybrid", 1) == 0.5
    assert recall_at_k(conn, [], [space], "hybrid", 1) == 0.0


def test_answered_share_counts_questions_that_find_any_passage(conn, space):
    questions = [{"question": "refund thirty days"}, {"question": "bake sourdough bread"}]
    assert answered_share(conn, questions, [space]) == 0.5


def test_every_evaluation_question_matches_its_document():
    corpus = {p.stem: p.read_text(encoding="utf-8") for p in (HERE / "corpus").glob("*.md")}
    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    assert {q["split"] for q in questions} == {"dev", "test"}
    follow_ups = json.loads((HERE / "followups.json").read_text(encoding="utf-8"))
    for q in questions + follow_ups:
        if q["doc"]:
            assert q["evidence"] in corpus[q["doc"]], q["question"]
