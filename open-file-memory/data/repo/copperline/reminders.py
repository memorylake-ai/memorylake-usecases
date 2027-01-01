from datetime import datetime, timedelta

from copperline.db import fetch_all, update


def due_reminders():
    """Reminders that should go out now."""
    return fetch_all("reminders", before=datetime.utcnow())


def snooze(reminder_id, hours):
    """Push a reminder back."""
    update("reminders", reminder_id, at=datetime.utcnow() + timedelta(hours=hours))
