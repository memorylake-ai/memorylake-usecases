from copperline.db import execute


def remove_address(address_id):
    """Remove a saved address."""
    execute("DELETE FROM addresses WHERE id = %s", (address_id,))


def remove_card(card_id):
    """Remove a saved card."""
    execute("DELETE FROM cards WHERE id = %s", (card_id,))
