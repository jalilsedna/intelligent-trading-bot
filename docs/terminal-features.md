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

## Run it

```bash
export TERMINAL_URL="https://terminal.noneborderboys.name"
export TERMINAL_TOKEN="<token>"       # only if the terminal API is behind the Bearer gate

CFG=configs/config-terminal-features-1d.jsonc
python -m scripts.download        -c $CFG   # binance daily klines
python -m scripts.terminal_source -c $CFG   # <-- pull the mt_* panel into terminal.csv
python -m scripts.merge           -c $CFG   # join klines + terminal on the daily raster
python -m scripts.features        -c $CFG
python -m scripts.labels          -c $CFG
python -m scripts.train           -c $CFG
python -m scripts.signals         -c $CFG   # backtest / signal scores
```

For the online service, run `scripts.terminal_source` on the same daily cadence (cron, after
each close) so `terminal.csv` stays current before `merge`.

### Terminal symbol

The terminal resolves crypto as `BTC-USD` / `BTCUSD`. The config sets
`terminal_source.symbol = "BTCUSD"` while ITB's `symbol` stays `BTCUSD​T` for binance. Change
`terminal_source.symbol` if you track a different pair. If the terminal returns
`{ok: false}`, that symbol isn't on its crypto path.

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
