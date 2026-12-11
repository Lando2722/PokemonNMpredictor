"""Optional: Google Trends interest per Pokemon via pytrends (unofficial; may rate-limit or break).

Stores a 30-day vs 180-day z-score proxy in trend_signals. Run occasionally (weekly), not daily,
and only for the Pokemon you care about (default: S/A tier).
"""
from __future__ import annotations

import datetime as dt
import time


def refresh(con, names: list[str] | None = None, sleep_s: float = 5.0) -> dict:
    try:
        from pytrends.request import TrendReq
    except ImportError as e:
        raise RuntimeError("pip install pytrends") from e
    names = names or [r[0] for r in con.execute("SELECT name FROM pokemon WHERE tier IN ('S','A') AND dex>0")]
    py = TrendReq(hl="en-US", tz=300)
    today = dt.date.today().isoformat()
    out = {}
    for n in names:
        kw = f"{n} pokemon card"
        try:
            py.build_payload([kw], timeframe="today 12-m", geo="US")
            df = py.interest_over_time()
        except Exception as e:
            out[n] = f"error: {e}"
            time.sleep(sleep_s * 3)
            continue
        if df.empty:
            continue
        s = df[kw].astype(float)
        recent, base = s.tail(4).mean(), s.tail(26)
        z = 0.0 if base.std() == 0 else float((recent - base.mean()) / base.std())
        con.execute("INSERT OR REPLACE INTO trend_signals VALUES (?,?,?,?)", (n, today, "google_trends_z", z))
        out[n] = round(z, 2)
        time.sleep(sleep_s)
    con.commit()
    return out
