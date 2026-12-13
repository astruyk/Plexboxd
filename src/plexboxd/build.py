"""The build pipeline: fetch -> model -> posters -> render -> leak check -> publish."""

from __future__ import annotations

import logging
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import leakcheck, reviews
from .config import Settings
from .model import build_site_data
from .posters import AVATAR_SIZE, PosterStore, to_webp
from .publishers import get_publisher
from .render import content_hash, render_site, replace_dir
from .sources import Source

log = logging.getLogger(__name__)


@dataclass
class BuildResult:
    ratings: int
    recent: int
    published: bool
    skipped_unchanged: bool
    seconds: float


def build(settings: Settings, source: Source, *, publish: bool) -> BuildResult:
    started = time.monotonic()
    now = datetime.now(timezone.utc)
    tz = ZoneInfo(settings.timezone)

    log.info("Build started")
    raw = source.fetch(now)
    data = build_site_data(
        raw, tz=tz, now=now, recent_limit=settings.recent_limit, top_limit=settings.top_limit
    )

    if settings.enable_reviews:
        reviews.attach_reviews(settings, data)  # fail-soft, never raises

    posters = PosterStore(settings.cache_dir / "posters", source.image)
    for item in data.all_with_thumbs():
        item.poster = posters.ensure(item.thumb)
    missing = sum(1 for i in data.all_with_thumbs() if not i.poster)
    log.info(
        "Posters: %d in use, %d newly downloaded, %d items without one",
        len(posters.used), posters.downloaded, missing,
    )

    avatar = None
    if settings.show_avatar and raw.avatar:
        try:
            avatar = to_webp(raw.avatar, AVATAR_SIZE, crop_square=True)
        except Exception as exc:  # noqa: BLE001
            log.warning("Avatar could not be processed (%s)", type(exc).__name__)

    tmp = settings.data_dir / "build-tmp"
    if tmp.exists():
        shutil.rmtree(tmp)  # our own scratch dir, recreated every build
    render_site(data, tmp, settings, has_avatar=avatar is not None, now=now)
    posters.export(tmp)
    if avatar:
        (tmp / "avatar.webp").write_bytes(avatar)

    extra = [*settings.leak_extra]
    if settings.plex_host and settings.plex_host not in ("localhost", "plex"):
        extra.append(settings.plex_host)
    try:
        leakcheck.assert_clean(tmp, settings.secrets(), extra)
    except leakcheck.LeakError:
        shutil.rmtree(tmp, ignore_errors=True)
        log.error("Leak check FAILED; nothing was written or published")
        raise
    log.info("Leak check passed")

    replace_dir(tmp, settings.site_dir)
    posters.prune()
    log.info("Site written to %s", settings.site_dir)

    published = skipped = False
    if publish and settings.publisher != "local":
        digest = content_hash(settings.site_dir)
        state = settings.state_dir / f"published-{settings.publisher}.hash"
        if state.is_file() and state.read_text(encoding="utf-8").strip() == digest:
            skipped = True
            log.info("No changes since last publish; skipping")
        else:
            get_publisher(settings).publish(settings.site_dir)
            state.parent.mkdir(parents=True, exist_ok=True)
            state.write_text(digest, encoding="utf-8")
            published = True

    result = BuildResult(
        ratings=len(data.ratings),
        recent=len(data.recent),
        published=published,
        skipped_unchanged=skipped,
        seconds=round(time.monotonic() - started, 1),
    )
    log.info(
        "Build finished in %ss: %d ratings, %d recent items%s",
        result.seconds, result.ratings, result.recent,
        ", published" if published else "",
    )
    return result
