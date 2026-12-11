# Day-to-day playbook

## Every morning (5–10 min)
1. The launchd job ran `pokenm daily` at 9:15 (ingest, news, score). Open the dashboard: `.venv/bin/streamlit run dashboard/app.py`.
2. **Screener:** go through the bucket tabs.
   - Use **hold** for collection/investment buys and **flip** for 1–3 month plays.
   - Tick *Popular only* to focus on S/A tier (Pikachu, Eeveelutions, Charizard, Mimikyu, Gengar…).
   - Use the *Family* filter to sweep, say, every Eeveelution.
3. **Catalysts & news:** read the matched headlines. Is a Pokémon getting a movie role, anime arc, game feature, set spotlight or Worlds moment? Add it as a catalyst (impact 20–80, half-life 60–180d). The scores update immediately.

## Before you buy any card
1. Open **Card detail**. Check:
   - V: is it cheap against its peers and against its own history?
   - M basis: real volume or a proxy?
   - Every flag.
2. **Get sold comps (the step that matters most):**
   - **eBay:** click *eBay sold comps*. The search already excludes PSA/BGS/CGC/graded/lot/Japanese. Ignore listings with off-centre or whitened photos and anything described as "LP" or "played". Paste 5–10 clean NM sales into the comps box as `YYYY-MM-DD, price, shipping`.
   - **TCGPlayer:** click *NM listings*, then **Latest Sales**, and paste the NM ones (source = tcgplayer).
   - With ≥3 comps, the card's reference price switches to the median of real sales.
3. **Decide on price:**
   - Buy only at or below the median NM sold price. For holds, aim for ≤ fair value × 0.8.
   - "Net @mkt" shows the fee drag. A hold needs about 20% appreciation to break even on resale.
4. **Condition checks for raw cards:**
   - Ask for front and back photos and look at corners, edges and surface.
   - Vintage (CONDITION RISK) "NM" is often LP.
   - SWSH/SV cards can come off-centre from the pack.
   - Prefer TCGPlayer Direct or eBay sellers with returns and 99%+ feedback.
5. **Watch instead of buy** when the ask is above your target. Add the card to the watchlist with a target price. The Watchlist tab shows `at_target` when the lowest ask drops to it.

## Where to hunt
- **TCGPlayer:** filter by *Near Mint*, *English*, sort by *Price + Shipping*. Bundle several cards from one seller to spread the shipping. TCGPlayer Direct is the most reliable for condition.
- **eBay:**
  - Saved searches with the exclusions above, sorted *Newly listed*.
  - Use *Make offer* at 10–15% under ask on Best Offer listings.
  - Auctions ending at odd hours often close under market.
- Flagged BELOW-MARKET ASK listings are worth a look first, but low prices are often explained by condition, a different printing, or the Japanese version.

## Weekly (20 min)
- `pokenm ingest --full` (picks up newly relevant cards) and optionally `pokenm trends`.
- Review the watchlist and log purchases in the dashboard.
- Re-read catalysts: expire ones that played out and add newly announced sets, anime and movies.

## Monthly
- `pokenm backtest` once there are 4+ weeks of data. Adjust weights in small steps (see SCORING.md).
- Update `popularity.csv` tiers when sentiment shifts.

## Red flags that override a high score
- The price drop coincides with an announced **reprint** or a new printing of the same art.
- Thin sales: 1–2 comps a month means you may not be able to exit near market.
- A recent spike driven by one influencer or video tends to mean-revert.
- The set is under 3 months old. Modern sets usually drift down until the print run dries up.
