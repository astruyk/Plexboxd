from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from plexboxd.model import (
    RawData,
    build_site_data,
    compute_stats,
    external_url,
    group_history,
    parse_guids,
    shape_rated,
    shape_ratings,
    to_date,
    to_stars,
    top_rated,
)

TZ = ZoneInfo("America/Toronto")
NOW = datetime(2026, 12, 12, 18, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "raw,expected",
    [(10, 5.0), (9, 4.5), (1, 0.5), (7.0, 3.5), ("8.0", 4.0), (None, 0.0), (12, 5.0), ("x", 0.0)],
)
def test_to_stars(raw, expected):
    assert to_stars(raw) == expected


def test_parse_guids_ignores_unknown_schemes():
    meta = {"Guid": [{"id": "tmdb://603"}, {"id": "imdb://tt0133093"}, {"id": "plex://movie/abc"}]}
    assert parse_guids(meta) == {"tmdb": "603", "imdb": "tt0133093"}
    assert parse_guids(None) == {}


def test_external_urls():
    assert external_url("movie", {"tmdb": "603"}) == "https://www.themoviedb.org/movie/603"
    assert external_url("movie", {"imdb": "tt1"}) == "https://www.imdb.com/title/tt1/"
    assert external_url("movie", {}) is None
    assert external_url("show", {"tvdb": "5"}) == "https://www.thetvdb.com/dereferrer/series/5"
    assert (
        external_url("episode", {}, show_guids={"tmdb": "1396"}, season=2, episode=3)
        == "https://www.themoviedb.org/tv/1396/season/2/episode/3"
    )
    assert external_url("episode", {"imdb": "tt9"}, show_guids={}) == "https://www.imdb.com/title/tt9/"


def test_to_date_uses_configured_timezone():
    # 03:30 UTC on Jan 1 is still Dec 31 in Toronto.
    ts = int(datetime(2026, 1, 1, 3, 30, tzinfo=timezone.utc).timestamp())
    assert to_date(ts, TZ) == "2025-12-31"
    assert to_date(None, TZ) is None


def test_shape_rated_movie_and_public_fields():
    meta = {
        "ratingKey": "42", "type": "movie", "title": "The Matrix", "year": 1999,
        "userRating": 9.0, "lastRatedAt": 1760000000, "lastViewedAt": 1766681639,
        "thumb": "/library/metadata/42/thumb/1", "Guid": [{"id": "tmdb://603"}],
        "Media": [{"Part": [{"file": "/mnt/user/media/Movies/The Matrix.mkv"}]}],
        "librarySectionTitle": "Movies",
    }
    item = shape_rated(meta, {}, TZ)
    assert item.stars == 4.5 and item.kind == "movie"
    assert item.watched == "2025-12-25"
    public = item.public()
    assert set(public) == {"type", "title", "sub", "year", "stars", "rated", "watched", "poster", "url"}
    flat = repr(public)
    assert "/library/" not in flat and "/mnt/" not in flat and "42" not in flat


def test_shape_rated_episode_links_through_show():
    ep = {
        "type": "episode", "title": "Ozymandias", "userRating": 10, "grandparentTitle": "Breaking Bad",
        "grandparentRatingKey": "7", "parentIndex": 5, "index": 14, "grandparentThumb": "/t/7",
        "originallyAvailableAt": "2013-09-15",
    }
    item = shape_rated(ep, {"7": {"Guid": [{"id": "tmdb://1396"}]}}, TZ)
    assert item.sub == "Breaking Bad · S05E14"
    assert item.year == 2013
    assert item.url.endswith("/tv/1396/season/5/episode/14")
    assert item.thumb == "/t/7"


def test_unrated_and_unknown_types_are_dropped():
    raw = RawData(rated=[
        {"type": "movie", "title": "A", "userRating": 0},
        {"type": "artist", "title": "B", "userRating": 8},
        {"type": "movie", "title": "C", "userRating": 6, "lastRatedAt": 5},
    ])
    assert [i.title for i in shape_ratings(raw, TZ)] == ["C"]


