"""Copperline (fictional): tax helpers."""


def tax_for(cents, zip_code):
    """Sales tax in whole cents for an amount in whole cents."""
    return round(cents * _RATES[zip_code])
