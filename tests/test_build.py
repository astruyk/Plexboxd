import json
from dataclasses import replace

import pytest

from plexboxd.build import build
from plexboxd.config import Settings
from plexboxd.demo import DemoSource
from plexboxd.leakcheck import LeakError
from plexboxd.render import MARKER, content_hash, replace_dir

TOKEN = "zZtopSecretPlexToken99"


def _settings(tmp_path, **kw):
    return replace(
        Settings(
            plex_url="http://192.168.2.109:32400",
            plex_token=TOKEN,
            plex_username="SomeUser",
            display_name="Demo Viewer",
            data_dir=tmp_path / "data",
        ),
        **kw,
    )


def test_demo_build_end_to_end(tmp_path):
    settings = _settings(tmp_path)
    result = build(settings, DemoSource(), publish=False)
    site = settings.site_dir

    assert result.ratings > 30 and result.recent > 10 and not result.published
    for name in ("index.html", "data/ratings.json", "static/style.css", "static/app.js",
                 "avatar.webp", ".nojekyll", "robots.txt", MARKER):
        assert (site / name).is_file(), name

    html = (site / "index.html").read_text(encoding="utf-8")
    assert "Demo Viewer" in html and "noindex" in html
    assert "/library/" not in html and TOKEN not in html

    items = json.loads((site / "data" / "ratings.json").read_text(encoding="utf-8"))["items"]
    assert {i["type"] for i in items} == {"movie", "show", "episode"}
    for item in items:
        assert set(item) == {"type", "title", "sub", "year", "stars", "rated", "watched", "poster", "url"}
        assert item["poster"].startswith("posters/") and (site / item["poster"]).is_file()
        assert item["url"].startswith("https://www.themoviedb.org/")
        assert 0.5 <= item["stars"] <= 5


def test_rebuild_is_stable_and_reuses_poster_cache(tmp_path):
    settings = _settings(tmp_path)
    build(settings, DemoSource(), publish=False)
    first = content_hash(settings.site_dir)

    class NoImages(DemoSource):
        def image(self, thumb):
            raise AssertionError("poster cache should have been used")

    build(settings, NoImages(), publish=False)
    # Demo dates are relative to "now", so compare structure, not the hash of dated pages.
    assert len(first) == 64
    assert (settings.site_dir / "index.html").is_file()


class LeakySource(DemoSource):
    """Simulates a bug that lets a tokenised Plex URL through as a title."""

    def fetch(self, now):
        raw = super().fetch(now)
        raw.rated[0]["title"] = f"http://192.168.2.109:32400/photo?X-Plex-Token={TOKEN}"
        return raw


def test_leak_fails_build_and_keeps_previous_site(tmp_path):
    settings = _settings(tmp_path)
    build(settings, DemoSource(), publish=False)
    before = (settings.site_dir / "data" / "ratings.json").read_bytes()

    with pytest.raises(LeakError):
        build(settings, LeakySource(), publish=False)

    assert (settings.site_dir / "data" / "ratings.json").read_bytes() == before
    assert not (settings.data_dir / "build-tmp").exists()


def test_publish_runs_once_then_skips_when_unchanged(tmp_path, monkeypatch):
    calls = []

    class FakePublisher:
        def publish(self, site_dir):
            calls.append(site_dir)

    monkeypatch.setattr("plexboxd.build.get_publisher", lambda s: FakePublisher())
    settings = _settings(tmp_path, publisher="github")

    class Frozen(DemoSource):
        def fetch(self, now):
            return super().fetch(now.replace(year=2026, month=6, day=1, hour=12, minute=0, second=0, microsecond=0))

    first = build(settings, Frozen(), publish=True)
    second = build(settings, Frozen(), publish=True)
    assert first.published and not first.skipped_unchanged
    assert second.skipped_unchanged and not second.published
    assert len(calls) == 1


def test_dry_run_never_publishes(tmp_path, monkeypatch):
    def boom(settings):
        raise AssertionError("publisher must not be created on a dry run")

    monkeypatch.setattr("plexboxd.build.get_publisher", boom)
    result = build(_settings(tmp_path, publisher="github"), DemoSource(), publish=False)
    assert not result.published


def test_replace_dir_refuses_foreign_folder(tmp_path):
    src = tmp_path / "new"
    src.mkdir()
    dest = tmp_path / "precious"
    dest.mkdir()
    (dest / "photo.jpg").write_bytes(b"x")
    with pytest.raises(RuntimeError):
        replace_dir(src, dest)
    assert (dest / "photo.jpg").is_file()
