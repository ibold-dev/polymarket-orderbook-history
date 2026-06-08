from __future__ import annotations

import json
import os


class Checkpoint:
    def __init__(self, market: str, resolution: str, start_ts: int, end_ts: int):
        self.market = market
        self.resolution = resolution
        self.start_ts = start_ts
        self.end_ts = end_ts
        self.last_completed_ts: int = start_ts
        self.failed: list[int] = []

    @property
    def _filename(self) -> str:
        safe = f"{self.market}-{self.resolution}".replace("/", "_")
        return f".checkpoint_{safe}.json"

    @property
    def path(self) -> str:
        return self._filename

    def save(self, data_dir: str = ".") -> str:
        path = os.path.join(data_dir, self._filename)
        payload = {
            "market": self.market,
            "resolution": self.resolution,
            "start_ts": self.start_ts,
            "end_ts": self.end_ts,
            "last_completed_ts": self.last_completed_ts,
            "failed": self.failed,
        }
        with open(path, "w") as f:
            json.dump(payload, f)
        return path

    @classmethod
    def load(cls, data_dir: str, market: str, resolution: str) -> Checkpoint | None:
        safe = f"{market}-{resolution}".replace("/", "_")
        path = os.path.join(data_dir, f".checkpoint_{safe}.json")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            payload = json.load(f)
        cp = cls(
            market=payload["market"],
            resolution=payload["resolution"],
            start_ts=payload["start_ts"],
            end_ts=payload["end_ts"],
        )
        cp.last_completed_ts = payload["last_completed_ts"]
        cp.failed = payload.get("failed", [])
        return cp

    def clear(self, data_dir: str = "."):
        path = os.path.join(data_dir, self._filename)
        if os.path.exists(path):
            os.remove(path)
