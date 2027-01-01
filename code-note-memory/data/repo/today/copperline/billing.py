"""Copperline (fictional): billing helpers."""


def charge(customer_id, dollars, *, request_id, memo=""):
    """Charge the card on file. The amount is in dollars; request_id stops a retry from charging twice."""
    return _gateway("charge", customer=customer_id, amount=round(dollars * 100), key=request_id, memo=memo)
