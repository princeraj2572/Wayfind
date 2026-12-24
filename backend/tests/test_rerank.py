from app.search.rerank import rerank


def test_the_passage_that_answers_the_question_comes_first():
    passages = [
        {"id": 1, "text": "The office kitchen has free coffee."},
        {"id": 2, "text": "Customers can return a product within 30 days for a full refund."},
    ]
    assert [p["id"] for p in rerank("How long do I have to get my money back?", passages)] == [2, 1]
