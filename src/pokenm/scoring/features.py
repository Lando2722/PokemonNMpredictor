"""Build one feature row per SKU (card printing) from the database."""
from __future__ import annotations

import datetime as dt
import json
import math

import numpy as np
import pandas as pd

from .. import config


# ---------------- catalysts ----------------
def catalyst_value(c: dict, today: dt.date) -> float:
    """Decayed impact after announcement + ramp toward an upcoming event (within 365 days)."""
    try:
        announced = dt.date.fromisoformat(str(c["announced"])[:10])
    except (ValueError, TypeError):
        return 0.0
    if announced > today:
        return 0.0
    impact = float(c["impact"])
    days_since = (today - announced).days
    val = impact * math.exp(-days_since / max(float(c.get("half_life_days") or 90), 1))
    ev = str(c.get("event_date") or "")[:10]
    if ev:
        try:
            days_to = (dt.date.fromisoformat(ev) - today).days
            if 0 <= days_to <= 365:
                val += impact * 0.5 * (1 - days_to / 365)
        except ValueError:
            pass
    return val


def catalyst_matches(target: list, pokemon: str | None, dex: int | None, family: str | None) -> bool:
    for t in target:
        if t == "all":
            return True
        if isinstance(t, int) and dex is not None and t == dex:
            return True
        if isinstance(t, str):
            if t.startswith("family:") and family and t.split(":", 1)[1] == family:
                return True
            if pokemon and t.lower() == pokemon.lower():
                return True
    return False


def catalyst_scores(rows: pd.DataFrame, catalysts: list[dict], today: dt.date) -> pd.DataFrame:
    """Return per-row C (0-100), negative component, reprint-risk titles and catalyst titles."""
    active = [c for c in catalysts if c.get("confirmed", True)]
    vals = {c["id"]: catalyst_value(c, today) for c in active}
    out = []
    cache = {}
    for pokemon, dex, family in zip(rows["pokemon"], rows["dex"], rows["family"]):
        pokemon = pokemon if isinstance(pokemon, str) else None
        family = family if isinstance(family, str) else None
        key = (pokemon, dex, family)
        if key not in cache:
            total, reprint, titles = 0.0, [], []
            d = int(dex) if dex is not None and not pd.isna(dex) else None
            for c in active:
                if catalyst_matches(c.get("target") or [], pokemon, d, family):
                    total += vals[c["id"]]
                    if abs(vals[c["id"]]) >= 1 and "all" not in (c.get("target") or []):
                        titles.append(f"{c['title']} ({vals[c['id']]:+.0f})")
                    if c.get("reprint_risk") and (today - dt.date.fromisoformat(str(c["announced"])[:10])).days < 365:
                        reprint.append(c["title"])
            cache[key] = (min(100.0, max(0.0, total)), min(0.0, total), reprint, titles)
        out.append(cache[key])
    return pd.DataFrame(out, columns=["C", "C_negative", "reprint_risk", "catalysts"], index=rows.index)


def catalysts_from_db(con) -> list[dict]:
    res = []
    for r in con.execute("SELECT * FROM catalysts"):
        d = dict(r)
        d["target"] = json.loads(d["target"] or "[]")
        d["confirmed"] = bool(d["confirmed"])
        res.append(d)
    return res


# ---------------- base table ----------------
def load_base(con, asof: str | None = None) -> pd.DataFrame:
    asof = asof or con.execute("SELECT MAX(date) FROM price_snapshots WHERE source='tcgplayer'").fetchone()[0]
    q = """
    WITH tp AS (SELECT * FROM price_snapshots WHERE source='tcgplayer' AND date=?),
         cm AS (SELECT * FROM price_snapshots WHERE source='cardmarket' AND date=?),
         eb AS (SELECT sku, lowest_ask AS ebay_low, listing_count AS ebay_listings, MAX(date) AS ebay_date
                FROM price_snapshots WHERE source='ebay_active' AND date<=? GROUP BY sku)
    SELECT c.sku, c.card_id, c.printing, c.name, c.number, c.pokemon, c.dex, c.rarity, c.art_type,
           c.tcgplayer_id, c.image_url, s.name AS set_name, s.id AS set_id, s.release_date, s.era, s.print_score,
           s.printed_total, p.base_popularity, p.tier, p.family,
           tp.market, tp.lowest_ask, tp.mid, tp.high,
           cm.market AS cm_trend, cm.avg1 AS cm_avg1, cm.avg7 AS cm_avg7, cm.avg30 AS cm_avg30,
           eb.ebay_low, eb.ebay_listings
    FROM cards c JOIN tp ON tp.sku=c.sku
    LEFT JOIN cm ON cm.sku=c.sku
    LEFT JOIN eb ON eb.sku=c.sku
    LEFT JOIN sets s ON s.id=c.set_id
    LEFT JOIN pokemon p ON p.name=c.pokemon
    WHERE tp.market IS NOT NULL AND tp.market > 0
    """
    df = pd.read_sql_query(q, con, params=(asof, asof, asof))
    df.attrs["asof"] = asof
    return df


