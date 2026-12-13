from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


class LocalPublisher:
    """Publishes nothing; the built site just stays in DATA_DIR/site."""

    def publish(self, site_dir: Path) -> None:
        log.info("Local publisher: site left in %s", site_dir)
