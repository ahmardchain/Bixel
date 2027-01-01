"""Settings. Everything comes from the environment or the kid profile file.

On a Sprite, each child has their own Sprite forked from the template, so
BIXEL_HOME holds exactly one child's data.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path

HOME = Path(os.environ.get("BIXEL_HOME", "/home/sprite/bixel-data"))
GATEWAY = os.environ.get("BIXEL_GATEWAY", "https://api.sprites.dev/v1/gateway")


def data_dir() -> Path:
    HOME.mkdir(parents=True, exist_ok=True)
    return HOME


@dataclass
class Kid:
    name: str = "Amina"
    age: int = 8
    grade: str = "Primary 3"
    reading_level: str = "simple words, short sentences"
    interests: list[str] = field(default_factory=lambda: ["animals", "football"])
    timezone: str = "Africa/Lagos"

    @classmethod
    def load(cls) -> "Kid":
        p = data_dir() / "kid.json"
        if p.exists():
            raw = json.loads(p.read_text())
            known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
            return cls(**known)
        return cls()

    def save(self) -> None:
        (data_dir() / "kid.json").write_text(json.dumps(asdict(self), indent=2))


def env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


MODEL = env("BIXEL_MODEL", "claude-sonnet-5-6")
PARENT_PIN = env("BIXEL_PARENT_PIN", "1234")
SECRET = env("BIXEL_SECRET", "change-me-on-each-sprite")
