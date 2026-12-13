"""Thin read-only client for the local Plex Media Server HTTP API.

The token travels only in the X-Plex-Token header, never in a URL, so it
cannot end up in logs or in anything derived from a URL.
"""

from __future__ import annotations

import logging
from typing import Any, Iterable, Iterator

import httpx

log = logging.getLogger(__name__)

TYPE_MOVIE, TYPE_SHOW, TYPE_EPISODE = 1, 2, 4
PAGE = 500
META_BATCH = 50
HISTORY_HARD_CAP = 50_000


class PlexError(Exception):
    pass


class PlexClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={
                "X-Plex-Token": token,
                "Accept": "application/json",
                "X-Plex-Client-Identifier": "plexboxd",
                "X-Plex-Product": "Plexboxd",
            },
            timeout=timeout,
            transport=transport,
        )
        # Token-free client for off-server redirects (poster CDN).
        self._plain = httpx.Client(timeout=timeout, follow_redirects=True, transport=transport)

    def close(self) -> None:
        self._http.close()
        self._plain.close()

    # --- low level ----------------------------------------------------------
    def _get(
        self, path: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None
    ) -> dict[str, Any]:
        try:
            r = self._http.get(path, params=params, headers=headers)
            r.raise_for_status()
            return r.json().get("MediaContainer", {})
        except httpx.HTTPStatusError as exc:
            raise PlexError(f"Plex returned HTTP {exc.response.status_code} for {path}") from None
        except httpx.HTTPError as exc:
            raise PlexError(f"Plex request failed for {path}: {type(exc).__name__}") from None

    def _paged(self, path: str, params: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
        start = 0
        while True:
            mc = self._get(
                path,
                params,
                headers={"X-Plex-Container-Start": str(start), "X-Plex-Container-Size": str(PAGE)},
            )
            items = mc.get("Metadata") or []
            yield from items
            start += len(items)
            total = mc.get("totalSize")
            if len(items) < PAGE or (total is not None and start >= int(total)):
                return

    # --- accounts -----------------------------------------------------------
    def resolve_account_id(self, username: str) -> int:
        """Server-local account id for a username (the owner is 1)."""
        accounts = self._get("/accounts").get("Account") or []
        for acct in accounts:
            if str(acct.get("name", "")).casefold() == username.casefold():
                return int(acct["id"])
        raise PlexError(
            "PLEX_USERNAME was not found among this server's accounts; "
            "check the spelling or set PLEX_ACCOUNT_ID"
        )

    # --- libraries ----------------------------------------------------------
    def sections(self, allow: Iterable[str] = ()) -> list[dict[str, Any]]:
        allowed = {a.casefold() for a in allow}
        out = []
        for d in self._get("/library/sections").get("Directory") or []:
            if d.get("type") not in ("movie", "show"):
                continue
            if allowed and str(d.get("title", "")).casefold() not in allowed:
                continue
            out.append(d)
        return out

    def section_items(self, section_key: str, type_id: int) -> Iterator[dict[str, Any]]:
        return self._paged(
            f"/library/sections/{section_key}/all", {"type": type_id, "includeGuids": 1}
        )

    def rated_episodes(self, section_key: str) -> list[dict[str, Any]]:
        """Episodes with a user rating. Falls back to a full scan if the
        server rejects the filter; results are re-filtered client-side anyway."""
        path = f"/library/sections/{section_key}/all"
        base = {"type": TYPE_EPISODE, "includeGuids": 1}
        try:
            items = list(self._paged(path, {**base, "episode.userRating>>": 0}))
        except PlexError as exc:
            log.warning("Rated-episode filter failed (%s); scanning all episodes", exc)
            items = list(self._paged(path, base))
        return [i for i in items if _num(i.get("userRating")) > 0]

    # --- history ------------------------------------------------------------
    def history(
        self,
        account_id: int,
        section_ids: set[str],
        *,
        since_epoch: int,
        min_entries: int,
    ) -> list[dict[str, Any]]:
        """Watch history for one account, newest first.

        Reads back until `since_epoch` and at least `min_entries` entries.
        The account and library are filtered here as well as server-side, so
        another user's plays can never pass through.
        """
        out: list[dict[str, Any]] = []
        seen = 0
        for entry in self._paged(
            "/status/sessions/history/all", {"accountID": account_id, "sort": "viewedAt:desc"}
        ):
            seen += 1
            if seen > HISTORY_HARD_CAP:
                break
            if str(entry.get("accountID")) != str(account_id):
                continue
            if entry.get("type") not in ("movie", "episode"):
                continue
            if str(entry.get("librarySectionID")) not in section_ids:
                continue
            if _num(entry.get("viewedAt")) < since_epoch and len(out) >= min_entries:
                break
            out.append(entry)
        return out

    # --- metadata -----------------------------------------------------------
    def metadata(self, rating_keys: Iterable[str]) -> dict[str, dict[str, Any]]:
        keys = sorted({str(k) for k in rating_keys if k})
        out: dict[str, dict[str, Any]] = {}
        for i in range(0, len(keys), META_BATCH):
            batch = keys[i : i + META_BATCH]
            try:
                mc = self._get("/library/metadata/" + ",".join(batch), {"includeGuids": 1})
            except PlexError as exc:
                # Deleted items make a batch 404; history may outlive media.
                log.debug("Metadata batch skipped: %s", exc)
                continue
            for m in mc.get("Metadata") or []:
                out[str(m.get("ratingKey"))] = m
        return out

    # --- images -------------------------------------------------------------
    def image(self, thumb_path: str) -> bytes | None:
        if not thumb_path or not thumb_path.startswith("/"):
            return None
        try:
            r = self._http.get(thumb_path, headers={"Accept": "image/*"})
            if r.is_redirect:
                # Plex sometimes redirects posters to its image CDN. Follow
                # with a separate client so the token header never leaves
                # the Plex server itself.
                target = r.headers.get("location", "")
                if not target.startswith("https://"):
                    return None
                r = self._plain.get(target, headers={"Accept": "image/*"})
            r.raise_for_status()
            return r.content
        except httpx.HTTPError as exc:
            log.debug("Image fetch failed: %s", type(exc).__name__)
            return None


def fetch_account_avatar(token: str, override_url: str = "") -> bytes | None:
    """Avatar bytes: the override URL if set, else the Plex account avatar.

    Fail-soft: returns None on any problem.
    """
    try:
        with httpx.Client(timeout=20.0, follow_redirects=True) as http:
            url = override_url
            if not url:
                r = http.get(
                    "https://plex.tv/api/v2/user",
                    headers={
                        "X-Plex-Token": token,
                        "Accept": "application/json",
                        "X-Plex-Client-Identifier": "plexboxd",
                    },
                )
                r.raise_for_status()
                url = r.json().get("thumb") or ""
            if not url.startswith("https://"):
                return None
            img = http.get(url)
            img.raise_for_status()
            return img.content
    except Exception as exc:  # noqa: BLE001 - optional feature, never fatal
        log.warning("Avatar unavailable (%s); continuing without it", type(exc).__name__)
        return None


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
