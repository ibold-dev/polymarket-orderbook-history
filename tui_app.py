#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import json
import math
import os
import time
from pathlib import Path
from typing import ClassVar

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, ScrollableContainer
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.screen import ModalScreen, Screen
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    ProgressBar,
    RichLog,
    Select,
    Static,
    TabbedContent,
    TabPane,
)
from textual.worker import WorkerState

from src.config import get_api_key, get_data_dir, get_rate_limit
from src.fetcher import FetchStats, fetch_range
from src.slug import SUPPORTED_MARKETS, SUPPORTED_RESOLUTIONS, buffer_for_resolution, generate_slugs, safe_cap_end
from src.time_parser import parse_absolute_range, parse_time_range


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


def fmt_ts(ts: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts))


def fmt_date(ts: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


TIME_PRESETS = [
    ("Last 5 minutes", "last 5 minutes"),
    ("Last 1 hour", "last 1 hour"),
    ("Last 24 hours", "last 24 hours"),
    ("Last 7 days", "last 7 days"),
    ("Last 1 month", "last 1 month"),
    ("Last 3 months", "last 3 months"),
    ("Last 6 months", "last 6 months"),
    ("Last 1 year", "last 1 year"),
]

RES_MAP = {
    "5m": "5 minutes",
    "15m": "15 minutes",
    "1h": "1 hour",
    "4h": "4 hours",
    "1d": "1 day",
}


class SettingsScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Back"),
    ]

    def compose(self) -> ComposeResult:
        yield Container(
            Static("⚙ Settings", classes="screen-title"),
            Vertical(
                Label("PMDATA API Key"),
                Input(
                    value=get_api_key() if _key_exists() else "",
                    placeholder="sk-...",
                    password=True,
                    id="api-key-input",
                ),
                Label("Data Directory"),
                Input(value=get_data_dir(), placeholder="data/", id="data-dir-input"),
                Label("Rate Limit (requests/second)"),
                Input(
                    value=str(get_rate_limit()),
                    placeholder="5",
                    id="rate-limit-input",
                ),
                Label(""),
                Button("Save Settings", variant="primary", id="save-settings"),
                Button("Back to Dashboard", variant="default", id="back-btn"),
                classes="settings-form",
            ),
            id="settings-container",
        )
        yield Footer()

    @on(Button.Pressed, "#save-settings")
    def save_settings(self):
        api_key = self.query_one("#api-key-input", Input).value
        data_dir = self.query_one("#data-dir-input", Input).value
        rate_limit = self.query_one("#rate-limit-input", Input).value

        lines = []
        env_path = Path(".env")
        if env_path.exists():
            lines = env_path.read_text().splitlines()

        new_lines = []
        found_key = found_dir = found_rate = False
        for line in lines:
            if line.startswith("PMDATA_API_KEY="):
                new_lines.append(f'PMDATA_API_KEY={api_key or ""}')
                found_key = True
            elif line.startswith("PMDATA_DIR="):
                new_lines.append(f'PMDATA_DIR={data_dir or "data"}')
                found_dir = True
            elif line.startswith("PMDATA_RATE_LIMIT="):
                new_lines.append(f'PMDATA_RATE_LIMIT={rate_limit or "5"}')
                found_rate = True
            else:
                new_lines.append(line)

        if not found_key:
            new_lines.append(f'PMDATA_API_KEY={api_key or ""}')
        if not found_dir:
            new_lines.append(f'PMDATA_DIR={data_dir or "data"}')
        if not found_rate:
            new_lines.append(f'PMDATA_RATE_LIMIT={rate_limit or "5"}')

        env_path.write_text("\n".join(new_lines) + "\n")
        os.environ["PMDATA_API_KEY"] = api_key
        os.environ["PMDATA_DIR"] = data_dir
        os.environ["PMDATA_RATE_LIMIT"] = rate_limit
        self.notify("Settings saved!", severity="information")
        self.app.pop_screen()

    @on(Button.Pressed, "#back-btn")
    def on_back(self):
        self.app.pop_screen()


def _key_exists() -> bool:
    try:
        get_api_key()
        return True
    except ValueError:
        return False


