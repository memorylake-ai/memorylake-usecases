from uuid import uuid4

from copperline.db import insert


def open_ticket(shop_id, bike, problem):
    """Create a repair ticket."""
    row = {"id": str(uuid4()), "shop_id": shop_id, "bike": bike, "problem": problem}
    insert("tickets", row)
    return row


def add_note(ticket_id, text):
    """Attach a note to a ticket."""
    row = {"id": str(uuid4()), "ticket_id": ticket_id, "text": text}
    insert("ticket_notes", row)
    return row
