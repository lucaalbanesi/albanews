from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    raw: dict

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        path = Path(path or os.environ.get("ALBANEWS_CONFIG", ROOT / "config.yaml"))
        with open(path, encoding="utf-8") as f:
            return cls(yaml.safe_load(f))

    @property
    def sections(self) -> dict:
        return self.raw["sections"]

    @property
    def outlets(self) -> dict:
        return self.raw["outlets"]

    @property
    def feeds(self) -> list[dict]:
        return self.raw["feeds"]

    def edition(self, name: str) -> dict:
        return self.raw["editions"][name]

    @property
    def timezone(self) -> str:
        return self.raw.get("timezone", "Europe/Rome")

    @property
    def market_tick_res(self) -> list[re.Pattern]:
        return [re.compile(p, re.I) for p in self.raw.get("market_ticks", [])]

    @property
    def skip_res(self) -> list[re.Pattern]:
        return [re.compile(p, re.I) for p in self.raw.get("skip_patterns", [])]

    @property
    def ai(self) -> dict:
        ai = dict(self.raw.get("ai", {}))
        ai["model"] = os.environ.get("ALBANEWS_MODEL", ai.get("model"))
        return ai
