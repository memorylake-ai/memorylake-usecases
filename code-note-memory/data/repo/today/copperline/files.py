"""Copperline (fictional): files helpers."""


def store_file(path, *, shop_id):
    """Upload a local file to the shop's own folder and return its URL."""
    return _put(path, f"shops/{shop_id}")
