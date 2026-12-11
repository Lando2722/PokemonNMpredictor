# Data sources

The budget is **free only**, so here is what each source really provides for *raw NM* cards.

| Source | Cost | Gives | History depth | Reliability / caveats |
|---|---|---|---|---|
| **TCGdex** `api.tcgdex.net/v2/en` | Free, open, no key | Card metadata; TCGPlayer market/low/mid/high per printing (USD); Cardmarket trend + **avg1/avg7/avg30 sold averages** (EUR) | Current snapshot only, so **we build history by snapshotting daily** | Updated daily. Community-run, so be polite (6 workers). TCGPlayer "market" is a recent-sales average and mostly reflects NM. |
| **pokemontcg.io** | Free key | Metadata; TCGPlayer prices for older sets | Snapshot | As of Dec 2026, newer sets have only price links and no prices, and the API is intermittently 502. It is not used, but it's a fallback if TCGdex goes down. |
| **eBay Browse API** | Free developer account | **Active** listings: lowest ask and count | None | 5k calls/day. Sold data (Marketplace Insights) is restricted to approved partners, so sold comps are imported by hand. |
| **Manual comps** (eBay "Sold items", TCGPlayer "Latest Sales") | Free, ~1 min per card | Real NM completed sales | As far back as the site shows (eBay ~90 days) | The gold standard for valuation. Paste into the dashboard. Graded titles are auto-rejected. |
| **RSS news** (PokeBeach, pokemon.com, ICv2) | Free | Headlines, matched to Pokémon | Rolling | Suggestions only. You confirm them as catalysts. **As of 2026-12-11 none of the default feed URLs return items** (PokeBeach 403, ICv2 404, pokemon.com no RSS). Edit `FEEDS` in `src/pokenm/ingest/news_rss.py` with working feeds. Until then, add catalysts by hand in the dashboard. |
| **Google Trends** (pytrends) | Free, unofficial | Search-interest z-score | 12 months | Rate-limits and breaks sometimes. Run weekly at most. |
| **PSA population** | Free API key, low daily cap | Graded pop as a scarcity proxy | n/a | Not wired in yet. The S formula redistributes its 20% weight until it is. |

## Sold volume: what we can and can't get
- **Cardmarket sale-days (automated, free):** TCGdex's Cardmarket `avg1` (1-day sold average) is *carried forward* when nothing sells, so whether it's present tells you nothing. It **changes** only on days with a sale, though. `cm_activity()` counts those days per 14-day window. It's a sales-frequency proxy for the EU market, available after ~7 daily snapshots, and it feeds Liquidity and the card page.
- **eBay Terapeak (manual, free with a seller account):** Seller Hub → Research shows sold count and average sold price for up to 3 years. Every two weeks, check your watchlist cards and paste the comps into the dashboard.
- **TCGPlayer Latest Sales (manual):** each product page lists recent sales with condition. Filter to NM.
- **Not used:** TCGPlayer's internal sales-history endpoints and eBay scraping (both against the sites' terms), and eBay Marketplace Insights (restricted). True automated NM sold counts need a paid API.

## Paid options for later
- **Pokemon Price Tracker / JustTCG / PokeInvest / PriceCharting API**: these add sold volume and deeper history. Plug any of them in as another `source` in `price_snapshots` or as `sales` rows. The scoring already prefers sold comps and real volume when they exist.
- **TCGPlayer's own sales-history data** (via its website's internal endpoints) would give 2-week volume directly. It's undocumented and not a public API, so it is **not** used here. Decide for yourself whether it's acceptable under TCGPlayer's terms before adding it.

## Asking vs sold
- `market`, `avg1/7/30` and `sales` are **sold-derived**.
- `lowest_ask` and `ebay_active` are **asks**.
- Valuation (V, the fair-value fit) uses sold-derived prices only. Asks are used for liquidity/tightness and for "can I buy below value right now".
