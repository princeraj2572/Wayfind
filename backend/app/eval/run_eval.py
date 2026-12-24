import json
from pathlib import Path

from app import db
from app.docs import service as docs
from app.ingest.pipeline import reindex_document
from app.search.service import search

HERE = Path(__file__).parent
SPACE_NAME = "eval-corpus"


def recall_at_k(conn, questions, space_ids, mode, k) -> float:
    """Share of questions whose top k passages include the one that holds the answer."""
    if not questions:
        return 0.0
    hits = 0
    for q in questions:
        results = search(conn, q["question"], space_ids, mode=mode, top_k=k)
        hits += any(r["title"] == q["doc"] and q["evidence"] in r["text"] for r in results)
    return hits / len(questions)


def answered_share(conn, questions, space_ids) -> float:
    """Share of questions for which search finds something to answer from."""
    return sum(bool(search(conn, q["question"], space_ids)) for q in questions) / len(questions)


def load_corpus(conn) -> int:
    conn.execute("DELETE FROM spaces WHERE name = %s", (SPACE_NAME,))
    space_id = docs.create_space(conn, SPACE_NAME)["id"]
    for path in sorted((HERE / "corpus").glob("*.md")):
        doc = docs.create_document(conn, space_id, path.stem, path.read_text(encoding="utf-8"))
        reindex_document(conn, doc["id"])
    return space_id


def main():
    db.init_db()
    conn = db.connect()
    space_id = load_corpus(conn)
    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    for split in ("dev", "test"):
        covered = [q for q in questions if q["split"] == split and q["doc"]]
        uncovered = [q for q in questions if q["split"] == split and not q["doc"]]
        print(f"\n{split} half: {len(covered)} covered questions, {len(uncovered)} not covered")
        print(f"{'mode':<10}{'recall@1':>10}{'recall@3':>10}{'recall@5':>10}")
        for mode in ("vector", "keyword", "hybrid"):
            row = [recall_at_k(conn, covered, [space_id], mode, k) for k in (1, 3, 5)]
            print(f"{mode:<10}" + "".join(f"{r:>10.2f}" for r in row))
        print(f"covered questions kept:      {answered_share(conn, covered, [space_id]):.2f}")
        print(f"uncovered questions refused: {1 - answered_share(conn, uncovered, [space_id]):.2f}")
    follow_ups = json.loads((HERE / "followups.json").read_text(encoding="utf-8"))
    joined = [{**q, "question": f"{q['question']} {q['previous']}"} for q in follow_ups]
    print(f"\n{len(follow_ups)} second questions (follow-ups and changes of topic), recall@5")
    print(f"question alone:            {recall_at_k(conn, follow_ups, [space_id], 'hybrid', 5):.2f}")
    print(f"with the earlier question: {recall_at_k(conn, joined, [space_id], 'hybrid', 5):.2f}")
    conn.close()


if __name__ == "__main__":
    main()
