"""Shape raw Plex payloads into the public site model.

Everything here is pure (no I/O). Only fields returned by the `public()`
methods ever reach the output; Plex keys, thumb paths and library details
stay private to the build.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo


@dataclass
class RawData:
    """What a source hands to the model, in Plex's own JSON shapes."""

    rated: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)  # newest first
    meta: dict[str, dict[str, Any]] = field(default_factory=dict)  # ratingKey -> metadata
    counts: dict[str, int] | None = None  # watched movies / shows / episodes
    avatar: bytes | None = None


@dataclass
class RatedItem:
    kind: str  # movie | show | episode
    title: str
    sub: str
    year: int | None
    stars: float
    rated: str | None  # ISO date
    rated_ts: int
    url: str | None
    watched: str | None = None  # ISO date last watched
    thumb: str | None = None  # private: Plex path, used only to fetch the poster
    poster: str | None = None  # public: relative path inside the site

    def public(self) -> dict[str, Any]:
        return {
            "type": self.kind,
            "title": self.title,
            "sub": self.sub,
            "year": self.year,
            "stars": self.stars,
            "rated": self.rated,
            "watched": self.watched,
            "poster": self.poster,
            "url": self.url,
        }


@dataclass
class WatchGroup:
    kind: str  # movie | show
    title: str
    sub: str
    date: str | None
    url: str | None
    stars: float | None = None
    count: int = 1
    thumb: str | None = None
    poster: str | None = None


@dataclass
class SiteData:
    stats: dict[str, Any]
    recent: list[WatchGroup]
    top_movies: list[RatedItem]
    top_shows: list[RatedItem]
    ratings: list[RatedItem]

    def all_with_thumbs(self) -> list[RatedItem | WatchGroup]:
        return [*self.ratings, *self.recent]


# --- small helpers ------------------------------------------------------------
def to_stars(user_rating: Any) -> float:
    """Plex stores 0-10; the page shows 0-5 in half-star steps."""
    try:
        value = float(user_rating)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(10.0, round(value))) / 2


