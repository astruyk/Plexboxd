"""Settings, read from environment variables (optionally via a local .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.parse import urlparse


class ConfigError(Exception):
    pass


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    return int(value)


def _list(value: str | None) -> tuple[str, ...]:
    return tuple(s.strip() for s in (value or "").split(",") if s.strip())


def load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal .env loader for local runs. Real env vars win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class Settings:
    plex_url: str = ""
    plex_token: str = ""
    plex_username: str = ""
    plex_account_id: int | None = None
    plex_libraries: tuple[str, ...] = ()

    site_title: str = "Plexboxd"
    display_name: str = ""
    show_avatar: bool = True
    avatar_url: str = ""
    allow_indexing: bool = False
    timezone: str = "America/Toronto"
    recent_limit: int = 50
    top_limit: int = 12

    data_dir: Path = Path("data")

    rebuild_interval_minutes: int = 60
    debounce_seconds: int = 60
    webhook_enabled: bool = True
    webhook_port: int = 8765
    webhook_secret: str = ""

    publisher: str = "local"
    github_repo: str = ""
    github_branch: str = "main"
    github_token: str = ""
    custom_domain: str = ""
    git_author_name: str = "Plexboxd"
    git_author_email: str = "plexboxd@users.noreply.github.com"

    enable_reviews: bool = False
    leak_extra: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        e = os.environ if env is None else env
        account = e.get("PLEX_ACCOUNT_ID", "").strip()
        return cls(
            plex_url=e.get("PLEX_URL", "").strip().rstrip("/"),
            plex_token=e.get("PLEX_TOKEN", "").strip(),
            plex_username=e.get("PLEX_USERNAME", "").strip(),
            plex_account_id=int(account) if account else None,
            plex_libraries=_list(e.get("PLEX_LIBRARIES")),
            site_title=e.get("SITE_TITLE", "").strip() or "Plexboxd",
            display_name=e.get("DISPLAY_NAME", "").strip(),
            show_avatar=_bool(e.get("SHOW_AVATAR"), True),
            avatar_url=e.get("AVATAR_URL", "").strip(),
            allow_indexing=_bool(e.get("ALLOW_INDEXING"), False),
            timezone=e.get("TZ", "").strip() or "America/Toronto",
            recent_limit=_int(e.get("RECENT_LIMIT"), 50),
            top_limit=_int(e.get("TOP_LIMIT"), 12),
            data_dir=Path(e.get("DATA_DIR", "").strip() or "data"),
            rebuild_interval_minutes=max(1, _int(e.get("REBUILD_INTERVAL_MINUTES"), 60)),
            debounce_seconds=max(0, _int(e.get("DEBOUNCE_SECONDS"), 60)),
            webhook_enabled=_bool(e.get("WEBHOOK_ENABLED"), True),
            webhook_port=_int(e.get("WEBHOOK_PORT"), 8765),
            webhook_secret=e.get("WEBHOOK_SECRET", "").strip(),
            publisher=(e.get("PUBLISHER", "").strip() or "local").lower(),
            github_repo=e.get("GITHUB_REPO", "").strip(),
            github_branch=e.get("GITHUB_BRANCH", "").strip() or "main",
            github_token=e.get("GITHUB_TOKEN", "").strip(),
            custom_domain=e.get("CUSTOM_DOMAIN", "").strip(),
            git_author_name=e.get("GIT_AUTHOR_NAME", "").strip() or "Plexboxd",
            git_author_email=e.get("GIT_AUTHOR_EMAIL", "").strip()
            or "plexboxd@users.noreply.github.com",
            enable_reviews=_bool(e.get("ENABLE_REVIEWS"), False),
            leak_extra=_list(e.get("LEAK_EXTRA_PATTERNS")),
        )

    # --- derived paths ------------------------------------------------------
    @property
    def site_dir(self) -> Path:
        return self.data_dir / "site"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def state_dir(self) -> Path:
        return self.data_dir / "state"

    @property
    def plex_host(self) -> str:
        return (urlparse(self.plex_url).hostname or "") if self.plex_url else ""

    def secrets(self) -> dict[str, str]:
        """Label -> value for everything that must never be output or logged."""
        return {
            label: value
            for label, value in {
                "PLEX_TOKEN": self.plex_token,
                "GITHUB_TOKEN": self.github_token,
                "WEBHOOK_SECRET": self.webhook_secret,
            }.items()
            if value
        }

    def validate(self, *, need_plex: bool, need_publisher: bool) -> None:
        missing: list[str] = []
        if need_plex:
            if not self.plex_url:
                missing.append("PLEX_URL")
            if not self.plex_token:
                missing.append("PLEX_TOKEN")
            if not self.plex_username and self.plex_account_id is None:
                missing.append("PLEX_USERNAME (or PLEX_ACCOUNT_ID)")
        if need_publisher and self.publisher == "github":
            if not self.github_repo:
                missing.append("GITHUB_REPO")
            if not self.github_token:
                missing.append("GITHUB_TOKEN")
        if missing:
            raise ConfigError("Missing required settings: " + ", ".join(missing))
        if self.publisher not in {"github", "local", "cloudflare"}:
            raise ConfigError(f"Unknown PUBLISHER '{self.publisher}'")
