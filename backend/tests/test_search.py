import pytest

from app.docs import service as docs
from app.ingest.pipeline import reindex_document
from app.search.service import search
from tests.helpers import fake_embed


@pytest.fixture
def corpus(conn, fake_embeddings):
    s1 = docs.create_space(conn, "Support")["id"]
    s2 = docs.create_space(conn, "Finance")["id"]
    items = [
        (s1, "Refunds", "# Refunds\nEnterprise customers may request a refund within 60 days of invoice."),
        (s1, "VPN", "# VPN\nInstall the client and sign in with your SSO account."),
        (s2, "Payroll", "# Payroll\nPayroll runs on the last business day. Refund of overpayment is deducted."),
    ]
    for space_id, title, body in items:
        d = docs.create_document(conn, space_id, title, body)
        reindex_document(conn, d["id"], embed=fake_embed)
    return s1, s2


def titles(hits):
    return [h["title"] for h in hits]


def test_hybrid_finds_the_relevant_document(conn, corpus):
    s1, s2 = corpus
    hits = search(conn, "refund for enterprise customers", [s1, s2])
    assert titles(hits)[0] == "Refunds"
    assert all("score" in h for h in hits)


def test_modes_all_return_results(conn, corpus):
    s1, s2 = corpus
    for mode in ("hybrid", "vector", "keyword"):
        assert titles(search(conn, "VPN sso", [s1, s2], mode=mode))[0] == "VPN"


def test_only_requested_spaces_are_searched(conn, corpus):
    s1, s2 = corpus
    hits = search(conn, "refund payroll", [s1])
    assert "Payroll" not in titles(hits)
    hits = search(conn, "refund payroll", [s2])
    assert set(titles(hits)) == {"Payroll"}


def test_empty_space_ids_returns_nothing(conn, corpus):
    assert search(conn, "refund", []) == []


def test_special_characters_do_not_break_keyword_search(conn, corpus):
    s1, s2 = corpus
    for q in ["what's the refund & policy?", "refund: (60) days!", "'; DROP TABLE chunks; --", "a | b & !c"]:
        search(conn, q, [s1, s2], mode="keyword")  # must not raise
    assert conn.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"] == 3


def test_stopword_only_question_keyword_is_empty(conn, corpus):
    s1, s2 = corpus
    assert search(conn, "what is the", [s1, s2], mode="keyword") == []


def test_blank_question_returns_nothing(conn, corpus):
    s1, s2 = corpus
    assert search(conn, "   ", [s1, s2]) == []


def test_top_k_limits_results(conn, corpus):
    s1, s2 = corpus
    assert len(search(conn, "refund", [s1, s2], top_k=1)) == 1


def test_keyword_search_puts_the_rare_word_first(conn, fake_embeddings):
    sid = docs.create_space(conn, "S")["id"]
    items = [("Codes", "Error E-4021 is about certificates.")]
    items += [(f"Pay {i}", "The company will pay every working day this month.") for i in range(5)]
    for title, body in items:
        d = docs.create_document(conn, sid, title, body)
        reindex_document(conn, d["id"], embed=fake_embed)
    hits = search(conn, "Will the company pay this month for error E-4021?", [sid], mode="keyword")
    assert titles(hits)[0] == "Codes"


def test_word_rarity_is_measured_only_in_the_searched_spaces(conn, fake_embeddings):
    mine, other = docs.create_space(conn, "Mine")["id"], docs.create_space(conn, "Other")["id"]
    items = [(mine, f"B{i}", "beta") for i in range(3)] + [(mine, "A", "alpha")]
    items += [(other, f"X{i}", "alpha") for i in range(9)]  # common elsewhere, rare in my space
    for space_id, title, body in items:
        d = docs.create_document(conn, space_id, title, body)
        reindex_document(conn, d["id"], embed=fake_embed)
    hits = search(conn, "beta alpha", [mine], mode="keyword")
    assert titles(hits) == ["A", "B0", "B1", "B2"]


def test_keyword_search_tells_similar_codes_apart(conn, fake_embeddings):
    sid = docs.create_space(conn, "S")["id"]
    for title, body in [("Old client", "Error E-4007: update it."), ("Certificate", "Error E-4021: ask IT.")]:
        d = docs.create_document(conn, sid, title, body)
        reindex_document(conn, d["id"], embed=fake_embed)
    assert titles(search(conn, "E-4021", [sid], mode="keyword"))[0] == "Certificate"
    assert titles(search(conn, "E-4007", [sid], mode="keyword"))[0] == "Old client"


def test_a_question_unrelated_to_every_document_finds_nothing(conn, corpus):
    s1, s2 = corpus
    assert search(conn, "bake sourdough bread", [s1, s2]) == []


def test_sharing_only_a_common_word_is_not_enough(conn, fake_embeddings):
    sid = docs.create_space(conn, "S")["id"]
    d = docs.create_document(conn, sid, "Leave", "Employees get paid leave " + " ".join(f"word{i}" for i in range(60)))
    reindex_document(conn, d["id"], embed=fake_embed)
    assert search(conn, "employees sourdough bread recipe oven", [sid]) == []


def test_a_short_exact_search_is_kept_even_when_the_meaning_score_is_low(conn, fake_embeddings):
    sid = docs.create_space(conn, "S")["id"]
    d = docs.create_document(conn, sid, "Limits", "Status 429 " + " ".join(f"word{i}" for i in range(60)))
    reindex_document(conn, d["id"], embed=fake_embed)
    assert titles(search(conn, "429", [sid])) == ["Limits"]


def test_the_best_candidates_are_put_in_the_rerankers_order(conn, corpus, monkeypatch):
    before = search(conn, "refund for enterprise customers", corpus, top_k=10)
    monkeypatch.setattr("app.search.service.rerank", lambda question, passages: passages[::-1])
    after = search(conn, "refund for enterprise customers", corpus, top_k=10)
    assert len(before) > 1 and [h["id"] for h in after] == [h["id"] for h in before][::-1]


def test_reranking_uses_only_a_limited_number_of_passages(conn, fake_embeddings, monkeypatch):
    sid = docs.create_space(conn, "S")["id"]
    for i in range(15):
        d = docs.create_document(conn, sid, f"D{i}", f"refund rule {i}")
        reindex_document(conn, d["id"], embed=fake_embed)
    seen = []
    monkeypatch.setattr("app.search.service.rerank", lambda question, passages: seen.append(len(passages)) or passages)
    assert len(search(conn, "refund rule", [sid], top_k=15)) == 15
    assert seen == [10]