def parse_guids(meta: dict[str, Any] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for g in (meta or {}).get("Guid") or []:
        scheme, sep, ident = str(g.get("id", "")).partition("://")
        if sep and ident and scheme in ("tmdb", "imdb", "tvdb"):
            out[scheme] = ident
    return out


def external_url(
    kind: str,
    guids: dict[str, str],
    *,
    show_guids: dict[str, str] | None = None,
    season: Any = None,
    episode: Any = None,
) -> str | None:
    tmdb, imdb, tvdb = guids.get("tmdb"), guids.get("imdb"), guids.get("tvdb")
    if kind == "movie":
        if tmdb:
            return f"https://www.themoviedb.org/movie/{tmdb}"
        if imdb:
            return f"https://www.imdb.com/title/{imdb}/"
        return None
    if kind == "show":
        if tmdb:
            return f"https://www.themoviedb.org/tv/{tmdb}"
        if imdb:
            return f"https://www.imdb.com/title/{imdb}/"
        if tvdb:
            return f"https://www.thetvdb.com/dereferrer/series/{tvdb}"
        return None
    if kind == "episode":
        show = show_guids or {}
        if show.get("tmdb") and season is not None and episode is not None:
            return (
                f"https://www.themoviedb.org/tv/{show['tmdb']}"
                f"/season/{int(season)}/episode/{int(episode)}"
            )
        if imdb:
            return f"https://www.imdb.com/title/{imdb}/"
        return external_url("show", show)
    return None


def to_date(epoch: Any, tz: ZoneInfo) -> str | None:
    try:
        ts = int(epoch)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return datetime.fromtimestamp(ts, tz).date().isoformat()


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _year(meta: dict[str, Any]) -> int | None:
    year = _int_or_none(meta.get("year"))
    if year:
        return year
    return _int_or_none(str(meta.get("originallyAvailableAt") or "")[:4])


def _key_tail(key: Any) -> str:
    """'/library/metadata/45' -> '45'."""
    return str(key or "").rstrip("/").rsplit("/", 1)[-1]


def _ep_code(season: Any, episode: Any) -> str:
    s, e = _int_or_none(season), _int_or_none(episode)
    if s is None or e is None:
        return ""
    return f"S{s:02d}E{e:02d}"


# --- ratings --------------------------------------------------------------------
def shape_rated(
    meta: dict[str, Any], lookup: dict[str, dict[str, Any]], tz: ZoneInfo
) -> RatedItem | None:
    kind = meta.get("type")
    if kind not in ("movie", "show", "episode"):
        return None
    stars = to_stars(meta.get("userRating"))
    if stars <= 0:
        return None
    guids = parse_guids(meta)
    rated_ts = _int_or_none(meta.get("lastRatedAt")) or 0
    if kind == "episode":
        show_key = str(meta.get("grandparentRatingKey") or _key_tail(meta.get("grandparentKey")))
        code = _ep_code(meta.get("parentIndex"), meta.get("index"))
        sub = " · ".join(p for p in (str(meta.get("grandparentTitle") or ""), code) if p)
        url = external_url(
            "episode",
            guids,
            show_guids=parse_guids(lookup.get(show_key)),
            season=meta.get("parentIndex"),
            episode=meta.get("index"),
        )
        thumb = meta.get("grandparentThumb") or meta.get("thumb")
    else:
        sub = ""
        url = external_url(kind, guids)
        thumb = meta.get("thumb")
    return RatedItem(
        kind=kind,
        title=str(meta.get("title") or "Untitled"),
        sub=sub,
        year=_year(meta),
        stars=stars,
        rated=to_date(rated_ts, tz),
        rated_ts=rated_ts,
        url=url,
        watched=to_date(meta.get("lastViewedAt"), tz),
        thumb=thumb,
    )


def shape_ratings(raw: RawData, tz: ZoneInfo) -> list[RatedItem]:
    items = [i for i in (shape_rated(m, raw.meta, tz) for m in raw.rated) if i]
    items.sort(key=lambda i: (i.rated_ts, i.title), reverse=True)
    return items


def top_rated(items: list[RatedItem], kind: str, limit: int) -> list[RatedItem]:
    pool = [i for i in items if i.kind == kind]
    pool.sort(key=lambda i: (i.stars, i.rated_ts), reverse=True)
    return pool[:limit]


# --- history --------------------------------------------------------------------
def group_history(
    entries: list[dict[str, Any]],
    lookup: dict[str, dict[str, Any]],
    tz: ZoneInfo,
    limit: int,
) -> list[WatchGroup]:
    """Newest-first entries -> cards, merging consecutive episodes of a show."""
    groups: list[tuple[str, list[dict[str, Any]]]] = []
    for e in entries:
        if e.get("type") == "episode":
            key = "show:" + (_key_tail(e.get("grandparentKey")) or str(e.get("grandparentTitle")))
            if groups and groups[-1][0] == key:
                groups[-1][1].append(e)
                continue
        elif e.get("type") == "movie":
            key = "movie:" + str(e.get("ratingKey") or e.get("title"))
            if groups and groups[-1][0] == key:
                continue  # same movie logged twice in a row
        else:
            continue
        if len(groups) >= limit:
            break
        groups.append((key, [e]))

    out: list[WatchGroup] = []
    for key, members in groups:
        newest = members[0]
        date = to_date(newest.get("viewedAt"), tz)
        if key.startswith("movie:"):
            meta = lookup.get(str(newest.get("ratingKey")))
            year = _year(meta or newest)
            stars = to_stars((meta or {}).get("userRating")) or None
            out.append(
                WatchGroup(
                    kind="movie",
                    title=str(newest.get("title") or "Untitled"),
                    sub=str(year) if year else "",
                    date=date,
                    url=external_url("movie", parse_guids(meta)),
                    stars=stars,
                    thumb=newest.get("thumb") or (meta or {}).get("thumb"),
                )
            )
            continue
        show_meta = lookup.get(_key_tail(newest.get("grandparentKey")))
        out.append(
            WatchGroup(
                kind="show",
                title=str(newest.get("grandparentTitle") or "Untitled"),
                sub=_episode_summary(members),
                date=date,
                url=external_url("show", parse_guids(show_meta)),
                stars=to_stars((show_meta or {}).get("userRating")) or None,
                count=len(members),
                thumb=newest.get("grandparentThumb") or (show_meta or {}).get("thumb"),
            )
        )
    return out


def _episode_summary(members: list[dict[str, Any]]) -> str:
    """Members are newest first."""
    if len(members) == 1:
        e = members[0]
        code = _ep_code(e.get("parentIndex"), e.get("index"))
        return " · ".join(p for p in (code, str(e.get("title") or "")) if p)
    numbered = [
        (s, n)
        for s, n in ((_int_or_none(m.get("parentIndex")), _int_or_none(m.get("index"))) for m in members)
        if s is not None and n is not None
    ]
    label = f"{len(members)} episodes"
    if not numbered:
        return label
    lo, hi = min(numbered), max(numbered)
    if lo == hi:
        return f"{label} · S{lo[0]:02d}E{lo[1]:02d}"
    if lo[0] == hi[0]:
        return f"{label} · S{lo[0]:02d}E{lo[1]:02d}–E{hi[1]:02d}"
    return f"{label} · S{lo[0]:02d}E{lo[1]:02d}–S{hi[0]:02d}E{hi[1]:02d}"


# --- stats ----------------------------------------------------------------------
def compute_stats(
    raw: RawData, ratings: list[RatedItem], tz: ZoneInfo, now: datetime
) -> dict[str, Any]:
    year = now.astimezone(tz).year
    year_start = int(datetime(year, 1, 1, tzinfo=tz).timestamp())

    millis = 0
    for e in raw.history:
        try:
            viewed = int(e.get("viewedAt") or 0)
        except (TypeError, ValueError):
            continue
        if viewed < year_start:
            continue
        meta = raw.meta.get(str(e.get("ratingKey")))
        millis += _int_or_none((meta or {}).get("duration")) or 0

    if raw.counts is not None:
        counts = raw.counts
    else:  # derive from whatever history we have
        movies = {e.get("ratingKey") for e in raw.history if e.get("type") == "movie"}
        eps = [e for e in raw.history if e.get("type") == "episode"]
        counts = {
            "movies": len(movies),
            "episodes": len({e.get("ratingKey") for e in eps}),
            "shows": len({e.get("grandparentKey") or e.get("grandparentTitle") for e in eps}),
        }

    histogram = [0] * 10  # index 0 = half a star ... 9 = five stars
    for item in ratings:
        idx = int(round(item.stars * 2)) - 1
        if 0 <= idx < 10:
            histogram[idx] += 1
    peak = max(histogram) or 1
    average = round(sum(i.stars for i in ratings) / len(ratings), 2) if ratings else None

    return {
        "movies": int(counts.get("movies", 0)),
        "shows": int(counts.get("shows", 0)),
        "episodes": int(counts.get("episodes", 0)),
        "ratings": len(ratings),
        "average": average,
        "year": year,
        "hours_this_year": round(millis / 3_600_000),
        "histogram": [
            {"stars": (i + 1) / 2, "count": c, "pct": round(c / peak * 100)}
            for i, c in enumerate(histogram)
        ],
    }


def build_site_data(
    raw: RawData, *, tz: ZoneInfo, now: datetime, recent_limit: int, top_limit: int
) -> SiteData:
    ratings = shape_ratings(raw, tz)
    return SiteData(
        stats=compute_stats(raw, ratings, tz, now),
        # recent_limit is the page size; extra cards feed the Movies / TV
        # filter and the Load more button.
        recent=group_history(raw.history, raw.meta, tz, recent_limit * 10),
        top_movies=top_rated(ratings, "movie", top_limit),
        top_shows=top_rated(ratings, "show", top_limit),
        ratings=ratings,
    )