class ProgressScreen(Screen):
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
    ]

    stats: reactive[FetchStats | None] = reactive(None)

    def __init__(self, market: str, resolution: str, start_ts: int, end_ts: int, start_label: str, end_label: str):
        super().__init__()
        self._market = market
        self._resolution = resolution
        self._start_ts = start_ts
        self._end_ts = end_ts
        self._start_label = start_label
        self._end_label = end_label
        self._task = None

    def compose(self) -> ComposeResult:
        yield Container(
            Static("⬇ Fetch in Progress", classes="screen-title"),
            Static(id="progress-header"),
            ProgressBar(total=100, show_eta=True, id="progress-bar"),
            Static(id="progress-numbers"),
            Static(id="progress-errors"),
            Container(
                Label(id="current-slug-label"),
                id="current-slug-box",
            ),
            Horizontal(
                Button("Cancel", variant="error", id="cancel-btn"),
                Button("Back to Dashboard", variant="default", id="back-btn", disabled=True),
                id="progress-buttons",
            ),
            id="progress-container",
        )
        yield Footer()

    def on_mount(self):
        self.query_one("#progress-header", Static).update(
            f"{self._market} · {self._resolution} · {self._start_label} → {self._end_label}"
        )
        self._start_fetch()

    @work(exclusive=True, thread=False)
    async def _start_fetch(self):
        async def on_progress(s: FetchStats):
            self.stats = s
            self._update_ui(s)

        stats = await fetch_range(
            market=self._market,
            resolution=self._resolution,
            start_ts=self._start_ts,
            end_ts=self._end_ts,
            data_dir=get_data_dir(),
            rate_limit=get_rate_limit(),
            on_progress=on_progress,
        )
        self.stats = stats
        self._update_ui(stats)
        self.query_one("#cancel-btn", Button).disabled = True
        self.query_one("#back-btn", Button).disabled = False
        self.query_one("#progress-header", Static).update(
            f"✅ Complete: {self._market} · {self._resolution} · {self._start_label} → {self._end_label}"
        )

    def _update_ui(self, stats: FetchStats):
        pct = (stats.completed / stats.total * 100) if stats.total else 0
        self.query_one("#progress-bar", ProgressBar).update(progress=pct)
        self.query_one("#current-slug-label", Label).update(f"Now: {stats.current_slug}")
        elapsed = stats.elapsed
        rate = stats.completed / elapsed if elapsed > 0 else 0
        eta = (stats.total - stats.completed) / rate if rate > 0 else 0
        self.query_one("#progress-numbers", Static).update(
            f"[b]Downloaded:[/b] {stats.downloaded:,}  "
            f"[b]Skipped:[/b] {stats.skipped:,}  "
            f"[b]Not found:[/b] {stats.not_found:,}  "
            f"[b]Failed:[/b] {stats.failed}\n"
            f"[b]Elapsed:[/b] {format_duration(int(elapsed))}  "
            f"[b]ETA:[/b] {format_duration(int(eta))}  "
            f"[b]Speed:[/b] {rate:.1f}/s"
        )
        if stats.errors:
            errs = "\n".join(stats.errors[-3:])
            self.query_one("#progress-errors", Static).update(f"[red]Errors:[/red]\n{errs}")

    def action_cancel(self):
        self.app.pop_screen()

    @on(Button.Pressed, "#cancel-btn")
    def on_cancel_btn(self):
        self.action_cancel()

    @on(Button.Pressed, "#back-btn")
    def on_back_btn(self):
        self.app.pop_screen()


class FetchScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Back"),
    ]

    def compose(self) -> ComposeResult:
        with Container(id="fetch-container"):
            yield Static("⬇ Fetch New Data", classes="screen-title")
            with ScrollableContainer():
                with Vertical(id="fetch-form"):
                    yield Label("Market")
                    yield Select(
                        [(m, m) for m in SUPPORTED_MARKETS],
                        prompt="Select market",
                        value="btc-updown",
                        id="market-select",
                    )
                    yield Label("Resolution")
                    yield Select(
                        [(f"{r} ({RES_MAP[r]})", r) for r in SUPPORTED_RESOLUTIONS],
                        prompt="Select resolution",
                        value="5m",
                        id="resolution-select",
                    )
                    yield Label("Time Range", classes="section-label")
                    with TabbedContent(id="time-tabs"):
                        with TabPane("Quick Range", id="tab-quick"):
                            yield Select(
                                TIME_PRESETS,
                                prompt="Select time range",
                                value="last 24 hours",
                                id="preset-select",
                                allow_blank=False,
                            )
                        with TabPane("Date to Date", id="tab-custom"):
                            with Horizontal(id="custom-range"):
                                with Vertical(classes="date-col"):
                                    yield Label("Start Date")
                                    yield Input(placeholder="YYYY-MM-DD", id="from-input")
                                with Vertical(classes="date-col"):
                                    yield Label("End Date (Optional)")
                                    yield Input(placeholder="YYYY-MM-DD", id="to-input")
                    yield Label("")
                    with Horizontal(id="fetch-buttons"):
                        yield Button("Estimate", variant="default", id="estimate-btn")
                        yield Button("Start Fetch", variant="primary", id="start-fetch-btn", disabled=True)
                        yield Button("Back to Dashboard", variant="default", id="back-btn")
                    yield Static(id="estimate-results")
        yield Footer()

    def on_mount(self):
        self._update_estimate()

    @on(TabbedContent.TabActivated, "#time-tabs")
    def on_tab_changed(self):
        self._update_estimate()

    @on(Select.Changed, "#preset-select")
    def on_preset_change(self):
        self._update_estimate()

    @on(Input.Changed, "#from-input")
    @on(Input.Changed, "#to-input")
    def on_input_change(self):
        self.query_one("#start-fetch-btn", Button).disabled = True

    @on(Button.Pressed, "#estimate-btn")
    def estimate(self):
        self._update_estimate()

    @on(Button.Pressed, "#back-btn")
    def on_back_btn(self):
        self.app.pop_screen()

    def _update_estimate(self):
        market = self.query_one("#market-select", Select).value
        resolution = self.query_one("#resolution-select", Select).value
        preset = self.query_one("#preset-select", Select).value
        result = self.query_one("#estimate-results", Static)

        if not market or not resolution or market is Select.NULL or resolution is Select.NULL:
            result.update("[yellow]Select market and resolution first.[/yellow]")
            return

        active_tab = self.query_one("#time-tabs", TabbedContent).active
        try:
            if active_tab == "tab-quick":
                if preset is Select.NULL or not preset:
                    result.update("[yellow]Select a time range.[/yellow]")
                    return
                start_ts, end_ts = parse_time_range(preset)
                label = preset
            else:
                from_val = self.query_one("#from-input", Input).value
                to_val = self.query_one("#to-input", Input).value
                if not from_val:
                    result.update("[yellow]Enter a start date (YYYY-MM-DD).[/yellow]")
                    return
                start_ts, end_ts = parse_absolute_range(from_val, to_val or None)
                label = f"{from_val} → {to_val or 'now'}"
        except ValueError as e:
            result.update(f"[red]{e}[/red]")
            return

        capped_end = safe_cap_end(end_ts, resolution)
        if capped_end <= start_ts:
            result.update("[yellow]Entire range is within the safety buffer (markets still live). Nothing to fetch.[/yellow]")
            self.query_one("#start-fetch-btn", Button).disabled = True
            return

        note = ""
        buf = buffer_for_resolution(resolution)
        if capped_end < end_ts:
            note = f"\n[dim]Note: capping at {format_duration(buf)} ago (3× {resolution})[/dim]"

        slugs = generate_slugs(market, resolution, start_ts, capped_end)
        count = len(slugs)
        rate = get_rate_limit()
        eta = count / rate if rate > 0 else 0

        first_slug = slugs[0] if slugs else None
        last_slug = slugs[-1] if slugs else None

        lines = [
            f"[bold]Market:[/bold] {market}",
            f"[bold]Resolution:[/bold] {resolution}",
            f"[bold]Range:[/bold] {label}",
            f"[bold]Slugs:[/bold] {format_count(count):>8s} ({count:,})",
            f"[bold]ETA:[/bold] {format_duration(int(eta))} @ {rate:.0f} req/s",
        ]
        if first_slug:
            lines.append(f"[dim]First: {fmt_date(first_slug.timestamp)} ({first_slug.name})[/dim]")
        if last_slug:
            lines.append(f"[dim]Last:  {fmt_date(last_slug.timestamp)} ({last_slug.name})[/dim]")
        if note:
            lines.append(note)

        result.update("\n".join(lines))
        self.query_one("#start-fetch-btn", Button).disabled = False

    @on(Button.Pressed, "#start-fetch-btn")
    def start_fetch(self):
        market = self.query_one("#market-select", Select).value
        resolution = self.query_one("#resolution-select", Select).value
        preset = self.query_one("#preset-select", Select).value

        if not market or not resolution or market is Select.NULL or resolution is Select.NULL:
            self.notify("Select market and resolution.", severity="error")
            return

        active_tab = self.query_one("#time-tabs", TabbedContent).active
        try:
            if active_tab == "tab-quick":
                if preset is Select.NULL or not preset:
                    self.notify("Select a time range.", severity="error")
                    return
                start_ts, end_ts = parse_time_range(preset)
                start_label = preset
                end_label = "now"
            else:
                from_val = self.query_one("#from-input", Input).value
                to_val = self.query_one("#to-input", Input).value
                if not from_val:
                    self.notify("Enter a start date.", severity="error")
                    return
                start_ts, end_ts = parse_absolute_range(from_val, to_val or None)
                start_label = from_val
                end_label = to_val or "now"
        except ValueError as e:
            self.notify(str(e), severity="error")
            return

        self.app.push_screen(
            ProgressScreen(market, resolution, start_ts, end_ts, start_label, end_label)
        )


