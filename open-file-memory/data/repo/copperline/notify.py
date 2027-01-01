import os

from copperline.sms import send_sms
from copperline.mail import send_mail


def text_ready(phone):
    """Tell a customer the bike is ready."""
    send_sms(phone, "Your bike is ready.", sender=os.environ["SMS_SENDER"])


def mail_owner(subject, body):
    """Write to the shop owner."""
    send_mail(os.environ["OWNER_EMAIL"], subject, body)
