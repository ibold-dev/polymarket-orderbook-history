from __future__ import annotations

import re
import zoneinfo
from datetime import datetime, timedelta, timezone

_TIME_RANGE_PATTERN = re.compile(
    r"^(?:last\s+)?(\d+)\s+(year|years|month|months|week|weeks|day|days|hour|hours|min|mins|minute|minutes)(?:\s+old)?$",
    re.IGNORECASE,
)


def parse_time_range(value: str) -> tuple[int, int]:
    value = value.strip().lower()

    m = _TIME_RANGE_PATTERN.match(value)
    if m:
        count = int(m.group(1))
        unit = m.group(2)
        return _parse_relative(count, unit)

    raise ValueError(
        f"Unable to parse time range: '{value}'. "
        f"Use 'last N years/months/weeks/days/hours/minutes' "
        f"or --from/--to with YYYY-MM-DD format."
    )


def _parse_relative(count: int, unit: str) -> tuple[int, int]:
    now = datetime.now(timezone.utc)

    if unit in ("year", "years"):
        start = now.replace(year=now.year - count, day=1, hour=0, minute=0, second=0, microsecond=0)
        end = datetime(now.year, now.month, 1, 0, 0, 0, tzinfo=timezone.utc) - timedelta(microseconds=1)
        end = end.replace(second=0, microsecond=0)
    elif unit in ("month", "months"):
        month = now.month - count
        year = now.year
        while month <= 0:
            month += 12
            year -= 1
        start = datetime(year, month, 1, 0, 0, 0, tzinfo=timezone.utc)
        end = datetime(now.year, now.month, 1, 0, 0, 0, tzinfo=timezone.utc) - timedelta(microseconds=1)
        end = end.replace(second=0, microsecond=0)
    elif unit in ("week", "weeks"):
        start = now - timedelta(weeks=count)
        end = now
    elif unit in ("day", "days"):
        start = now - timedelta(days=count)
        end = now
    elif unit in ("hour", "hours"):
        start = now - timedelta(hours=count)
        end = now
    elif unit in ("min", "mins", "minute", "minutes"):
        start = now - timedelta(minutes=count)
        end = now
    else:
        raise ValueError(f"Unknown time unit: {unit}")

    start_ts = int(start.timestamp())
    end_ts = int(end.timestamp())
    return start_ts, end_ts


def parse_absolute_range(from_date: str, to_date: str | None) -> tuple[int, int]:
    start = _parse_date(from_date)
    if to_date:
        end = _parse_date(to_date)
        end = int(
            datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=timezone.utc).timestamp()
        )
    else:
        end = int(datetime.now(timezone.utc).timestamp())
    start_ts = int(start.timestamp())
    return start_ts, end


def _parse_date(value: str) -> datetime:
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y_%m_%d"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise ValueError(
        f"Unable to parse date: '{value}'. Use YYYY-MM-DD format."
    )


def format_market_time(slug: str) -> str:
    """Format a slug name into a human readable ET time range.
    Example: btc-updown-5m-1778803200 -> 'April 5, 2:00-2:05 PM ET'
    """
    parts = slug.split("-")
    if len(parts) < 3:
        return ""
    try:
        ts = int(parts[-1])
    except ValueError:
        return ""
        
    res = parts[-2]
    if res.endswith("m"):
        duration = int(res[:-1]) * 60
    elif res.endswith("h"):
        duration = int(res[:-1]) * 3600
    elif res.endswith("d"):
        duration = int(res[:-1]) * 86400
    else:
        duration = 0
        
    tz = zoneinfo.ZoneInfo("America/New_York")
    start_dt = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(tz)
    end_dt = datetime.fromtimestamp(ts + duration, tz=timezone.utc).astimezone(tz)
    
    start_str = start_dt.strftime("%I:%M").lstrip("0")
    end_str = end_dt.strftime("%I:%M").lstrip("0")
    start_am = start_dt.strftime("%p")
    end_am = end_dt.strftime("%p")
    
    month_name = start_dt.strftime("%B")
    day = start_dt.day
    
    if start_am == end_am:
        time_range = f"{start_str}-{end_str} {start_am}"
    else:
        time_range = f"{start_str}{start_am}-{end_str}{end_am}"
        
    return f"{month_name} {day}, {time_range} ET"