def test_top_rated_orders_by_stars_then_recency():
    raw = RawData(rated=[
        {"type": "movie", "title": "Old five", "userRating": 10, "lastRatedAt": 1},
        {"type": "movie", "title": "New five", "userRating": 10, "lastRatedAt": 9},
        {"type": "movie", "title": "Four", "userRating": 8, "lastRatedAt": 99},
        {"type": "show", "title": "Show", "userRating": 10, "lastRatedAt": 50},
    ])
    top = top_rated(shape_ratings(raw, TZ), "movie", 2)
    assert [i.title for i in top] == ["New five", "Old five"]


def _ep(show, key, season, number, ts):
    return {
        "type": "episode", "title": f"E{number}", "ratingKey": f"{key}{season}{number}",
        "grandparentTitle": show, "grandparentKey": f"/library/metadata/{key}",
        "parentIndex": season, "index": number, "viewedAt": ts,
    }


def test_group_history_merges_consecutive_episodes_only():
    entries = [
        _ep("Severance", 10, 1, 3, 900),
        _ep("Severance", 10, 1, 2, 800),
        _ep("Severance", 10, 1, 1, 700),
        {"type": "movie", "title": "Alien", "ratingKey": "5", "viewedAt": 600, "year": 1979},
        _ep("Severance", 10, 2, 1, 500),
        _ep("Andor", 11, 1, 12, 400),
        _ep("Andor", 11, 2, 1, 300),
    ]
    lookup = {"5": {"Guid": [{"id": "tmdb://348"}], "userRating": 9, "year": 1979}}
    groups = group_history(entries, lookup, TZ, limit=50)
    assert [(g.title, g.count) for g in groups] == [
        ("Severance", 3), ("Alien", 1), ("Severance", 1), ("Andor", 2),
    ]
    assert groups[0].sub == "3 episodes · S01E01–E03"
    assert groups[1].url == "https://www.themoviedb.org/movie/348" and groups[1].stars == 4.5
    assert groups[2].sub == "S02E01 · E1"
    assert groups[3].sub == "2 episodes · S01E12–S02E01"


def test_group_history_respects_limit():
    entries = [
        {"type": "movie", "title": f"M{i}", "ratingKey": str(i), "viewedAt": 1000 - i}
        for i in range(10)
    ]
    assert len(group_history(entries, {}, TZ, limit=4)) == 4


def test_stats_watch_time_counts_only_this_year():
    this_year = int(datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp())
    last_year = int(datetime(2025, 6, 1, tzinfo=timezone.utc).timestamp())
    raw = RawData(
        history=[
            {"type": "movie", "ratingKey": "1", "viewedAt": this_year},
            {"type": "movie", "ratingKey": "2", "viewedAt": last_year},
            {"type": "movie", "ratingKey": "gone", "viewedAt": this_year},
        ],
        meta={"1": {"duration": 2 * 3_600_000}, "2": {"duration": 5 * 3_600_000}},
        counts={"movies": 7, "shows": 3, "episodes": 40},
    )
    stats = compute_stats(raw, [], TZ, NOW)
    assert stats["hours_this_year"] == 2
    assert (stats["movies"], stats["shows"], stats["episodes"]) == (7, 3, 40)
    assert stats["year"] == 2026 and stats["average"] is None


def test_stats_histogram_and_average():
    raw = RawData(rated=[
        {"type": "movie", "title": "A", "userRating": 10},
        {"type": "movie", "title": "B", "userRating": 10},
        {"type": "movie", "title": "C", "userRating": 5},
    ])
    data = build_site_data(raw, tz=TZ, now=NOW, recent_limit=5, top_limit=5)
    histogram = data.stats["histogram"]
    assert histogram[9] == {"stars": 5.0, "count": 2, "pct": 100}
    assert histogram[4]["count"] == 1
    assert data.stats["average"] == pytest.approx(4.17)
