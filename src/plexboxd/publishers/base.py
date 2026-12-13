from __future__ import annotations

from pathlib import Path
from typing import Protocol


class PublishError(Exception):
    pass


class Publisher(Protocol):
    def publish(self, site_dir: Path) -> None:
        """Upload the finished, leak-checked site. Raise PublishError on failure."""
        ...
