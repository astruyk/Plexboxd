"""Deterministic sample data in Plex's JSON shape, for previewing the design
and for tests. No Plex server or network needed."""

from __future__ import annotations

import hashlib
import io
from datetime import datetime, timedelta

from PIL import Image, ImageDraw

from .model import RawData

# (title, year, tmdb id, userRating 0-10, minutes)
MOVIES = [
    ("The Matrix", 1999, 603, 10, 136), ("Fight Club", 1999, 550, 9, 139),
    ("Inception", 2010, 27205, 8, 148), ("Interstellar", 2014, 157336, 9, 169),
    ("Parasite", 2019, 496243, 10, 133), ("Spirited Away", 2001, 129, 10, 125),
    ("The Godfather", 1972, 238, 10, 175), ("Pulp Fiction", 1994, 680, 9, 154),
    ("The Dark Knight", 2008, 155, 9, 152), ("Mad Max: Fury Road", 2015, 76341, 10, 121),
    ("Arrival", 2016, 329865, 9, 116), ("Whiplash", 2014, 244786, 9, 107),
    ("Blade Runner 2049", 2017, 335984, 8, 164), ("Dune", 2021, 438631, 8, 155),
    ("Everything Everywhere All at Once", 2022, 545611, 7, 140),
    ("The Grand Budapest Hotel", 2014, 120467, 8, 100), ("Alien", 1979, 348, 9, 117),
    ("Jurassic Park", 1993, 329, 8, 127), ("The Social Network", 2010, 37799, 7, 121),
    ("Her", 2013, 152601, 6, 126), ("Gladiator", 2000, 98, 7, 155),
    ("Knives Out", 2019, 546554, 7, 131), ("Oppenheimer", 2023, 872585, 8, 181),
    ("Tenet", 2020, 577922, 5, 150), ("The Lighthouse", 2019, 503919, 6, 109),
    ("Cats", 2019, 536869, 1, 110), ("Morbius", 2022, 526896, 3, 104),
]
# (title, year, tmdb id, userRating or None)
SHOWS = [
    ("Breaking Bad", 2008, 1396, 10), ("Severance", 2022, 95396, 9),
    ("The Wire", 2002, 1438, 10), ("Chernobyl", 2019, 87108, 10),
    ("Succession", 2018, 76331, 9), ("The Bear", 2022, 136315, 8),
    ("Andor", 2022, 83867, 9), ("Fargo", 2014, 60622, 8),
]


def _movie(i: int, row: tuple, now: datetime) -> dict:
    title, year, tmdb, rating, minutes = row
    return {
        "ratingKey": str(100 + i), "type": "movie", "title": title, "year": year,
        "userRating": float(rating), "duration": minutes * 60_000,
        "lastRatedAt": int((now - timedelta(days=3 * i + 1, hours=i)).timestamp()),
        "thumb": f"/library/metadata/{100 + i}/thumb/1700000000",
        "Guid": [{"id": f"tmdb://{tmdb}"}], "viewCount": 1,
        "lastViewedAt": int((now - timedelta(days=11 * ((i * 7) % 27) + 2)).timestamp()),
    }


def _show(i: int, row: tuple, now: datetime) -> dict:
    title, year, tmdb, rating = row
    return {
        "ratingKey": str(500 + i), "type": "show", "title": title, "year": year,
        "userRating": float(rating),
        "lastRatedAt": int((now - timedelta(days=7 * i + 2)).timestamp()),
        "thumb": f"/library/metadata/{500 + i}/thumb/1700000000",
        "Guid": [{"id": f"tmdb://{tmdb}"}], "viewedLeafCount": 20,
        "lastViewedAt": int((now - timedelta(days=13 * ((i * 3) % 8) + 1)).timestamp()),
    }


def demo_raw(now: datetime) -> RawData:
    movies = [_movie(i, r, now) for i, r in enumerate(MOVIES)]
    shows = [_show(i, r, now) for i, r in enumerate(SHOWS)]
    meta = {m["ratingKey"]: m for m in [*movies, *shows]}

    episodes, history = [], []
    ep_key = 1000

    def episode(show: dict, season: int, number: int) -> dict:
        nonlocal ep_key
        ep_key += 1
        ep = {
            "ratingKey": str(ep_key), "type": "episode", "title": f"Chapter {number}",
            "grandparentTitle": show["title"], "grandparentRatingKey": show["ratingKey"],
            "grandparentKey": f"/library/metadata/{show['ratingKey']}",
            "grandparentThumb": show["thumb"], "parentIndex": season, "index": number,
            "originallyAvailableAt": f"{show['year']}-01-0{number}", "duration": 48 * 60_000,
            "Guid": [{"id": f"tmdb://{9000 + ep_key}"}],
        }
        meta[ep["ratingKey"]] = ep
        return ep

    # A few rated episodes.
    for n, (show_idx, rating) in enumerate([(0, 10), (1, 9), (3, 10), (6, 8)]):
        ep = episode(shows[show_idx], 1, n + 1)
        ep["userRating"] = float(rating)
        ep["lastRatedAt"] = int((now - timedelta(days=5 * n + 4)).timestamp())
        episodes.append(ep)

    # History, newest first: binge runs interleaved with movies.
    when = now - timedelta(hours=3)

    def watched(item: dict) -> None:
        nonlocal when
        entry = {k: item[k] for k in (
            "ratingKey", "type", "title", "thumb", "grandparentTitle", "grandparentKey",
            "grandparentThumb", "parentIndex", "index", "originallyAvailableAt", "year",
        ) if k in item}
        entry.update(viewedAt=int(when.timestamp()), accountID=1, librarySectionID="1")
        history.append(entry)
        when -= timedelta(hours=7)

    plan = [("s", 1, 3), ("m", 22), ("s", 6, 2), ("m", 13), ("m", 4), ("s", 5, 1),
            ("m", 10), ("s", 0, 4), ("m", 0), ("m", 15), ("s", 4, 2), ("m", 21),
            ("m", 9), ("s", 3, 5), ("m", 5), ("m", 16), ("m", 25), ("s", 7, 3)]
    for step in plan:
        if step[0] == "m":
            watched(movies[step[1]])
        else:
            show = shows[step[1]]
            for number in range(step[2], 0, -1):  # newest episode first
                watched(episode(show, 2, number))

    return RawData(
        rated=[*movies, *shows, *episodes],
        history=history,
        meta=meta,
        counts={"movies": 412, "shows": 58, "episodes": 2140},
        avatar=_placeholder("avatar", (256, 256), label=""),
    )


def _placeholder(seed: str, size: tuple[int, int], label: str) -> bytes:
    h = hashlib.sha256(seed.encode()).digest()
    top = (40 + h[0] % 120, 40 + h[1] % 120, 40 + h[2] % 120)
    bottom = (top[0] // 4, top[1] // 4, top[2] // 4)
    w, ht = size
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    for y in range(ht):
        t = y / max(1, ht - 1)
        draw.line(
            [(0, y), (w, y)],
            fill=tuple(int(top[c] + (bottom[c] - top[c]) * t) for c in range(3)),
        )
    if label:
        draw.text((16, ht - 40), label[:28], fill=(235, 235, 235))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class DemoSource:
    def fetch(self, now: datetime) -> RawData:
        self._titles = {}
        raw = demo_raw(now)
        for m in raw.meta.values():
            if m.get("thumb"):
                self._titles[m["thumb"]] = m.get("title", "")
        return raw

    def image(self, thumb: str) -> bytes | None:
        return _placeholder(thumb, (300, 450), self._titles.get(thumb, ""))

    def close(self) -> None:
        pass
