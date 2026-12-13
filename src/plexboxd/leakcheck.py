"""Build-time gate: fail if the generated site contains anything private.

Runs over every file in the output directory before anything is published.
Findings name the file and the rule, never the secret value itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

# Checked in every file, case-insensitively.
LITERAL_RULES: dict[str, str] = {
    "x-plex-token": "X-Plex-Token",
    "192.168.": "private IP (192.168.x.x)",
    "plex.direct": "plex.direct URL",
    "/library/metadata": "Plex library path",
    "/library/sections": "Plex library path",
    ".ts.net": "Tailscale hostname",
}

# Checked in text files only (random bytes in images could match by chance).
TEXT_SUFFIXES = {".html", ".htm", ".js", ".css", ".json", ".txt", ".xml", ".svg", ".map", ""}
PRIVATE_IP = re.compile(
    rb"(?<![\d.])("
    rb"10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    rb"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
    rb"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}"
    rb")(?![\d.])"
)
MIN_SECRET_LEN = 6


class LeakError(Exception):
    def __init__(self, findings: list["Finding"]) -> None:
        self.findings = findings
        lines = "\n".join(f"  {f.file}: {f.rule}" for f in findings[:50])
        super().__init__(f"Leak check failed with {len(findings)} finding(s):\n{lines}")


@dataclass(frozen=True)
class Finding:
    file: str
    rule: str


def scan(
    site_dir: Path,
    secrets: Mapping[str, str] | None = None,
    extra: Iterable[str] = (),
) -> list[Finding]:
    needles: dict[bytes, str] = {k.encode(): v for k, v in LITERAL_RULES.items()}
    for label, value in (secrets or {}).items():
        if value and len(value) >= MIN_SECRET_LEN:
            needles[value.lower().encode()] = f"secret {label}"
    for value in extra:
        if value:
            needles[value.lower().encode()] = "configured private pattern"

    findings: list[Finding] = []
    for path in sorted(p for p in site_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(site_dir).as_posix()
        data = path.read_bytes().lower()
        for needle, rule in needles.items():
            if needle in data:
                findings.append(Finding(rel, rule))
        if path.suffix.lower() in TEXT_SUFFIXES and PRIVATE_IP.search(data):
            findings.append(Finding(rel, "private or tailnet IP address"))
    return findings


def assert_clean(
    site_dir: Path,
    secrets: Mapping[str, str] | None = None,
    extra: Iterable[str] = (),
) -> None:
    findings = scan(site_dir, secrets, extra)
    if findings:
        raise LeakError(findings)
