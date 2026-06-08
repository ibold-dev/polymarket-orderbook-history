# Polymarket Orderbook Manager

A CLI and TUI tool for fetching, caching, and browsing historical L2 orderbook data from Polymarket prediction markets.

## Quick Start

```bash
pip3 install -r requirements.txt
cp .env.example .env
# Edit .env with your API key
python3 fetch_data.py --market btc-updown --resolution 5m --last "1 month"
```

## Screenshots

```
┌──────────────────────────────────────────────────┐
│  Polymarket Orderbook Manager                    │
├──────────────────────────────────────────────────┤
│                                                  │
│  Markets:      btc-updown, eth-updown            │
│  Resolutions:  5m                                │
│  Files:        12.3K                             │
│  Total Size:   245.1 MB                          │
│  Date Range:   2025-06-01 → 2026-05-15           │
│                                                  │
│  [⬇ Fetch Data] [📂 Browse] [⚙ Settings] [Quit] │
└──────────────────────────────────────────────────┘
```

## Features

- **TUI mode** — interactive terminal UI for non-technical users (`tui_app.py`)
- **CLI mode** — scriptable command-line interface (`fetch_data.py`)
- **Smart caching** — skips already-downloaded files, never re-fetches
- **Checkpoint resume** — interrupted fetches pick up where they left off
- **Rate limited** — stays well below Polymarket's 300 req/10s limit
- **Directory organization** — data sorted by market / resolution

## Supported Markets

| Market | Description |
|---|---|
| `btc-updown` | Bitcoin Up/Down binary prediction |
| `eth-updown` | Ethereum Up/Down binary prediction |

## Supported Resolutions

| Resolution | Interval | Slugs per year |
|---|---|---|
| `5m` | 5 minutes | 105,120 |
| `15m` | 15 minutes | 35,040 |
| `1h` | 1 hour | 8,760 |
| `4h` | 4 hours | 2,190 |
| `1d` | 1 day | 365 |

## CLI Usage

```bash
# Relative time ranges
python3 fetch_data.py --market btc-updown --resolution 5m --last "1 year"
python3 fetch_data.py --market eth-updown --resolution 15m --last "1 month"
python3 fetch_data.py --market btc-updown --resolution 5m --last "7 days"
python3 fetch_data.py --market btc-updown --resolution 5m --last "24 hours"

# Absolute date ranges
python3 fetch_data.py --market btc-updown --resolution 5m --from 2025-06-01 --to 2026-06-01

# Multiple markets and resolutions
python3 fetch_data.py --all-markets --resolution 5m --last "7 days"
python3 fetch_data.py --market btc-updown --resolution 5m --resolution 1h --last "1 month"

# Dry run (estimate only, no download)
python3 fetch_data.py --market btc-updown --resolution 5m --last "1 year" --dry-run
```

### CLI Arguments

| Argument | Description |
|---|---|
| `-m, --market` | Market(s): `btc-updown`, `eth-updown` |
| `--all-markets` | Fetch all supported markets |
| `-r, --resolution` | Resolution(s): `5m`, `15m`, `1h`, `4h`, `1d` |
| `-l, --last` | Relative range: `"1 year"`, `"1 month"`, `"7 days"`, etc. |
| `--from` / `--to` | Absolute range in `YYYY-MM-DD` format |
| `--rate-limit` | Requests/sec (default: 5) |
| `--dry-run` | Show slug estimates without downloading |
| `--data-dir` | Output directory (default: `data/`) |

## TUI Usage

```bash
python3 tui_app.py
```

Keyboard shortcuts:

| Key | Action |
|---|---|
| `F` | Open fetch screen |
| `B` | Browse downloaded data |
| `S` | Open settings |
| `Q` | Quit |
| `Esc` | Go back |

## Time Range Formats

