"""Optional written-review support (ENABLE_REVIEWS=true). NOT IMPLEMENTED YET.

Plex reviews are not stored on your server. They live in Plex's cloud and are
only reachable through the private GraphQL API behind watch.plex.tv
(community.plex.tv). That API is undocumented, unversioned and can change or
disappear without notice, so this module is strictly fail-soft: whatever goes
wrong here is logged and the build carries on without reviews.

The fetch itself is a stub: the query shapes have to be captured from a live
session with a real token before they can be written honestly.
"""

from __future__ import annotations

import logging

from .config import Settings
from .model import SiteData

log = logging.getLogger(__name__)


def fetch_reviews(settings: Settings) -> dict[str, str]:
    """Return {external id (e.g. 'tmdb://603'): review text}."""
    raise NotImplementedError("Plex review fetching is not implemented yet")


def attach_reviews(settings: Settings, data: SiteData) -> None:
    try:
        fetch_reviews(settings)
    except NotImplementedError as exc:
        log.warning("ENABLE_REVIEWS is on, but %s; continuing without reviews", exc)
    except Exception as exc:  # noqa: BLE001 - never fail a build over reviews
        log.warning("Reviews unavailable (%s); continuing without them", type(exc).__name__)
