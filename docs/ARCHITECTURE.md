# Architecture

## Pipeline
1. **Ingest** (`src/pokenm/ingest/`)
   - `tcgdex.py`: the backbone. It lists every collectible English card by rarity (~10k cards; TCG Pocket digital rarities are excluded) and fetches each card's TCGPlayer prices (market, low, mid, high per printing) and Cardmarket prices (trend, plus 1/7/30-day sold averages in EUR). One row per printing per day goes into `price_snapshots`.
     - *Daily mode* refetches cards worth ≥ $2 at the last snapshot, plus any new cards.
     - `--full` refetches everything. Run it weekly.
   - `ebay_browse.py`: optional. Active eBay listings (lowest ask and count) for the top-N scored cards.
   - `manual_import.py`: sold comps pasted from eBay "Sold" or TCGPlayer "Latest Sales". Graded titles are rejected.
   - `news_rss.py`: headlines from PokeBeach, pokemon.com and ICv2, matched against Pokémon names. Matches become suggested catalysts.
   - `trends.py`: optional, weekly. Google Trends z-score per S/A-tier Pokémon (unofficial API).
2. **Storage**: SQLite in `data/pokenm.db` (schema in `src/pokenm/schema.sql`).
3. **Features** (`scoring/features.py`): latest price, own-history stats, sold-comp stats, popularity, set age and era, and catalyst decay.
4. **Fair value** (`scoring/fair_value.py`): a ridge regression of log(price) on card attributes across the whole universe.
5. **Score** (`scoring/score.py`): the V/P/S/M/C/L components, then the Flip and Hold profiles, flags and fee-aware margin. Results are saved to `scores` daily for backtesting.
6. **Output**: the Streamlit dashboard (`dashboard/app.py`) and the `pokenm screen` / `pokenm card` CLI.

## Database
| Table / view | Purpose |
|---|---|
| `sets` | Release date, era, print-run proxy |
| `cards` | One row per **printing** (`sku = card_id|printing`), with Pokémon, dex, rarity, art type, TCGPlayer id |
| `pokemon` | Popularity, tier and family, loaded from config |
| `price_snapshots` | Daily rows per source. **Market** (sold-based) and **lowest_ask** (asking price) are separate columns. Cardmarket `avg1/7/30` are sold averages. |
| `sales` | Individual completed NM sales (comps) |
| `buckets_2wk_snapshots`, `buckets_2wk_sales` | Views grouped into 14-day periods anchored at Monday 2024-01-01: avg/min/max market, avg ask, n_sales, avg sold total |
| `catalysts`, `news_items`, `trend_signals` | Popularity-shift inputs |
| `scores` | Daily score history per profile (the backtest input) |
| `watchlist`, `purchases` | Your positions, which feed later evaluation |

## Seeding and updating
- **Day 0:** `pokenm init && pokenm ingest --full && pokenm score`. History starts today. Cardmarket 7d/30d sold averages give a momentum signal from day one.
- **Daily (launchd, 9:15am):** `pokenm daily` = ingest (daily mode), then news, then score.
- **Weekly:** `pokenm ingest --full` (picks up cards that crossed $2), `pokenm trends`, and review the catalysts.
- **Ongoing:** paste eBay and TCGPlayer sold comps for cards you're seriously considering. Once a card has ≥3 NM comps in 30 days, its reference price switches from TCGPlayer market to the median of those comps, and its momentum and liquidity switch to real sold volume.
- **After 8 weeks:** own-history value (the 26-week median discount) blends into V automatically. **After 4+ weeks** `pokenm backtest` starts producing ICs.
- **Scaling:** the schema is plain SQL. Moving to PostgreSQL only needs the `julianday` bucket views rewritten with `date_trunc`, if you ever outgrow SQLite.
