"""Publish to GitHub Pages by force-pushing one commit to the output repo.

A single orphan commit is pushed each time, so the repo never accumulates
poster blobs or a public change-by-change record of your viewing.

The token is handed to git through GIT_CONFIG_* environment variables: it is
never on a command line, in a remote URL or in any .git/config on disk.
"""

from __future__ import annotations

import base64
import logging
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from ..config import Settings
from .base import PublishError

log = logging.getLogger(__name__)

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubPagesPublisher:
    def __init__(self, settings: Settings) -> None:
        if not REPO_RE.match(settings.github_repo):
            raise PublishError("GITHUB_REPO must look like 'owner/name'")
        if not settings.github_token:
            raise PublishError("GITHUB_TOKEN is not set")
        self.settings = settings

    def _env(self) -> dict[str, str]:
        basic = base64.b64encode(
            f"x-access-token:{self.settings.github_token}".encode()
        ).decode()
        return {
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
        }

    def _scrub(self, text: str) -> str:
        token = self.settings.github_token
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        return text.replace(token, "***").replace(basic, "***")

    def _git(self, cwd: Path, *args: str) -> None:
        proc = subprocess.run(
            ["git", *args], cwd=cwd, env=self._env(), capture_output=True, text=True, timeout=600
        )
        if proc.returncode != 0:
            detail = self._scrub((proc.stderr or proc.stdout).strip())[-600:]
            raise PublishError(f"git {args[0]} failed: {detail}")

    def publish(self, site_dir: Path) -> None:
        s = self.settings
        with tempfile.TemporaryDirectory(prefix="plexboxd-publish-") as tmp:
            work = Path(tmp) / "repo"
            shutil.copytree(site_dir, work)
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            self._git(work, "init", "-q", "-b", s.github_branch)
            self._git(work, "add", "-A")
            self._git(
                work,
                "-c", f"user.name={s.git_author_name}",
                "-c", f"user.email={s.git_author_email}",
                "commit", "-q", "-m", f"Site update {stamp}",
            )
            self._git(
                work, "push", "--force", "-q",
                f"https://github.com/{s.github_repo}.git",
                f"HEAD:refs/heads/{s.github_branch}",
            )
        log.info("Published to github.com/%s (%s)", s.github_repo, s.github_branch)
