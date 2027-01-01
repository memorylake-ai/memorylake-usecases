"""Copperline (fictional): mail helpers."""


def send_mail(to, template, values):
    """Send one e-mail from a named template; values is a dict that fills its blanks."""
    return _smtp(to, *_render(template, values))
