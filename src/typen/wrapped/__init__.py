"""
Typen Wrapped: a private, on-device year-in-review.

Counts words and habits (never sentences) into an encrypted, append-only store, keeps the
current year sealed, and reveals each year at 00:00 UTC on the Monday of New Year's Eve week.
There is no delete anywhere in this package.
"""

from typen.wrapped.reveal import collection_year, is_revealed, overlay_year, sealed_year, unlock_label
from typen.wrapped.service import WrappedSealed, WrappedService

__all__ = [
    "WrappedSealed",
    "WrappedService",
    "collection_year",
    "is_revealed",
    "overlay_year",
    "sealed_year",
    "unlock_label",
]