class BrowseScreen(Screen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "Back"),
        Binding("r", "refresh", "Refresh"),
    ]

    def compose(self) -> ComposeResult:
        yield Container(
            Static("📂 Browse Data", classes="screen-title"),
            Horizontal(
                Button("Refresh", variant="default", id="refresh-btn"),
                Button("Back to Dashboard", variant="default", id="back-btn"),
                id="browse-toolbar",
            ),
            ScrollableContainer(id="browse-tree"),
            id="browse-container",
        )
        yield Footer()

    def on_mount(self):
        self._render_tree()

    @on(Button.Pressed, "#refresh-btn")
    def action_refresh(self):
        self._render_tree()

    @on(Button.Pressed, "#back-btn")
    def on_back_btn(self):
        self.app.pop_screen()

    def _render_tree(self):
        container = self.query_one("#browse-tree", ScrollableContainer)
        container.remove_children()

        data_dir = Path(get_data_dir())
        if not data_dir.exists():
            container.mount(Static("[yellow]No data directory found.[/yellow]"))
            return

        lines = []
        total_files = 0
        total_size = 0

        for market in sorted(data_dir.iterdir()):
            if not market.is_dir():
                continue
            lines.append(f"[bold white]{market.name}/[/bold white]")
            for res_dir in sorted(market.iterdir()):
                if not res_dir.is_dir():
                    continue
                files = list(res_dir.glob("*.parquet"))
                size = sum(f.stat().st_size for f in files)
                count = len(files)
                total_files += count
                total_size += size
                date_range = ""
                if files:
                    dates = sorted(
                        f.stem.replace("_poly_l2", "").rsplit("-", 1)[-1]
                        for f in files
                    )
                    if dates:
                        date_range = f"  [{fmt_date(int(dates[0]))} → {fmt_date(int(dates[-1]))}]"
                size_str = (
                    f"{size / 1_000_000:.1f}MB" if size > 1_000_000
                    else f"{size / 1_000:.1f}KB"
                )
                lines.append(
                    f"  [bold]{res_dir.name}/[/bold]  "
                    f"[cyan]{format_count(count)} files[/cyan]  "
                    f"[dim]{size_str}[/dim]{date_range}"
                )

        if not lines:
            container.mount(Static("[yellow]No data fetched yet.[/yellow]"))
            return

        total_str = (
            f"[bold]Total:[/bold] {format_count(total_files)} files, "
            f"{total_size / 1_000_000:.1f} MB"
        )
        lines.append("")
        lines.append(total_str)
        container.mount(Static("\n".join(lines)))


