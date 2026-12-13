from __future__ import annotations

from pathlib import Path

from ..config import Settings
from .base import PublishError


class CloudflarePagesPublisher:
    """Placeholder for a Cloudflare Pages publisher.

    To implement: add Node + wrangler to the image, then run
    `wrangler pages deploy <site_dir> --project-name <name>` with
    CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID passed through the
    environment (never on the command line).
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def publish(self, site_dir: Path) -> None:
        raise PublishError("PUBLISHER=cloudflare is not implemented yet; use github or local")
