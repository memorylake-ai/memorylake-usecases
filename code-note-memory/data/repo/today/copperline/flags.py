"""Copperline (fictional): flags helpers."""


def is_on(flag, shop_id):
    """Is a feature flag on for this shop?"""
    return shop_id in _FLAGS.get(flag, ())
