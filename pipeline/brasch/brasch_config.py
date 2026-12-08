"""Shared paths, private-config loading and the daily index rule for the Brasch variant.

The hosting base URL (BRASCH_HOST) and the unlisted path (BRASCH_PATH) are private.
They come from the environment, or from the gitignored `pipeline/brasch/.env`
(override its location with BRASCH_ENV_FILE). They are never committed.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CURATION = HERE / "curation.json"
BUILD = REPO / "build" / "brasch"
SOURCES = BUILD / "sources"
SITE = BUILD / "site"
DEFAULT_ENV_FILE = HERE / ".env"

ARTIST = "Studio Brasch (Anders Brasch-Willumsen)"
MUSEUM = "X @studio_brasch"
SERIES_FACT = (
    "From Yohaku, Studio Brasch's personal series of digital floral compositions: "
    "flowers and broad brushstroke ribbons arranged like ikebana."
)

PLACEHOLDER_HOST = "https://example.vercel.app"  # the .env.example value
PATH_RE = re.compile(r"^b-[0-9a-fA-F]{32,}$")


class ConfigError(SystemExit):
    """Raised (as a SystemExit, so scripts stop loudly) when private config is missing or bad."""


@dataclass(frozen=True)
class Config:
    host: str  # https base URL, no trailing slash
    path: str  # e.g. b-<32+ hex>

    @property
    def base_url(self) -> str:
        return f"{self.host}/{self.path}"

    @property
    def manifest_url(self) -> str:
        return f"{self.base_url}/manifest.json"


def read_env_file(path: Path) -> dict[str, str]:
    """Minimal KEY=VALUE parser (comments, blank lines, optional quotes, optional `export`)."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        out[key] = val
    return out


def load_config(env: dict[str, str] | None = None) -> Config:
    """Read BRASCH_HOST / BRASCH_PATH from the environment (winning) or the private env file."""
    env = dict(os.environ if env is None else env)
    env_file = Path(env.get("BRASCH_ENV_FILE") or DEFAULT_ENV_FILE)
    merged = {**read_env_file(env_file), **{k: v for k, v in env.items() if v}}
    host = (merged.get("BRASCH_HOST") or "").strip().rstrip("/")
    path = (merged.get("BRASCH_PATH") or "").strip().strip("/")
    if not host or not path:
        raise ConfigError(
            "BRASCH_HOST and BRASCH_PATH must be set (environment or pipeline/brasch/.env; "
            "see pipeline/brasch/.env.example). Refusing to run."
        )
    if not PATH_RE.match(path):
        raise ConfigError(
            "BRASCH_PATH must be 'b-' followed by at least 32 hex characters. Refusing to run."
        )
    if not host.startswith("https://"):
        raise ConfigError("BRASCH_HOST must start with https://. Refusing to run.")
    if host == PLACEHOLDER_HOST:
        raise ConfigError("BRASCH_HOST is still the .env.example placeholder. Refusing to run.")
    return Config(host=host, path=path)


def load_curation(path: Path = CURATION) -> list[dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    items = doc["items"]
    if not items:
        raise SystemExit("curation.json has no items")
    return items


def source_path(index: int, item: dict) -> Path:
    return SOURCES / f"{index}_{item['media']}"


def daily_index(day: dt.date, count: int) -> int:
    """The shortcut's rule: 1-based day of year (format "D") mod count."""
    return day.timetuple().tm_yday % count
