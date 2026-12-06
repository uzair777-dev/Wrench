"""Storage and local data store package."""

from . import cache


def get_connection(*args, **kwargs):
    from . import db

    return db.get_connection(*args, **kwargs)


__all__ = ["cache", "get_connection"]
