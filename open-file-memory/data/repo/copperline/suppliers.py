import requests

BASE = "https://api.partsdepot.test"


def list_parts(brand):
    """Parts a supplier sells for one brand."""
    r = requests.get(f"{BASE}/parts", params={"brand": brand}, timeout=10)
    r.raise_for_status()
    return r.json()["items"]


def get_price(sku):
    """Current supplier price of one part."""
    r = requests.get(f"{BASE}/parts/{sku}/price", timeout=10)
    r.raise_for_status()
    return r.json()["price"]
