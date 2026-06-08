from __future__ import annotations

import asyncio
import io
import json
import os
import time
from pathlib import Path

import httpx
import pandas as pd

from src.checkpoint import Checkpoint
from src.config import get_api_key, get_api_url, get_data_dir, get_rate_limit
from src.rate_limiter import TokenBucket
from src.slug import Slug, generate_slugs, safe_cap_end


class FetchStats:
    def __init__(self):
        self.downloaded = 0
        self.skipped = 0
        self.not_found = 0
        self.failed = 0
        self.errors: list[str] = []
        self.total = 0
        self.start_time = 0.0
        self.current_slug: str = ""

    @property
    def elapsed(self) -> float:
        return time.time() - self.start_time if self.start_time else 0.0

    @property
    def completed(self) -> int:
        return self.downloaded + self.skipped + self.not_found

    def to_dict(self) -> dict:
        return {
            "downloaded": self.downloaded,
            "skipped": self.skipped,
            "not_found": self.not_found,
            "failed": self.failed,
            "total": self.total,
            "completed": self.completed,
            "elapsed": self.elapsed,
            "current_slug": self.current_slug,
        }


async def fetch_slug_data(
    client: httpx.AsyncClient,
    slug: Slug,
    data_type: str,
    data_dir: str,
    api_key: str,
    stats: FetchStats,
    bucket: TokenBucket,
    semaphore: asyncio.Semaphore,
) -> bool:
    market_dir = os.path.join(data_dir, slug.market, slug.resolution)
    os.makedirs(market_dir, exist_ok=True)
    output_path = os.path.join(market_dir, slug.filename)

    if os.path.exists(output_path):
        stats.skipped += 1
        return True

    stats.current_slug = slug.name
    url = get_api_url(data_type, slug.name)

    async with semaphore:
        await bucket.acquire()

        for attempt in range(3):
            try:
                response = await client.get(url)
                if response.status_code == 404:
                    stats.not_found += 1
                    return True

                if response.status_code == 401 or response.status_code == 403:
                    stats.failed += 1
                    stats.errors.append(f"{slug.name}: HTTP {response.status_code} — check your API key")
                    return False

                if response.status_code == 429:
                    wait = 10 * (2 ** attempt)
                    await asyncio.sleep(wait)
                    continue

                response.raise_for_status()

                content = response.content
                if len(content) == 0:
                    stats.not_found += 1
                    return True

                df = pd.read_parquet(
                    io.BytesIO(content),
                    engine="pyarrow",
                )
                df.to_json(output_path, orient="records", indent=2)
                stats.downloaded += 1
                return True

            except Exception as e:
                if attempt < 2:
                    await asyncio.sleep(2 ** attempt)
                else:
                    stats.failed += 1
                    stats.errors.append(f"{slug.name}: {e}")
                    return False

        return False


async def fetch_range(
    market: str,
    resolution: str,
    start_ts: int,
    end_ts: int,
    data_type: str = "poly_l2",
    data_dir: str | None = None,
    rate_limit: float | None = None,
    on_progress=None,
) -> FetchStats:
    if data_dir is None:
        data_dir = get_data_dir()
    if rate_limit is None:
        rate_limit = get_rate_limit()

    api_key = get_api_key()

    end_ts = safe_cap_end(end_ts, resolution)
    if end_ts <= start_ts:
        stats = FetchStats()
        stats.total = 0
        stats.start_time = time.time()
        return stats

    slugs = generate_slugs(market, resolution, start_ts, end_ts)
    stats = FetchStats()
    stats.total = len(slugs)
    stats.start_time = time.time()

    checkpoint = Checkpoint(market, resolution, start_ts, end_ts)

    existing = Checkpoint.load(data_dir, market, resolution)
    if existing:
        checkpoint = existing
        resume_ts = checkpoint.last_completed_ts
        slugs = [s for s in slugs if s.timestamp >= resume_ts]
        stats.total = len(slugs)

    bucket = TokenBucket(rate=rate_limit)
    semaphore = asyncio.Semaphore(max(1, int(rate_limit)))

    headers = {
        "api_key": api_key,
        "User-Agent": "PolymarketOrderbookFetcher/1.0",
    }

    BATCH_SIZE = 50

    async with httpx.AsyncClient(
        headers=headers,
        timeout=httpx.Timeout(60.0, connect=30.0),
        limits=httpx.Limits(max_keepalive_connections=10),
    ) as client:

        async def _tracked(slug: Slug) -> tuple[Slug, bool]:
            ok = await fetch_slug_data(
                client, slug, data_type, data_dir, api_key,
                stats, bucket, semaphore,
            )
            return slug, ok

        for i in range(0, len(slugs), BATCH_SIZE):
            batch = slugs[i:i + BATCH_SIZE]
            pending = [_tracked(slug) for slug in batch]
            for coro in asyncio.as_completed(pending):
                slug_obj, ok = await coro
                checkpoint.last_completed_ts = slug_obj.timestamp
                checkpoint.save(data_dir)
                if on_progress:
                    on_progress(stats)

    checkpoint.clear(data_dir)
    return stats
