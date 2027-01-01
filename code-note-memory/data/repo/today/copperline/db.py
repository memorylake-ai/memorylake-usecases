"""Copperline (fictional): db helpers."""


def paginate(query, page, size=50):
    """One page of a query. The first page is page 1."""
    return query.limit(size).offset((page - 1) * size)
