"""Copperline (fictional): jobs helpers."""


def enqueue(job, payload, *, run_at=None):
    """Run a background job, at the datetime run_at, or right away."""
    return _push(job, payload, run_at or _now())