| Input | Meaning |
|---|---|
| `--last "5 minutes"` | Last 5 minutes |
| `--last "1 hour"` | Last 1 hour |
| `--last "24 hours"` | Last 24 hours |
| `--last "7 days"` | Last 7 days |
| `--last "1 month"` | Previous calendar month |
| `--last "3 months"` | Previous 3 calendar months |
| `--last "1 year"` | Previous 12 calendar months |
| `--from 2025-06-01 --to 2026-06-01` | Custom date range |

## Visualization

You can use the included `visualize.py` script to scan your downloaded orderbooks, print missing data reports, and plot a graphical chart of the Bid/Ask spread over time.

```bash
# IMPORTANT: Ensure requirements are installed using the -r flag!
pip3 install -r requirements.txt

# For graphical chart generation, install matplotlib
pip3 install matplotlib

# Run the visualization script
python3 visualize.py
```

## Output Structure

```
data/
  btc-updown/
    5m/       btc-updown-5m-{timestamp}_poly_l2.parquet
    15m/      btc-updown-15m-{timestamp}_poly_l2.parquet
    ...
  eth-updown/
    5m/       eth-updown-5m-{timestamp}_poly_l2.parquet
    15m/      eth-updown-15m-{timestamp}_poly_l2.parquet
    ...
```

### Parquet Data Format

Each parquet file contains a table of orderbook events with three types:

**`book`** — Full L2 snapshot
```json
{
  "event_type": "book",
  "timestamp": 1778802901368,
  "ask_prices": [0.51, 0.53, ...],
  "ask_sizes": [5.0, 241.32, ...],
  "bid_prices": [0.5, 0.49, ...],
  "bid_sizes": [182.58, 50.0, ...]
}
```

**`price_change`** — Tick-level update
```json
{
  "event_type": "price_change",
  "timestamp": 1778802901755,
  "best_ask": 0.51,
  "best_bid": 0.5,
  "pc_price": 0.99,
  "pc_size": 15815.58,
  "pc_side": "SELL"
}
```

**`last_trade_price`** — Trade execution
```json
{
  "event_type": "last_trade_price",
  "timestamp": 1778802901965,
  "trade_price": 0.51,
  "trade_size": 5.0,
  "trade_side": "BUY"
}
```

## Configuration

Create a `.env` file in the project root:

```
PMDATA_API_KEY=sk-your-api-key-here
PMDATA_DIR=data
PMDATA_RATE_LIMIT=5
```

| Variable | Default | Description |
|---|---|---|
| `PMDATA_API_KEY` | — | Your Polymarket data API key |
| `PMDATA_DIR` | `data` | Output directory |
| `PMDATA_RATE_LIMIT` | `5` | Requests per second |

## Rate Limits

The API allows **300 requests per 10 seconds** per IP. This tool defaults to **5 requests/second** (300 req/min), which is 1/6th of the limit. You can adjust this via `PMDATA_RATE_LIMIT` or `--rate-limit`.

## Architecture

```
User Input (CLI args or TUI form)
        │
        v
  src/time_parser.py   ── parse time range
  src/slug.py          ── generate slug list
  src/rate_limiter.py  ── token bucket (5 req/s)
  src/checkpoint.py    ── resume support
  src/fetcher.py       ── async download + cache
  src/config.py        ── .env + settings
        │
        v
  Output Parquet files in data/{market}/{resolution}/
```

## Dependencies

- `textual` — TUI framework
- `httpx` — Async HTTP client
- `pandas` — Parquet reading
- `python-dotenv` — .env loading
- `pyarrow` — Parquet engine

## API Endpoint

Data is fetched from `https://api.pmdata.dev/download/poly_l2/{slug}.parquet`.

Market metadata is looked up via `https://gamma-api.polymarket.com/markets?slug={slug}`.

## Slug Format

```
{market-name}-{resolution}-{start-timestamp}

Example: btc-updown-5m-1778803200
  market:  btc-updown (Bitcoin Up/Down)
  res:     5m (5 minutes)
  ts:      1778803200 (Unix seconds — start of the 5-minute interval)
```