def history_features(con, asof: str) -> pd.DataFrame:
    h = pd.read_sql_query(
        "SELECT sku, date, market FROM price_snapshots WHERE source='tcgplayer' AND market IS NOT NULL AND date<=?",
        con, params=(asof,))
    if h.empty:
        return pd.DataFrame(columns=["sku", "hist_days", "median_26wk", "chg_4wk"])
    h["date"] = pd.to_datetime(h["date"])
    end = pd.Timestamp(asof)
    g = h[h["date"] >= end - pd.Timedelta(days=182)].groupby("sku")
    out = pd.DataFrame({"hist_days": g["date"].nunique(), "median_26wk": g["market"].median()})
    # market ~28 days ago (closest snapshot in [21, 35] days back)
    past = h[(h["date"] <= end - pd.Timedelta(days=21)) & (h["date"] >= end - pd.Timedelta(days=35))]
    past = past.sort_values("date").groupby("sku")["market"].last()
    now = h[h["date"] == end].set_index("sku")["market"]
    out["chg_4wk"] = np.log(now / past).reindex(out.index)
    return out.reset_index()


def sales_features(con, asof: str) -> pd.DataFrame:
    s = pd.read_sql_query(
        "SELECT sku, sold_at, price+shipping AS total FROM sales WHERE is_sold=1 AND condition='NM' AND sold_at<=?",
        con, params=(asof,))
    cols = ["sku", "sold_median_30d", "n_sales_30d", "n_sales_2wk", "n_sales_prior8wk", "px_2wk", "px_prior8wk"]
    if s.empty:
        return pd.DataFrame(columns=cols)
    s["sold_at"] = pd.to_datetime(s["sold_at"])
    end = pd.Timestamp(asof)
    d = (end - s["sold_at"]).dt.days
    rows = []
    for sku, grp in s.assign(d=d).groupby("sku"):
        last30 = grp[grp.d < 30]
        w2 = grp[grp.d < 14]
        p8 = grp[(grp.d >= 14) & (grp.d < 70)]
        rows.append((sku, last30.total.median() if len(last30) else np.nan, len(last30), len(w2), len(p8),
                     w2.total.median() if len(w2) else np.nan, p8.total.median() if len(p8) else np.nan))
    return pd.DataFrame(rows, columns=cols)


def cm_activity(con, asof: str) -> pd.DataFrame:
    """Cardmarket sale-days proxy: days in the last 14 where the 1-day sold average changed.

    Cardmarket's avg1 is carried forward when nothing sells, so a change means at least one sale that day.
    Needs >= 7 daily snapshots to be meaningful; before that `cm_days_obs` < 7 and callers ignore it.
    """
    h = pd.read_sql_query(
        """SELECT sku, date, avg1 FROM price_snapshots WHERE source='cardmarket' AND avg1 IS NOT NULL
           AND date > date(?, '-15 day') AND date <= ? ORDER BY sku, date""", con, params=(asof, asof))
    if h.empty:
        return pd.DataFrame(columns=["sku", "cm_sale_days_14", "cm_days_obs"])
    h["changed"] = h.groupby("sku")["avg1"].diff().fillna(0).abs() > 1e-9
    g = h.groupby("sku")
    return pd.DataFrame({"cm_sale_days_14": g["changed"].sum(), "cm_days_obs": g["date"].count() - 1}).reset_index()


def trend_features(con) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT pokemon, value AS trend_z FROM trend_signals t
           WHERE source='google_trends_z' AND date=(SELECT MAX(date) FROM trend_signals WHERE pokemon=t.pokemon)""",
        con)


def build(con, asof: str | None = None) -> pd.DataFrame:
    df = load_base(con, asof)
    asof = df.attrs["asof"]
    today = dt.date.fromisoformat(asof)
    df = df.merge(history_features(con, asof), on="sku", how="left")
    df = df.merge(sales_features(con, asof), on="sku", how="left")
    df = df.merge(cm_activity(con, asof), on="sku", how="left")
    df = df.merge(trend_features(con), on="pokemon", how="left")
    num = ["market", "lowest_ask", "mid", "high", "cm_trend", "cm_avg1", "cm_avg7", "cm_avg30", "ebay_low",
           "ebay_listings", "hist_days", "median_26wk", "chg_4wk", "sold_median_30d", "n_sales_30d", "n_sales_2wk",
           "n_sales_prior8wk", "cm_sale_days_14", "cm_days_obs", "px_2wk", "px_prior8wk", "trend_z", "base_popularity", "print_score", "dex",
           "printed_total"]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    rel = pd.to_datetime(df["release_date"], errors="coerce")
    df["age_years"] = ((pd.Timestamp(today) - rel).dt.days / 365.25).clip(lower=0).fillna(1.0)
    df["days_since_release"] = (pd.Timestamp(today) - rel).dt.days
    no_dex = df["dex"].isna()
    df["base_popularity"] = df["base_popularity"].fillna(pd.Series(np.where(no_dex, 40, 50), index=df.index))
    df["tier"] = df["tier"].fillna(pd.Series(np.where(no_dex, "T", "C"), index=df.index))
    df["print_score"] = df["print_score"].fillna(50)
    df["era"] = df["era"].fillna("OTHER")
    cat = catalyst_scores(df, catalysts_from_db(con), today)
    df = pd.concat([df, cat], axis=1)
    # Reference price: prefer actual NM sold comps when we have >= 3 in the last 30 days.
    use_sold = df["n_sales_30d"].fillna(0) >= 3
    df["price_ref"] = np.where(use_sold, df["sold_median_30d"], df["market"]).astype(float)
    df["price_source"] = np.where(use_sold, "sold_comps_30d", "tcgplayer_market")
    df.attrs["asof"] = asof
    return df
