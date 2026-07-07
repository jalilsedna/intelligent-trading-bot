# Training on market-terminal features (A/B)

This fork can train on the **market-terminal** signal system's lookahead-free reads as
features. market-terminal is a signal-generation system (multi-factor macro / positioning /
structure / volatility); it exposes a **feature panel** endpoint that replays its
price-derived reads *point-in-time* so they can be joined here without lookahead bias.

**Boundary:** market-terminal is signal-only and read-only. This integration only *pulls*
research over HTTP. ITB keeps its own venue/execution and any Binance trade keys — nothing
flows back to the terminal.

## What you get

`scripts/terminal_source.py` fetches `GET {TERMINAL_URL}/factor-history/{symbol}` and writes
`{data_folder}/{symbol}/terminal.csv` with a daily `timestamp` and these `mt_*` columns:

| Column | Meaning | Trained on? |
|---|---|---|
| `mt_structure_bias` | SMC market-structure bias (+1/−1/0) | ✅ |
| `mt_profile_bias` | market-profile location bias (+1/−1/0) | ✅ |
| `mt_regime_score` | mean-reversion composite 0–1 | ✅ |
| `mt_vol_pct` | realized-vol percentile 0–100 | ✅ |
| `mt_momentum` | sign(close − SMA50) (+1/−1/0) | ✅ |
| `mt_realized_vol` | annualized realized vol | ✅ |
| `mt_macro_dgs10`, `mt_macro_usdbroad` | 10y yield + broad USD (opt-in) | ✅ |
| `mt_structure_trend`, `mt_price_regime` | categorical labels | ⛔ (need one-hot) |

The dedicated config `configs/config-terminal-features-1d.jsonc` runs **daily** so the
terminal panel aligns 1:1 with daily klines. It trains a LightGBM (`gb`) model on the
numeric `mt_*` features plus minimal price context — so you can A/B whether the terminal's
reads add edge over price-only features.

## No Binance account needed

The config uses the **Yahoo Finance** venue (`"venue": "yahoo"`), which downloads BTC-USD
daily OHLC via `yfinance` — **keyless, no account, no API key**. The Binance keys in the
other sample configs are only for *live trading*, which is out of scope here (and the
terminal side never executes anyway). Telegram is optional too — only the notification
output uses it; training + backtest don't.

## Run it

```bash
export TERMINAL_URL="https://terminal.noneborderboys.name"
export TERMINAL_TOKEN="<token>"       # only if the terminal API is behind the Bearer gate

CFG=configs/config-terminal-features-1d.jsonc
python -m scripts.download        -c $CFG   # Yahoo BTC-USD daily klines (keyless)
python -m scripts.terminal_source -c $CFG   # <-- pull the mt_* panel into terminal.csv
python -m scripts.merge           -c $CFG   # join klines + terminal on the daily raster
python -m scripts.features        -c $CFG
python -m scripts.labels          -c $CFG
python -m scripts.train           -c $CFG
python -m scripts.predict         -c $CFG   # score the trained models -> predictions.csv
python -m scripts.signals         -c $CFG   # backtest / signal scores
```

For the online service, run `scripts.terminal_source` on the same daily cadence (cron, after
each close) so `terminal.csv` stays current before `merge`.

### Symbols

ITB downloads Yahoo's `BTC-USD` (config `symbol`), and the terminal source pulls
`terminal_source.symbol = "BTC-USD"` (the terminal's crypto path resolves it to `BTCUSD`).
Change both if you track a different pair. If the terminal returns `{ok: false}`, that
symbol isn't on its crypto path. Yahoo BTC-USD history starts ~2014; the terminal panel
starts wherever its crypto history begins — earlier rows simply have empty `mt_*` and drop
out of training.

## Fallback: terminal-only (no Yahoo, no Binance)

`yfinance` can be flaky (Yahoo rate-limits / changes its API). If `scripts.download` gives
you trouble, use **`configs/config-terminal-only-1d.jsonc`** instead: it sets
`terminal_source.include_ohlc = true`, so the terminal export carries raw
`open/high/low/close/volume` too and becomes the **sole** data source — price *and* `mt_*`
features from one pull. No download step:

```bash
CFG=configs/config-terminal-only-1d.jsonc
python -m scripts.terminal_source -c $CFG   # price + features from the terminal
python -m scripts.merge   -c $CFG
python -m scripts.features -c $CFG
python -m scripts.labels  -c $CFG
python -m scripts.train   -c $CFG
python -m scripts.predict -c $CFG   # score the trained models -> predictions.csv
python -m scripts.signals -c $CFG
```

The terminal sources BTC OHLC via FMP, so this needs neither a Binance account nor Yahoo.

## Deploy as a sibling (behind the shared Caddy edge)

Runs like the other siblings (Alice / MiroFish): its own container on the `web` Docker
network, its Binance keys in its own `.env` on that box — never in market-terminal. Example
Caddy block (in the gitignored `deploy/sites/siblings.caddy` on the VPS):

```
itb.noneborderboys.name {
    reverse_proxy itb:8080          # whatever port service/server exposes, if you run the service
}
```

## A/B baseline

To measure the terminal's contribution, clone the config to a price-only variant: drop the
`terminal` data source, the `mt_*` entries from `train_features`, and `scripts.terminal_source`
from the run. Compare the two `scripts.signals` / `simulate` outputs.
