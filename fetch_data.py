#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import datetime, timezone

from src.config import get_data_dir, get_rate_limit
from src.fetcher import fetch_range
from src.slug import SUPPORTED_MARKETS, SUPPORTED_RESOLUTIONS, buffer_for_resolution, count_slugs, interval_for_resolution, safe_cap_end
from src.time_parser import parse_absolute_range, parse_time_range, format_market_time


def format_duration(seconds: float) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m {s}s"
    elif m:
        return f"{m}m {s}s"
    return f"{s}s"


def format_count(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def progress_callback(stats):
    pct = (stats.completed / stats.total * 100) if stats.total else 0
    elapsed = stats.elapsed
    rate = stats.completed / elapsed if elapsed > 0 else 0
    eta = (stats.total - stats.completed) / rate if rate > 0 else 0

    bar_width = 40
    filled = int(bar_width * pct / 100)
    bar = "█" * filled + "░" * (bar_width - filled)
    
    current_time_str = format_market_time(stats.current_slug) if stats.current_slug else ""
    time_display = f"  [{current_time_str}]" if current_time_str else ""

    sys.stdout.write(
        f"\r  {bar} {pct:5.1f}%  "
        f"{stats.completed:>6,}/{stats.total:<6,}  "
        f"↓{stats.downloaded}  ✓{stats.skipped}  ✗{stats.failed}  "
        f"{format_duration(elapsed)} elapsed  ETA {format_duration(int(eta))}  "
        f"{rate:.1f}/s{time_display}"
    )
    sys.stdout.write("          ")
    sys.stdout.flush()


async def run_fetch(args: argparse.Namespace) -> int:
    rate = args.rate_limit or get_rate_limit()

    if args.dry_run:
        total_slugs = 0
        for market in args.market:
            for resolution in args.resolution:
                capped_end = safe_cap_end(args.end_ts, resolution)
                buf = buffer_for_resolution(resolution)
                if capped_end <= args.start_ts:
                    print(f"  {market:15s} {resolution:4s}  {'—':>8s}  (within {format_duration(buf)} buffer)")
                    continue
                n = count_slugs(args.start_ts, capped_end, resolution)
                total_slugs += n
                eta = n / rate if rate > 0 else 0
                buf_note = f" (+{format_duration(buf)} buffer tail)" if capped_end < args.end_ts else ""
                print(f"  {market:15s} {resolution:4s}  {format_count(n):>8s} slugs  ~{format_duration(int(eta))} @{rate:.0f}/s{buf_note}")
        print(f"\n  {'─' * 48}")
        print(f"  {'Total:':>21s}  {format_count(total_slugs):>8s} slugs")
        return 0

    total_stats = None
    for market in args.market:
        for resolution in args.resolution:
            capped_end = safe_cap_end(args.end_ts, resolution)
            buf = buffer_for_resolution(resolution)
            if capped_end <= args.start_ts:
                print(f"\n{market} · {resolution}: Entire range within {format_duration(buf)} buffer, skipping.")
                continue
            note = "" if capped_end >= args.end_ts else f" (capped at {format_duration(buf)} ago)"
            print(f"\nFetching {market} · {resolution} · {args.start_label} → {args.end_label}{note}")
            stats = await fetch_range(
                market=market,
                resolution=resolution,
                start_ts=args.start_ts,
                end_ts=args.end_ts,
                data_dir=args.data_dir,
                rate_limit=args.rate_limit,
                on_progress=progress_callback,
            )
            print(f"\n  Done: {stats.downloaded} new, {stats.skipped} cached, {stats.failed} failed")
            if stats.errors:
                for err in stats.errors[:5]:
                    print(f"  ⚠ {err}")
                if len(stats.errors) > 5:
                    print(f"  … and {len(stats.errors) - 5} more errors")
            total_stats = stats

    return 0 if total_stats and total_stats.failed == 0 else 1


def main():
    parser = argparse.ArgumentParser(
        description="Polymarket Orderbook History Fetcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --market btc-updown --resolution 5m --last "1 year"
  %(prog)s --market eth-updown --resolution 15m --from 2025-06-01 --to 2026-06-01
  %(prog)s --all-markets --resolution 5m --last "7 days"
  %(prog)s --market btc-updown --resolution 5m --last "1 month" --dry-run
  %(prog)s --market btc-updown --resolution 5m --resolution 1h --last "1 month"
        """,
    )

    market_group = parser.add_mutually_exclusive_group(required=True)
    market_group.add_argument(
        "--market", "-m",
        action="extend",
        nargs="+",
        choices=SUPPORTED_MARKETS,
        metavar="MARKET",
        help=f"Market(s) to fetch ({', '.join(SUPPORTED_MARKETS)})",
    )
    market_group.add_argument(
        "--all-markets",
        action="store_true",
        help="Fetch all supported markets",
    )

    parser.add_argument(
        "--resolution", "-r",
        action="extend",
        nargs="+",
        choices=SUPPORTED_RESOLUTIONS,
        required=True,
        metavar="RES",
        help=f"Resolution(s) ({', '.join(SUPPORTED_RESOLUTIONS)})",
    )

    time_group = parser.add_mutually_exclusive_group(required=True)
    time_group.add_argument(
        "--last", "-l",
        type=str,
        metavar="RANGE",
        help='Relative time range, e.g. "1 year", "1 month", "7 days", "24 hours"',
    )
    time_group.add_argument(
        "--from",
        type=str,
        dest="from_date",
        metavar="YYYY-MM-DD",
        help="Start date for absolute range",
    )

    parser.add_argument(
        "--to",
        type=str,
        metavar="YYYY-MM-DD",
        help="End date for absolute range (default: now)",
    )

    parser.add_argument(
        "--data-dir",
        type=str,
        default=get_data_dir(),
        help="Output directory (default: data/)",
    )

    parser.add_argument(
        "--rate-limit",
        type=float,
        default=None,
        help="Requests per second (default: 5, max 300)",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show estimated slug count without downloading",
    )

    args = parser.parse_args()

    if args.all_markets:
        args.market = SUPPORTED_MARKETS

    if args.from_date:
        start_ts, end_ts = parse_absolute_range(args.from_date, args.to)
        args.start_label = args.from_date
        args.end_label = args.to or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    else:
        start_ts, end_ts = parse_time_range(args.last)
        args.start_label = args.last
        args.end_label = "now"

    args.start_ts = start_ts
    args.end_ts = end_ts

    try:
        sys.exit(asyncio.run(run_fetch(args)))
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)


if __name__ == "__main__":
    main()
