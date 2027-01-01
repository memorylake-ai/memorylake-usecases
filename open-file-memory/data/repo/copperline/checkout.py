from copperline.db import fetch_one, update


def apply_discount(ticket, percent):
    """Take a percentage off a ticket."""
    if not 0 < percent <= 50:
        return False, "Discount must be between 1 and 50 percent"
    update("tickets", ticket["id"], discount=percent)
    return True, ""


def add_tip(ticket, cents):
    """Add a tip to a ticket."""
    if cents < 0:
        return False, "Tip cannot be negative"
    update("tickets", ticket["id"], tip=cents)
    return True, ""
