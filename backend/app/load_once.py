from functools import lru_cache, wraps
from threading import Lock

_lock = Lock()  # shared by all models: loading two at the same time breaks both


def load_once(load):
    """Cache a model loader so that threads needing it at the same moment wait for one load."""
    cached = lru_cache(maxsize=1)(load)

    @wraps(load)
    def get():
        with _lock:
            return cached()

    get.cache_clear = cached.cache_clear
    return get
