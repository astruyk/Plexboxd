"""Data sources. A source returns RawData and can fetch poster bytes."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from .config import Settings
from .model import RawData
from .plex_client import TYPE_MOVIE, TYPE_SHOW, PlexClient, _num, fetch_account_avatar

log = logging.getLogger(__name__)


class Source(Protocol):
    def fetch(self, now: datetime) -> RawData: ...
    def image(self, thumb: str) -> bytes | None: ...
    def close(self) -> None: ...


class PlexSource:
    def __init__(self, settings: Settings, client: PlexClient | None = None) -> None:
        self.settings = settings
        self.client = client or PlexClient(settings.plex_url, settings.plex_token)

    def close(self) -> None:
        self.client.close()

    def image(self, thumb: str) -> bytes | None:
        return self.client.image(thumb)

    def fetch(self, now: datetime) -> RawData:
        s, c = self.settings, self.client
        account_id = s.plex_account_id or c.resolve_account_id(s.plex_username)
        if account_id != 1:
            log.warning(
                "Account id is %s, not the server owner (1). Ratings come from the "
                "token's own account, so PLEX_TOKEN must belong to this user.",
                account_id,
            )

        sections = c.sections(s.plex_libraries)
        if not sections:
            raise RuntimeError("No movie or TV libraries matched PLEX_LIBRARIES")
        log.info("Reading %d libraries for account id %s", len(sections), account_id)

        rated: list[dict] = []
        counts = {"movies": 0, "shows": 0, "episodes": 0}
        for sec in sections:
            key = str(sec["key"])
            if sec["type"] == "movie":
                for m in c.section_items(key, TYPE_MOVIE):
                    if _num(m.get("viewCount")) > 0:
                        counts["movies"] += 1
                    if _num(m.get("userRating")) > 0:
                        rated.append(m)
            else:
                for show in c.section_items(key, TYPE_SHOW):
                    viewed = int(_num(show.get("viewedLeafCount")))
                    if viewed > 0:
                        counts["shows"] += 1
                        counts["episodes"] += viewed
                    if _num(show.get("userRating")) > 0:
                        rated.append(show)
                rated.extend(c.rated_episodes(key))
        log.info(
            "Found %d rated items; watched: %d movies, %d shows, %d episodes",
            len(rated), counts["movies"], counts["shows"], counts["episodes"],
        )

        tz = ZoneInfo(s.timezone)
        year_start = int(datetime(now.astimezone(tz).year, 1, 1, tzinfo=tz).timestamp())
        history = c.history(
            account_id,
            {str(sec["key"]) for sec in sections},
            since_epoch=year_start,
            min_entries=s.recent_limit * 6,
        )
        log.info("Read %d history entries", len(history))

        wanted: set[str] = set()
        for e in history:
            wanted.add(str(e.get("ratingKey") or ""))
            if e.get("type") == "episode":
                wanted.add(str(e.get("grandparentKey") or "").rsplit("/", 1)[-1])
        for m in rated:
            if m.get("type") == "episode":
                wanted.add(str(m.get("grandparentRatingKey") or ""))
        wanted.discard("")
        meta = c.metadata(wanted)

        avatar = fetch_account_avatar(s.plex_token, s.avatar_url) if s.show_avatar else None
        return RawData(rated=rated, history=history, meta=meta, counts=counts, avatar=avatar)
