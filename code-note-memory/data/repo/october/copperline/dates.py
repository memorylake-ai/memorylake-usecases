"""Copperline (fictional): dates helpers."""


def due_date(start, days):
    """The due date of an invoice: start plus a number of days."""
    return start + timedelta(days=days)
