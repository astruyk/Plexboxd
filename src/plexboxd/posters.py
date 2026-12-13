"""Download posters once, resize to WebP, and copy the used ones into the site.

Output filenames are a hash of the Plex thumb path, so no Plex key, path or
URL reaches the public site.
"""

from __future__ import annotations

import hashlib
import io
import logging
import shutil
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

log = logging.getLogger(__name__)

POSTER_SIZE = (300, 450)
AVATAR_SIZE = (192, 192)


def poster_name(thumb: str) -> str:
    return hashlib.sha256(thumb.encode("utf-8")).hexdigest()[:20] + ".webp"


def to_webp(data: bytes, size: tuple[int, int], *, crop_square: bool = False) -> bytes:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    if crop_square:
        side = min(img.size)
        left, top = (img.width - side) // 2, (img.height - side) // 2
        img = img.crop((left, top, left + side, top + side))
    img.thumbnail(size, Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=78, method=4)  # fresh encode: no EXIF carried over
    return buf.getvalue()


class PosterStore:
    def __init__(self, cache_dir: Path, fetch: Callable[[str], bytes | None]) -> None:
        self.cache_dir = cache_dir
        self.fetch = fetch
        self.used: set[str] = set()
        self._failed: set[str] = set()
        self.downloaded = 0
        cache_dir.mkdir(parents=True, exist_ok=True)

    def ensure(self, thumb: str | None) -> str | None:
        """Return the site-relative poster path, or None if unavailable."""
        if not thumb or thumb in self._failed:
            return None
        name = poster_name(thumb)
        target = self.cache_dir / name
        if not target.is_file():
            data = self.fetch(thumb)
            try:
                if not data:
                    raise ValueError("no data")
                target.write_bytes(to_webp(data, POSTER_SIZE))
                self.downloaded += 1
            except Exception as exc:  # noqa: BLE001 - one bad poster never fails a build
                log.debug("Poster skipped (%s)", type(exc).__name__)
                self._failed.add(thumb)
                return None
        self.used.add(name)
        return f"posters/{name}"

    def export(self, site_dir: Path) -> None:
        out = site_dir / "posters"
        out.mkdir(parents=True, exist_ok=True)
        for name in sorted(self.used):
            shutil.copyfile(self.cache_dir / name, out / name)

    def prune(self) -> int:
        """Drop cached posters this build did not use."""
        removed = 0
        for f in self.cache_dir.glob("*.webp"):
            if f.name not in self.used:
                f.unlink()
                removed += 1
        return removed
