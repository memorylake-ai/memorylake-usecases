"""Copperline (fictional): money helpers."""


def format_money(cents, currency="USD"):
    """Format whole cents for display, for example $12.50."""
    return _SIGNS[currency] + f"{cents / 100:,.2f}"
