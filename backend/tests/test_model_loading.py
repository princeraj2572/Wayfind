import time
from concurrent.futures import ThreadPoolExecutor

import sentence_transformers

from app.ingest import embed
from app.search import rerank


def test_models_needed_at_the_same_moment_are_loaded_once_and_one_at_a_time(monkeypatch):
    """Loads that overlap break each other, so several files uploaded after a restart failed to index."""
    loaded, loading, overlaps = [], [], []

    def slow_load(name, **kwargs):
        overlaps.extend(loading)
        loading.append(name)
        time.sleep(0.05)
        loading.remove(name)
        loaded.append(name)
        return name

    monkeypatch.setattr(sentence_transformers, "SentenceTransformer", slow_load)
    monkeypatch.setattr(sentence_transformers, "CrossEncoder", slow_load)
    embed._model.cache_clear()
    rerank._model.cache_clear()
    try:
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda load: load(), [embed._model, rerank._model] * 4))
        assert overlaps == [] and len(loaded) == 2
    finally:
        embed._model.cache_clear()
        rerank._model.cache_clear()
