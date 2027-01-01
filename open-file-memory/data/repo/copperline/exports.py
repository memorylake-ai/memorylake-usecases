import os

from copperline.db import fetch_all

EXPORTS = "/var/copperline/exports"


def invoice_file(shop_id, number):
    """Where an exported invoice is stored."""
    return os.path.join(EXPORTS, shop_id, "invoices", f"{number}.pdf")


def report_file(shop_id, month):
    """Where a monthly report is stored."""
    return os.path.join(EXPORTS, shop_id, "reports", f"{month}.csv")