class DashboardScreen(Screen):
    BINDINGS = [
        Binding("f", "fetch", "Fetch"),
        Binding("b", "browse", "Browse"),
        Binding("s", "settings", "Settings"),
        Binding("q", "quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Container(
            Container(
                Static("Polymarket Orderbook Manager", classes="app-title"),
                Static("", id="subtitle"),
                id="title-block",
            ),
            Container(
                Horizontal(
                    Static(id="stats-box"),
                    id="stats-row",
                ),
                id="stats-panel",
            ),
            Container(
                Horizontal(
                    Button("⬇ Fetch Data", variant="primary", id="dash-fetch"),
                    Button("📂 Browse Data", variant="default", id="dash-browse"),
                    Button("⚙ Settings", variant="default", id="dash-settings"),
                    Button("Quit", variant="error", id="dash-quit"),
                    id="dash-buttons",
                ),
            ),
            id="dashboard",
        )
        yield Footer()

    def on_mount(self):
        self._refresh_stats()
        if not _key_exists():
            self.notify("⚠️ No PMDATA API Key found. Fetching is disabled until configured in Settings.", severity="error", timeout=10)

    def _refresh_stats(self):
        try:
            data_dir = Path(get_data_dir())
            total_files = 0
            total_size = 0
            markets_found: set[str] = set()
            resolutions_found: set[str] = set()
            earliest = float("inf")
            latest = 0

            if data_dir.exists():
                for market in data_dir.iterdir():
                    if not market.is_dir():
                        continue
                    markets_found.add(market.name)
                    for res_dir in market.iterdir():
                        if not res_dir.is_dir():
                            continue
                        resolutions_found.add(res_dir.name)
                        for f in res_dir.glob("*.parquet"):
                            total_files += 1
                            total_size += f.stat().st_size
                            try:
                                ts = int(f.stem.replace("_poly_l2", "").rsplit("-", 1)[-1])
                                earliest = min(earliest, ts)
                                latest = max(latest, ts)
                            except (ValueError, IndexError):
                                pass

            markets_str = ", ".join(sorted(markets_found)) if markets_found else "[dim]None[/dim]"
            res_str = ", ".join(sorted(resolutions_found)) if resolutions_found else "[dim]None[/dim]"
            range_str = (
                f"{fmt_date(int(earliest))} → {fmt_date(int(latest))}"
                if earliest != float("inf")
                else "[dim]N/A[/dim]"
            )
            size_str = (
                f"{total_size / 1_000_000:.1f} MB"
                if total_size > 0
                else "[dim]0[/dim]"
            )

            self.query_one("#stats-box", Static).update(
                "\n".join([
                    f"[bold]Markets:[/bold] {markets_str}",
                    f"[bold]Resolutions:[/bold] {res_str}",
                    f"[bold]Files:[/bold] {format_count(total_files)}",
                    f"[bold]Total Size:[/bold] {size_str}",
                    f"[bold]Date Range:[/bold] {range_str}",
                ])
            )
        except Exception:
            self.query_one("#stats-box", Static).update("[yellow]Unable to read data directory.[/yellow]")

    @on(Button.Pressed, "#dash-fetch")
    def action_fetch(self):
        if not _key_exists():
            self.notify("Cannot fetch data: PMDATA API Key is missing. Please configure it in Settings.", severity="error")
            return
        self.app.push_screen(FetchScreen())

    @on(Button.Pressed, "#dash-browse")
    def action_browse(self):
        self.app.push_screen(BrowseScreen())

    @on(Button.Pressed, "#dash-settings")
    def action_settings(self):
        self.app.push_screen(SettingsScreen())

    @on(Button.Pressed, "#dash-quit")
    def action_quit(self):
        self.app.exit()


class OrderbookApp(App):
    TITLE = "Polymarket Orderbook Manager"
    CSS = """
Screen {
    background: $surface;
}

#title-block {
    align: center middle;
    height: 5;
    margin-top: 1;
}

.app-title {
    text-style: bold;
    color: $accent;
    text-align: center;
}

#subtitle {
    text-align: center;
    color: $text-muted;
}

#dashboard, #fetch-container, #progress-container,
#browse-container, #settings-container {
    padding: 1 2;
}

#stats-panel {
    margin: 1 2;
    padding: 1 2;
    border: solid $primary;
}

#stats-box {
    padding: 1;
}

#dash-buttons {
    align: center middle;
    margin: 1;
}

#dash-buttons Button {
    margin: 0 1;
    min-width: 20;
}

#fetch-form {
    padding: 1;
}

.settings-form {
    padding: 1;
}

.settings-form Input {
    margin-bottom: 1;
}

#fetch-buttons {
    align: center middle;
}

#fetch-buttons Button {
    margin: 0 1;
    min-width: 15;
}

#estimate-results {
    margin-top: 1;
    padding: 1;
    border: solid $primary;
}

#progress-header {
    text-align: center;
    text-style: bold;
    margin-bottom: 1;
}

#progress-bar {
    margin: 1 0;
}

#progress-numbers {
    padding: 1;
}

#progress-errors {
    padding: 1;
    max-height: 5;
}

#current-slug-box {
    margin: 1 0;
    padding: 0 1;
    border: dashed $primary;
}

#progress-buttons {
    align: center middle;
    margin-top: 1;
}

#progress-buttons Button {
    margin: 0 1;
    min-width: 20;
}

#browse-toolbar {
    margin-bottom: 1;
}

#browse-tree {
    padding: 1;
    border: solid $primary;
    height: 80%;
}

.screen-title {
    text-style: bold;
    margin-bottom: 1;
}

.hidden {
    display: none;
}

#time-tabs {
    margin-top: 1;
    margin-bottom: 1;
    height: 12;
}

#custom-range {
    align: center middle;
    height: auto;
}

.date-col {
    width: 1fr;
    margin: 0 1;
}

.section-label {
    text-style: bold;
    margin-top: 1;
}
"""

    SCREENS: ClassVar[dict] = {}

    def on_mount(self):
        self.push_screen(DashboardScreen())


def main():
    app = OrderbookApp()
    app.run()


if __name__ == "__main__":
    main()
