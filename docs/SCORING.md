# Boom / undervaluation score

All six components run from 0 to 100.
- **V, M and L are percentile ranks within the card's price bucket** ($5–20, $20–50, $50–100), so a $6 card only competes with $5–20 cards.
- **P, S and C are absolute**, which keeps them interpretable. For example, C = 70 means a strong live catalyst.

```
Boom(profile) = ( wV·V + wP·P + wS·S + wM·M + wC·C ) × Lmult  −  penalties  +  popularity_premium(tier)
Lmult         = 0.5 + 0.5 · L/100
```

| | V | P | S | M | C |
|---|---|---|---|---|---|
| **flip** (≤3 months) | .25 | .15 | .05 | .30 | .25 |
| **hold** (1–3 years) | .25 | .30 | .25 | .05 | .15 |

The popularity premium is +10 for S-tier and +4 for A-tier Pokémon, per your emphasis on Pikachu, the Eeveelutions and other top Pokémon. Everything lives in `config/weights.yaml` and can be edited in the dashboard.

## Reference price (sold first)
`price_ref` is the median of your imported NM sold comps if a card has ≥3 in the last 30 days. Otherwise it's the TCGPlayer **market** price, which is based on recent sales. Asks never set the reference price.

## V: Value
1. **Peer fair value.** A ridge regression over the whole ~12k-printing universe:
   `log(price) ~ pop + pop² + rarity_tier + log(1+age) + print_proxy + is_trainer + art_type + era + printing + pop×chase_art`
   Then `peer = log(fair / price)`, where positive means cheap against comparable cards.
2. **Own history**, once a card has ≥56 days of snapshots: `own = log(median_26wk / price)`. The blend is `V_raw = 0.6·peer + 0.4·own`.
3. `V = percentile(V_raw)` within the bucket.

*The model can't see print runs inside an era.* Brand-new, heavily printed sets (e.g. 30th Celebration) can look "cheap" against older peers, so cross-check V against the RECENT SET flag and actual sold comps.

## P: Popularity
`P = 0.55·base_popularity + 0.25·art_multiplier + 0.20·trend`
- `base_popularity` comes from `config/popularity.csv` (Pokémon) and `config/trainers.csv` (supporters). Unknown Pokémon get 50 and trainers without an entry get 40.
- Art multipliers: SIR 100, secret/alt 85, IR 80, gold 70, classic 70, shiny 65, full art 60, holo 35, other 20.
- `trend = 50 + 15·z`, where z is the Google Trends 30-day vs. 6-month z-score clipped to ±3. It's 50 (neutral) until you run `pokenm trends`.

## S: Scarcity
`S = (0.35·age + 0.25·rarity_tier + 0.20·print_proxy) / 0.80`
- `age = 100·ln(1+years)/ln(26)`, capped at 25 years.
- `print_proxy` comes from the era (WOTC 92, EX 88, DPPt 82, HGSS 80, BW 70, XY 58, SM 48, SWSH 32, SV 25, ME 20), plus 5 if the set is older than 2.5 years (out of print).
- The PSA-population weight (0.20) is redistributed until PSA data is wired in.

## M: Momentum ("volume rising while price lags")
- **With sold volume** (≥2 comps in the prior 8 weeks): `M_raw = z(log vol_growth) − 0.7·max(0, z(px_growth))`, where
  - `vol_growth = (n_2wk + .5)/(n_prior8wk/4 + .5)`
  - `px_growth = median_2wk/median_prior8wk − 1`
- **Without volume** (the free-data default):
  - `M_raw = 0.5·early_move(mom)/0.15 + 0.5·(ask/market − 1)/0.5`
  - `mom` is our own 4-week TCGPlayer change once we have it. Until then it's Cardmarket `log(avg7/avg30)`, the 7-day vs 30-day **sold** averages.
  - `early_move` rewards 0 to +15% and penalises bigger run-ups (already priced in) and declines.
  - `ask/market` above 1 means the cheap copies have been bought (supply tightening).
- `M = percentile(M_raw)` within the bucket. The card page shows which basis was used.

## C: Catalyst (popularity shifts)
For each confirmed catalyst whose `target` matches the card's Pokémon (by dex number, `family:<name>`, trainer name, or `all`):
```
value = impact · e^(−days_since_announced / half_life)          (fades after the news)
      + impact · 0.5 · (1 − days_to_event / 365)                (builds into the event, if ≤ 1 yr away)
C = clip(Σ value, 0, 100);  a negative Σ becomes a penalty of 0.5·|Σ|
```
Example on 2026-12-11:
- **Entei**: the trailer was days ago (impact 60, half-life 90d) plus a ramp to Summer 2027, so C ≈ 72.
- **Mimikyu**: the movie was announced in Aug (impact 80, half-life 120d), so the news value has decayed, but the ramp grows as the release nears. C ≈ 54 today and about 70 or more by June 2027.

## L: Liquidity
- **With comps:** `1 + ln(1 + n_sales_30d)`.
- **Without comps:** `0.4·[sold yesterday on Cardmarket] + 0.2·[has 7d average] + 0.4·(1 − |market − low ask|/market)`.

It's a percentile within the bucket, applied as a multiplier, so an illiquid card can never top the list on value alone.

## Penalties and flags
| Flag | Rule | Effect |
|---|---|---|
| FALLING KNIFE | 4-wk or CM 7d/30d drop > 20% without rising volume | −15 |
| RECENT SET | released < 90 days ago | −10 |
| REPRINT RISK | confirmed reprint-type catalyst for that Pokémon in the last year, on plain/holo/classic art | −10 |
| NEGATIVE CATALYST | e.g. rotation | −0.5·|C| |
| ILLIQUID | L < 20 | flag |
| CONDITION RISK | WOTC/EX era | flag |
| LOW CONFIDENCE | no sold-average data | flag |
| BELOW-MARKET ASK | lowest ask < 85% of market | flag, often the buy, but verify condition |

## Fee-aware margin
`net@market = market·(1 − 13.25%) − eBay fixed fee − shipping − (lowest_ask + 1.31)`
This is what you'd net reselling today at market on eBay after buying at the lowest TCGPlayer ask. It is **usually negative**, because round-trip fees run about 15–25%. A card has to appreciate about 20% (or be bought well below market) to profit. That's why the $5–20 bucket suits holds and collection building better than flips.

## Tuning over time
1. Scores are saved daily to `scores`. After 4+ weeks, run `pokenm backtest --horizon 28` and, after 12 weeks, `--horizon 84`.
2. Each component's IC is its Spearman correlation with forward price change per bucket.
   - Raise the weights of components with stable positive IC (> 0.05).
   - Cut the ones near 0 or negative.
   - Move weights in steps of ≤ 0.05 per month so you don't overfit noise.
3. Recheck `popularity.csv` every quarter: new-set chase Pokémon, anime focus, and Worlds/movie tie-ins.
4. Log purchases. Comparing your actual results against the Boom score at the time of purchase is the honest test.
