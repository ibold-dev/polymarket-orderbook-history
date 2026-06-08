from __future__ import annotations

import math
import time
from dataclasses import dataclass

RESOLUTION_SECONDS = {
    "5m": 300,
    "15m": 900,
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
        return f"{self.name}_poly_l2.parquet"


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


def iterate_slugs(
    market: str,
    resolution: str,
    start_ts: int,
    end_ts: int,
):
    """Generator that yields slugs one at a time without building a full list."""
    interval = interval_for_resolution(resolution)
    ts = round_to_interval(start_ts, interval)
    while ts < end_ts:
        yield Slug(market=market, resolution=resolution, timestamp=ts)
        ts += interval


def count_slugs(start_ts: int, end_ts: int, resolution: str) -> int:
    interval = interval_for_resolution(resolution)
    start = round_to_interval(start_ts, interval)
    end_rounded = round_to_interval(end_ts, interval)
    return max(0, (end_rounded - start) // interval)


def safe_cap_end(end_ts: int, resolution: str) -> int:
    """Cap end timestamp to avoid requesting live/unsettled markets.

    Buffer = 3x the resolution period (e.g. 5m → 15min, 15m → 45min).
    """
    interval = interval_for_resolution(resolution)
    now = int(time.time())
    cutoff = now - interval * 3
    return min(end_ts, cutoff)


def buffer_for_resolution(resolution: str) -> int:
    return interval_for_resolution(resolution) * 3
