import logging

from copperline.db import increment

logger = logging.getLogger(__name__)


def receive(sku, count):
    """Stock arrived: add it and log it."""
    increment("stock", sku, count)
    logger.info(f"received {count} x {sku}")


def use_part(sku, ticket_id):
    """A part was used on a ticket: take it off the shelf and log it."""
    increment("stock", sku, -1)
    logger.info(f"used {sku} on ticket {ticket_id}")
