from __future__ import annotations

import math
from dataclasses import dataclass

RESOLUTION_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}

SUPPORTED_MARKETS = ["btc-updown", "eth-updown"]

SUPPORTED_RESOLUTIONS = list(RESOLUTION_SECONDS.keys())


@dataclass(frozen=True)
class Slug:
    market: str
    resolution: str
    timestamp: int

    @property
    def name(self) -> str:
        return f"{self.market}-{self.resolution}-{self.timestamp}"

    @property
    def filename(self) -> str:
        return f"{self.name}_poly_l2.json"


def interval_for_resolution(resolution: str) -> int:
    if resolution not in RESOLUTION_SECONDS:
        raise ValueError(
            f"Unknown resolution '{resolution}'. "
            f"Supported: {', '.join(SUPPORTED_RESOLUTIONS)}"
        )
    return RESOLUTION_SECONDS[resolution]


def round_to_interval(ts: int, interval: int) -> int:
    return (ts // interval) * interval


def generate_slugs(
    market: str,
    resolution: str,
    start_ts: int,
    end_ts: int,
) -> list[Slug]:
    interval = interval_for_resolution(resolution)
    start = round_to_interval(start_ts, interval)
    slugs: list[Slug] = []
    ts = start
    while ts < end_ts:
        slugs.append(Slug(market=market, resolution=resolution, timestamp=ts))
        ts += interval
    return slugs


def count_slugs(start_ts: int, end_ts: int, resolution: str) -> int:
    interval = interval_for_resolution(resolution)
    start = round_to_interval(start_ts, interval)
    end_rounded = round_to_interval(end_ts, interval)
    return max(0, (end_rounded - start) // interval)
