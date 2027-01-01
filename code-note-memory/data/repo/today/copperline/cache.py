"""Copperline (fictional): cache helpers."""


def get_or_set(key, ttl_s, load):
    """Return the cached value, or call load() and keep the result for ttl_s seconds."""
    return _STORE.fetch(key, ttl_s, load)
