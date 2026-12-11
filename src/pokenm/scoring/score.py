"""Boom / undervaluation score.

Components (0-100):
  V  Value       percentile (within price bucket) of log(fair/price), blended with own-history discount
  P  Popularity  base Pokemon popularity + artwork multiplier + search-trend z   (absolute)
  S  Scarcity    set age + rarity tier + print-run proxy (+ pop report if available)  (absolute)
  M  Momentum    volume-up/price-lagging when sold comps exist; otherwise early-move price proxy + supply tightness
  C  Catalyst    decayed news/media/event impact for that Pokemon (absolute)
  L  Liquidity   used as a multiplier: Lmult = floor + (1-floor) * L/100

Boom = sum(w * component) * Lmult - penalties + popularity premium (S/A tier)
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .. import config
from . import fair_value
from .features import build


def pct(s: pd.Series, by: pd.Series) -> pd.Series:
    return s.groupby(by).rank(pct=True, na_option="keep").mul(100).fillna(50)


def early_move(x: pd.Series) -> pd.Series:
    """Reward a modest up-move (0..+15%); penalise big pumps (already ran) and declines."""
    return np.where(x <= 0.15, x, 0.15 - 1.5 * (x - 0.15))


def bucket_of(price: float, buckets: dict) -> str | None:
    for name, (lo, hi) in buckets.items():
        if lo <= price < hi:
            return name
    return None


def net_margin(buy_ask: pd.Series, sell: pd.Series) -> pd.Series:
    f = config.fees()
    e, sh = f["ebay"], f["shipping"]
    fixed = np.where(sell > e["fixed_threshold"], e["fixed_large"], e["fixed_small"])
    ship = np.where(sell < sh["pwe_max_value"], sh["pwe"], sh["bmwt"])
    return sell * (1 - e["pct"]) - fixed - ship - (buy_ask + f["buy_shipping"])


def compute(con, asof: str | None = None, keep_all: bool = False) -> pd.DataFrame:
    """Score cards. keep_all=True also returns cards outside the $ buckets (their score fields are NaN)."""
    W = config.weights()
    rm = config.rarity_map()
    df = build(con, asof)
    asof = df.attrs["asof"]

    # ---- fair value on the full universe, then restrict to screener buckets ----
    fv = fair_value.fit_predict(df)
    r2, coef = fv.attrs.get("r2"), fv.attrs.get("coef")
    df["fair_value"] = fv
    df["bucket"] = df["price_ref"].map(lambda p: bucket_of(p, W["buckets"]))
    if not keep_all:
        df = df[df["bucket"].notna()].copy()
    b = df["bucket"]

    # ---- V ----
    peer = np.log(df["fair_value"] / df["price_ref"])
    own = np.log(df["median_26wk"] / df["price_ref"])
    has_hist = df["hist_days"].fillna(0) >= 56
    w_own = W["value_blend_own_history"]
    df["V_raw"] = np.where(has_hist, (1 - w_own) * peer + w_own * own, peer)
    df["V"] = pct(df["V_raw"], b)

    # ---- P ----
    pm = W["popularity_mix"]
    art = df["art_type"].map(rm["art_multiplier"]).fillna(20)
    trend = (50 + 15 * df["trend_z"].fillna(0).clip(-3, 3)).clip(0, 100)
    df["P"] = pm["base"] * df["base_popularity"] + pm["art"] * art + pm["trend"] * trend

    # ---- S ----
    sm = W["scarcity_mix"]
    tier = df["rarity"].map(lambda r: rm["rarities"].get(r, rm["default"])["tier"]).astype(float)
    tier = np.where((df["rarity"] == "Rare") & df["printing"].str.contains("holo") &
                    ~df["printing"].str.contains("reverse"), 50, tier)
    age = (100 * np.log1p(df["age_years"].clip(upper=25)) / np.log1p(25))
    printp = (df["print_score"] + np.where(df["age_years"] > 2.5, 5, 0)).clip(upper=100)
    w_sum = sm["age"] + sm["rarity"] + sm["print"]  # pop-report weight redistributed (no PSA data yet)
    df["S"] = (sm["age"] * age + sm["rarity"] * tier + sm["print"] * printp) / w_sum

    # ---- M ----
    has_vol = (df["n_sales_prior8wk"].fillna(0) >= 2)
    vol_growth = np.log((df["n_sales_2wk"].fillna(0) + 0.5) / (df["n_sales_prior8wk"].fillna(0) / 4 + 0.5))
    px_growth = (df["px_2wk"] / df["px_prior8wk"] - 1).fillna(0)
    z = lambda s: (s - s.mean()) / (s.std() or 1)
    m_vol = z(vol_growth) - 0.7 * z(px_growth).clip(lower=0)
    cm_mom = np.log(df["cm_avg7"] / df["cm_avg30"]).replace([np.inf, -np.inf], np.nan)
    own_mom = df["chg_4wk"]
    mom = own_mom.where(own_mom.notna(), cm_mom).fillna(0)
    tight = (df["lowest_ask"] / df["market"]).clip(0.5, 1.5).fillna(1) - 1
    m_proxy = 0.5 * early_move(mom) / 0.15 + 0.5 * tight / 0.5
    df["M_raw"] = np.where(has_vol, m_vol, m_proxy)
    df["M"] = pct(pd.Series(df["M_raw"], index=df.index), b)
    df["momentum_basis"] = np.where(has_vol, "sold volume", np.where(own_mom.notna(), "own 4wk price", "cardmarket 7d/30d"))

    # ---- L ----
    spread = (1 - ((df["market"] - df["lowest_ask"]).abs() / df["market"]).clip(0, 1)).fillna(0.5)
    # Cardmarket sale-days (days in last 14 with a sale) once >= 7 days observed; else ask/market spread only.
    has_cm_days = df["cm_days_obs"].fillna(0) >= 7
    sale_days = (df["cm_sale_days_14"].fillna(0) / df["cm_days_obs"].clip(lower=1).fillna(1)).clip(0, 1)
    l_proxy = np.where(has_cm_days, 0.6 * sale_days + 0.4 * spread, spread)
    l_sales = df["n_sales_30d"].fillna(0)
    df["L_raw"] = np.where(l_sales >= 3, 1 + np.log1p(l_sales), l_proxy)
    df["L"] = pct(pd.Series(df["L_raw"], index=df.index), b)
    lmult = W["liquidity_floor"] + (1 - W["liquidity_floor"]) * df["L"] / 100

    # ---- flags & penalties ----
    pen = W["penalties"]
    flags = [[] for _ in range(len(df))]
    penalty = np.zeros(len(df))
    knife = ((cm_mom < np.log(0.8)) | (own_mom < np.log(0.8))) & ~(has_vol & (vol_growth > 0))
    recent = df["days_since_release"].fillna(9999) < W["recent_set_days"]
    reprint = df["reprint_risk"].map(bool) & df["art_type"].isin(["holo", "other", "classic"])
    illiquid = df["L"] < 20
    cond = df["era"].isin(["WOTC", "EX"])
    ask_only = df["cm_avg7"].isna() & (df["n_sales_30d"].fillna(0) == 0)
    if True:  # expose for the website / dashboard
        df["sale_days_14"] = np.where(has_cm_days, df["cm_sale_days_14"], np.nan)
    deal = df["lowest_ask"] < 0.85 * df["market"]
    for i, (k, r, rp, il, co, ao, dl, rr, cneg) in enumerate(zip(
            knife, recent, reprint, illiquid, cond, ask_only, deal, df["reprint_risk"], df["C_negative"])):
        if k:
            penalty[i] += pen["falling_knife"]; flags[i].append("FALLING KNIFE: price down >20% (4wk / CM 7d vs 30d)")
        if r:
            penalty[i] += pen["recent_set"]; flags[i].append("RECENT SET (<90d): prices still settling")
        if rp:
            penalty[i] += pen["reprint_risk"]; flags[i].append("REPRINT RISK: " + "; ".join(rr))
        if cneg < 0:
            penalty[i] += -0.5 * cneg; flags[i].append("NEGATIVE CATALYST (e.g. rotation)")
        if il:
            flags[i].append("ILLIQUID: thin sales; hard to exit")
        if co:
            flags[i].append("CONDITION RISK: vintage raw 'NM' is often LP; demand photos")
        if ao:
            flags[i].append("LOW CONFIDENCE: no sold-average data")
        if dl:
            flags[i].append("BELOW-MARKET ASK (<85% of market): possible buy; verify condition/photos")
    df["penalty"] = penalty
    df["flags"] = [json.dumps(f) for f in flags]
    df["premium"] = df["tier"].map(W["popularity_premium"]).fillna(0)

    df["net_margin"] = net_margin(df["lowest_ask"].fillna(df["market"]), df["price_ref"])
    df["net_margin_at_fair"] = net_margin(df["lowest_ask"].fillna(df["market"]),
                                          np.minimum(df["fair_value"], df["price_ref"] * 1.5))

    for prof, w in W["profiles"].items():
        base = sum(w[k] * df[k] for k in ("V", "P", "S", "M", "C"))
        df[f"boom_{prof}"] = (base * lmult - df["penalty"] + df["premium"]).round(1)

    if keep_all:
        out = df["bucket"].isna()
        df.loc[out, ["V", "P", "S", "M", "C", "L", "boom_flip", "boom_hold"]] = np.nan
    df.attrs["asof"] = asof
    df.attrs["r2"] = r2
    df.attrs["coef"] = coef
    return df


def save(con, df: pd.DataFrame):
    asof = df.attrs["asof"]
    for prof in config.weights()["profiles"]:
        con.executemany(
            """INSERT OR REPLACE INTO scores(sku,date,profile,bucket,price,fair_value,V,P,S,M,C,L,boom,net_margin,flags)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(r.sku, asof, prof, r.bucket, r.price_ref, r.fair_value, r.V, r.P, r.S, r.M, r.C, r.L,
              getattr(r, f"boom_{prof}"), r.net_margin, r.flags) for r in df.itertuples()],
        )
    con.commit()


SCREEN_COLS = ["boom", "name", "number", "set_name", "printing", "rarity", "pokemon", "tier", "price_ref",
               "lowest_ask", "fair_value", "V", "P", "S", "M", "C", "L", "net_margin", "flags"]


def screen(df: pd.DataFrame, bucket: str, profile: str, top: int = 20, popular_only: bool = False,
           family: str | None = None, hide_flags: tuple = ()) -> pd.DataFrame:
    d = df[df["bucket"] == bucket].copy()
    if popular_only:
        d = d[d["tier"].isin(["S", "A"])]
    if family:
        d = d[d["family"] == family]
    for f in hide_flags:
        d = d[~d["flags"].str.contains(f)]
    d["boom"] = d[f"boom_{profile}"]
    return d.sort_values("boom", ascending=False).head(top)
