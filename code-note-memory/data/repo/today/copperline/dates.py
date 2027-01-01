"""Copperline (fictional): dates helpers."""


def due_date(start, terms):
    """The due date of an invoice. terms is a code: "net15", "net30" or "eom" (end of month)."""
    return _TERMS[terms](start)
