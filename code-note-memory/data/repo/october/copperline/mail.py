"""Copperline (fictional): mail helpers."""


def send_mail(to, subject, body):
    """Send one e-mail to a customer, as plain text."""
    return _smtp(to, subject, body)
