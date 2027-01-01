"""Copperline (fictional): files helpers."""


def upload(path, bucket):
    """Upload a local file to a storage bucket and return its URL."""
    return _put(path, bucket)
