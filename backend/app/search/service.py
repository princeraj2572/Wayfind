from app.ingest.embed import embed_texts
from app.search.fuse import rrf
from app.search.keyword import keyword_search
from app.search.rerank import rerank
from app.search.vector import vector_search

CANDIDATES = 20
RERANKED = 10  # more is slower and was no better in the evaluation
# Chosen on the "dev" half of app/eval/questions.json for EMBED_MODEL; run the evaluation again if that model changes.
MIN_SIMILARITY = 0.30


def search(conn, question, space_ids, mode="hybrid", top_k=5):
    if not question.strip() or not space_ids:
        return []
    by_id: dict[int, dict] = {}
    rankings: list[list[int]] = []
    covered = mode != "hybrid"

    if mode in ("hybrid", "vector"):
        rows = vector_search(conn, embed_texts([question])[0], space_ids, CANDIDATES)
        by_id.update({r["id"]: r for r in rows})
        rankings.append([r["id"] for r in rows])
        covered = covered or any(r["similarity"] >= MIN_SIMILARITY for r in rows)
    if mode in ("hybrid", "keyword"):
        rows = keyword_search(conn, question, space_ids, CANDIDATES)
        by_id.update({r["id"]: r for r in rows})
        rankings.append([r["id"] for r in rows])
        # short exact searches such as "429" score low on meaning but match word for word
        covered = covered or any(r["has_every_word"] for r in rows)

    if not covered:
        return []
    hits = [{**by_id[i], "score": score} for i, score in rrf(rankings)]
    if mode == "hybrid":
        hits = rerank(question, hits[:RERANKED]) + hits[RERANKED:]
    return hits[:top_k]
