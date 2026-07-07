import json
import os
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import click
import pandas as pd

from service.App import *

"""
Pull a lookahead-free feature panel from the market-terminal signal system and store it as
an ITB data source (CSV), so its point-in-time reads can be merged and trained on as
features. See docs/terminal-features.md.

market-terminal is signal-only: this script READS a research feed over HTTP. No orders,
no keys flow the other way. Endpoint: GET {TERMINAL_URL}/factor-history/{symbol}.

Config (optional block in the ITB config file):

    "terminal_source": {
        "symbol": "BTCUSD",       // terminal symbol (defaults to the config `symbol`)
        "lookback_days": 2000,
        "include_macro": true,
        "file": "terminal"         // -> {data_folder}/{symbol}/terminal.csv
    }

Environment:
    TERMINAL_URL    e.g. https://terminal.noneborderboys.name   (required)
    TERMINAL_TOKEN  Bearer token if the terminal API is gated    (optional)
"""


def _fetch_panel(base_url: str, token: str, symbol: str, lookback_days: int,
                 include_macro: bool, include_ohlc: bool) -> dict:
    qs = urllib.parse.urlencode({
        "lookback_days": lookback_days,
        "include_macro": "true" if include_macro else "false",
        "include_ohlc": "true" if include_ohlc else "false",
    })
    url = f"{base_url.rstrip('/')}/factor-history/{urllib.parse.quote(symbol)}?{qs}"
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310 — operator-controlled URL
        payload = json.loads(resp.read().decode("utf-8"))
    # REST responses are wrapped in an Envelope ({data, provider, freshness}); the MCP tool
    # returns the panel directly. Accept either.
    return payload.get("data", payload)


@click.command()
@click.option('--config_file', '-c', type=click.Path(), default='', help='Configuration file name')
def main(config_file):
    load_config(config_file)

    time_column = App.config["time_column"]
    data_path = Path(App.config["data_folder"])
    symbol = App.config["symbol"]

    opts = App.config.get("terminal_source", {}) or {}
    term_symbol = opts.get("symbol", symbol)
    lookback_days = int(opts.get("lookback_days", 2000))
    include_macro = bool(opts.get("include_macro", True))
    include_ohlc = bool(opts.get("include_ohlc", False))
    file_name = opts.get("file", "terminal")

    base_url = os.environ.get("TERMINAL_URL")
    if not base_url:
        print("ERROR: TERMINAL_URL is not set (e.g. https://terminal.example.name).")
        return
    token = os.environ.get("TERMINAL_TOKEN", "")

    now = datetime.now()
    print(f"Fetching terminal factor-history for {term_symbol} from {base_url} "
          f"(ohlc={include_ohlc}) ...")
    panel = _fetch_panel(base_url, token, term_symbol, lookback_days, include_macro, include_ohlc)

    if not panel or not panel.get("ok", True) or not panel.get("rows"):
        print(f"ERROR: terminal returned no panel ({panel.get('error') if panel else 'empty'}).")
        return

    df = pd.DataFrame(panel["rows"])
    # `date` (YYYY-MM-DD) -> the ITB time column at day-start, to align with the daily raster.
    df[time_column] = pd.to_datetime(df["date"]).dt.normalize()
    # Keep the mt_* reads. With include_ohlc the panel doubles as the price source, so also
    # keep open/high/low/close/volume (needed for klines + highlow labels); otherwise drop
    # them so this file merges beside a separate klines source without a `close` collision.
    price_cols = ["open", "high", "low", "close", "volume"] if include_ohlc else []
    keep = [time_column] + [c for c in price_cols if c in df.columns] \
        + [c for c in df.columns if c.startswith("mt_")]
    df = df[keep].sort_values(time_column).reset_index(drop=True)

    out_path = data_path / symbol / f"{file_name}.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_path, index=False)

    elapsed = datetime.now() - now
    print(f"Stored {len(df)} rows -> {out_path} "
          f"(through {panel.get('generated_through')}, macro={panel.get('macro')}) "
          f"in {str(elapsed).split('.')[0]}")


if __name__ == '__main__':
    main()
