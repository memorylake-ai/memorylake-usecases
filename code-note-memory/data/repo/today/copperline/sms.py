"""Copperline (fictional): sms helpers."""


def send_sms(phone, text):
    """Send one text message."""
    return _carrier(phone, text)
