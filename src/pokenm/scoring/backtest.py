"""Backtest: does each component predict forward price change?

For every past score date with a snapshot `horizon` days later, compute the forward log return of the
TCGPlayer market price and the Spearman rank correlation (information coefficient, IC) with each
component, per bucket. Positive, stable IC => keep/increase that weight. Needs >= horizon days of data.
"""
from __future__ import annotations

import pandas as pd


def run(con, horizon: int = 28, profile: str = "hold") -> pd.DataFrame:
    s = pd.read_sql_query("SELECT * FROM scores WHERE profile=?", con, params=(profile,))
    p = pd.read_sql_query("SELECT sku, date, market FROM price_snapshots WHERE source='tcgplayer'", con)
    if s.empty or p.empty:
        return pd.DataFrame()
    p["date"] = pd.to_datetime(p["date"])
    s["date"] = pd.to_datetime(s["date"])
    s["fwd_date"] = s["date"] + pd.Timedelta(days=horizon)
    fwd = p.rename(columns={"date": "fwd_date", "market": "fwd_market"})
    m = s.merge(fwd, on=["sku", "fwd_date"], how="inner")
    if m.empty:
        return pd.DataFrame()
    import numpy as np
    m["fwd_ret"] = np.log(m["fwd_market"] / m["price"])
    rows = []
    for (bucket, date), g in m.groupby(["bucket", "date"]):
        if len(g) < 20:
            continue
        row = {"bucket": bucket, "date": date.date(), "n": len(g)}
        for c in ("V", "P", "S", "M", "C", "L", "boom"):
            row[c] = g[c].corr(g["fwd_ret"], method="spearman")
        rows.append(row)
    res = pd.DataFrame(rows)
    if res.empty:
        return res
    return res.groupby("bucket")[["V", "P", "S", "M", "C", "L", "boom"]].mean().round(3)
