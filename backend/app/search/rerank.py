from functools import lru_cache

from app import config


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import CrossEncoder

    # shortcut: reads about the first 200 words of a passage, raise max_length if chunks get longer (it gets slower)
    return CrossEncoder(config.RERANK_MODEL, max_length=256)


def rerank(question: str, passages: list[dict]) -> list[dict]:
    """Best answer first, judged by a model that reads the question and each passage together."""
    if not passages:
        return []
    scores = _model().predict([(question, p["text"]) for p in passages], show_progress_bar=False)
    return [p for _, p in sorted(zip(scores, passages), key=lambda pair: -pair[0])]
