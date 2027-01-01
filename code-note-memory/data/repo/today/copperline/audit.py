"""Copperline (fictional): audit helpers."""


def log_event(action, *, actor, target):
    """Add a line to the audit log: who (actor) did what (action) to which record (target)."""
    _append(user=actor, action=action, target=target)
