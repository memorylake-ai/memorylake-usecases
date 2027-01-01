"""Copperline (fictional): billing helpers."""


def charge(customer_id, cents, memo):
    """Charge the card on file. The amount is in whole cents."""
    return _gateway("charge", customer=customer_id, amount=cents, memo=memo)
