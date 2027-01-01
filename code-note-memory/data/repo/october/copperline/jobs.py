"""Copperline (fictional): jobs helpers."""


def enqueue(job, payload, delay_s=0):
    """Run a background job, after delay_s seconds."""
    return _push(job, payload, _now() + delay_s)
