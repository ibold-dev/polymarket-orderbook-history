from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def get_api_key() -> str:
    key = os.environ.get("PMDATA_API_KEY")
    if not key:
        raise ValueError(
            "PMDATA_API_KEY not found. "
            "Create a .env file with PMDATA_API_KEY=sk-... "
            "or set the PMDATA_API_KEY environment variable."
        )
    return key


def get_data_dir() -> str:
    return os.environ.get("PMDATA_DIR", "data")


def get_rate_limit() -> float:
    raw = os.environ.get("PMDATA_RATE_LIMIT", "5")
    try:
        val = float(raw)
        return max(0.1, min(val, 300))
    except ValueError:
        return 5.0


def get_api_url(data_type: str, slug: str) -> str:
    return f"https://api.pmdata.dev/download/{data_type}/{slug}.parquet"
