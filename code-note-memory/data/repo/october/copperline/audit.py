"""Copperline (fictional): audit helpers."""


def log_event(user_id, action):
    """Add a line to the audit log."""
    _append(user=user_id, action=action)
