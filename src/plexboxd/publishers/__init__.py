"""Pluggable publishers. Add a module, register it in get_publisher()."""

from __future__ import annotations

from ..config import ConfigError, Settings
from .base import Publisher


def get_publisher(settings: Settings) -> Publisher:
    if settings.publisher == "github":
        from .github_pages import GitHubPagesPublisher

        return GitHubPagesPublisher(settings)
    if settings.publisher == "cloudflare":
        from .cloudflare import CloudflarePagesPublisher

        return CloudflarePagesPublisher(settings)
    if settings.publisher == "local":
        from .local import LocalPublisher

        return LocalPublisher()
    raise ConfigError(f"Unknown PUBLISHER '{settings.publisher}'")


__all__ = ["Publisher", "get_publisher"]
