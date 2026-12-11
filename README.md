# PokeNM: raw Near Mint Pokémon card undervaluation screener

A personal system that finds **raw (ungraded) NM English Pokémon cards** that look cheap relative to their
popularity, scarcity, momentum and upcoming catalysts. It works in three price buckets: **$5–20, $20–50 and $50–100**.
It uses free data only.

```
TCGdex (TCGPlayer + Cardmarket prices, daily) ─┐
eBay Browse API (active asks, optional)        ├─> SQLite (daily snapshots, sold comps, 2-week buckets)
Manual sold comps (eBay / TCGPlayer)           │        │
RSS news → suggested catalysts                 ┘        ▼
                     features → peer fair-value model → Boom score (Flip / Hold) → flags
                                                        ▼
                                  Streamlit dashboard  +  `pokenm screen` CLI
```

## Quick start
```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pokenm init
.venv/bin/pokenm ingest --full        # ~10k cards, 10–20 min the first time
.venv/bin/pokenm score
.venv/bin/pokenm screen --bucket 20-50 --profile hold --popular
.venv/bin/pokenm card "Mimikyu"       # explains every component for matching cards
.venv/bin/streamlit run dashboard/app.py
```
To schedule the daily job: `cp scripts/com.pokenm.daily.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.pokenm.daily.plist`

## Website: PokeNM Exchange
```bash
.venv/bin/pokenm site     # export site/data/*.json from the database (the daily job does this too)
.venv/bin/pokenm serve    # http://localhost:8000
```
- **Market (home):** Pokémon sprite border, a weekly-movers ticker, a Popular Index, top gainers and losers by price range, undervalued picks (hold/flip), catalyst watch and popular Pokémon.
- **Search:** any card or Pokémon, with autosuggest. Press `/` to focus. Nicknames like "moonbreon" work.
- **Pokémon pages:** every printing, sortable by price, weekly change, Boom or newest, plus family links (e.g. all Eeveelutions).
- **Card pages:** market, lowest ask, fair value, score breakdown, flags, price history, and buy links to TCGPlayer (NM), eBay Buy It Now (raw), eBay sold comps and PriceCharting.
- **🇺🇸 English / 🇯🇵 Japanese menu** next to the search box. Search, suggestions, Pokémon pages and the home page show one language at a time.
  Japanese cards (~14k variants from TCGdex) are priced from Cardmarket in euros, converted to USD, and refreshed weekly by the daily job
  (`pokenm ingest-ja` runs it by hand). English names for popular Japanese sets are in `config/ja_sets.yaml`. Japanese cards are not Boom-scored.
- **Watchlist** (with target prices) and **Collection**: cost basis, value, P/L, an English/Japanese split, condition (value discounted for LP/MP/HP/DMG),
  your own value override, inline editing, **bulk add** (paste `card | qty | paid | condition`, one per line, review the matches, then add all),
  and CSV export for spreadsheets. These are stored only in your browser, so use Export to back them up.

**Share it (GitHub Pages):** `.venv/bin/pokenm publish` exports the site and pushes it to the `gh-pages` branch. It's live at https://lando2722.github.io/PokemonNMpredictor/, which is **public**. The daily job publishes automatically (`pokenm daily --no-publish` turns that off). One-time setup: repo Settings → Pages → Source "Deploy from a branch" → `gh-pages` / `(root)`.

For the first 7 days, "weekly change" is estimated from Cardmarket 7-day vs 30-day sold averages, used only where Cardmarket clearly tracks the same card. After that it's TCGPlayer market vs ~7 days ago.

## Docs
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): pipeline, database, update plan
- [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md): what each source gives, cost, reliability, limits
- [docs/SCORING.md](docs/SCORING.md): the Boom formula, normalisation, and how to tune it
- [docs/PLAYBOOK.md](docs/PLAYBOOK.md): how to use it day to day on TCGPlayer and eBay

## Config you'll edit
| File | What |
|---|---|
| `config/popularity.csv` | Pokémon popularity 0–100, tier (S/A/B/C), family (e.g. `eeveelution`) |
| `config/trainers.csv` | Popularity of trainers, for full-art and SIR supporter cards |
| `config/catalysts.yaml` | News/media/event catalysts (movie, anniversary, set, rotation…) |
| `config/weights.yaml` | Profile weights, popularity premium, penalties, buckets |
| `config/rarity_map.yaml` | Rarity tiers, art multipliers, era print-run proxies |
| `config/fees.yaml` | eBay/TCGPlayer fee and shipping assumptions |

> Not financial advice. Pokémon prices are driven by collector sentiment, and the scores show where to look, not what to buy.
