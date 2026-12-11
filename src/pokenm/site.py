"""Export the database to a static website (site/): JSON data + a no-build HTML/JS front end.

    pokenm site     -> writes site/data/*.json
    pokenm serve    -> http://localhost:8000

Weekly change ("stock exchange" board):
  * primary: TCGPlayer market today vs the snapshot ~7 days earlier (needs >= 5 days of our own history)
  * fallback (first week): Cardmarket 7-day vs 30-day average SOLD price, only where the Cardmarket
    product plausibly matches the TCGPlayer card (30d avg within 0.4x-2.5x of TCGPlayer market).
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from .paths import ROOT
from .scoring import score as sc

SITE = ROOT / "site"
DATA = SITE / "data"
MIN_PRICE = 0.01  # every card with a TCGPlayer price


def _num(x, nd=2):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)


def _clean(o):
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def weekly_change(con, asof: str, df: pd.DataFrame) -> pd.DataFrame:
    h = pd.read_sql_query(
        """SELECT sku, date, market FROM price_snapshots WHERE source='tcgplayer' AND market IS NOT NULL
           AND date BETWEEN date(?, '-10 day') AND date(?, '-5 day')""", con, params=(asof, asof))
    past = h.sort_values("date").groupby("sku")["market"].last() if len(h) else pd.Series(dtype=float)
    out = pd.DataFrame(index=df.index)
    own = df["sku"].map(past)
    own_chg = df["market"] / own - 1
    # Fallback only where Cardmarket clearly tracks the same card: both 7d and 30d sold averages within
    # 0.6x-1.6x of the TCGPlayer market, and the implied move is plausible for one week (|chg| <= 40%).
    r30, r7 = df["cm_avg30"] / df["market"], df["cm_avg7"] / df["market"]
    cm_ok = r30.between(0.6, 1.6) & r7.between(0.6, 1.6)
    cm_chg = (df["cm_avg7"] / df["cm_avg30"] - 1).where(cm_ok)
    cm_chg = cm_chg.where(cm_chg.abs() <= 0.40)
    out["w"] = own_chg.where(own.notna(), cm_chg)
    out["wb"] = np.where(own.notna(), "tcg7d", np.where(cm_chg.notna(), "cm7v30", None))
    return out


def export(con, out: Path = SITE) -> dict:
    data = out / "data"
    (data / "hist").mkdir(parents=True, exist_ok=True)
    df = sc.compute(con, keep_all=True)
    asof, r2 = df.attrs["asof"], df.attrs.get("r2")
    df = df[df["market"] >= MIN_PRICE].copy()
    df = df.join(weekly_change(con, asof, df))

    cards = []
    for r in df.itertuples():
        cards.append({
            "s": r.sku, "id": r.card_id, "n": r.name, "no": r.number, "set": r.set_name, "sid": r.set_id,
            "rel": r.release_date, "pr": r.printing, "r": r.rarity, "pk": r.pokemon if isinstance(r.pokemon, str) else None,
            "dex": int(r.dex) if pd.notna(r.dex) else None, "t": r.tier, "f": r.family if isinstance(r.family, str) else None,
            "img": r.image_url, "tp": int(r.tcgplayer_id) if pd.notna(r.tcgplayer_id) else None,
            "tot": int(r.printed_total) if pd.notna(r.printed_total) else None,
            "m": _num(r.price_ref), "lo": _num(r.lowest_ask), "fv": _num(r.fair_value),
            "w": _num(r.w, 4), "wb": r.wb, "bk": r.bucket if isinstance(r.bucket, str) else None,
            "bh": _num(r.boom_hold, 1), "bf": _num(r.boom_flip, 1),
            "c": [_num(getattr(r, k), 0) for k in "VPSMCL"],
            "fl": json.loads(r.flags), "ca": list(r.catalysts),
            "sd": _num(getattr(r, "sale_days_14", None), 0), "ps": r.price_source,
        })

    cards += cardmarket_only_cards(con, asof, set(df["sku"]))

    # Pokemon index (for search + Pokemon pages)
    pk = (df[df["pokemon"].notna()].groupby("pokemon")
          .agg(dex=("dex", "first"), tier=("tier", "first"), family=("family", "first"),
               pop=("base_popularity", "first"), n=("sku", "count"), top=("price_ref", "max"))
          .reset_index())
    pokemon = [{"name": r.pokemon, "dex": int(r.dex) if pd.notna(r.dex) else None, "t": r.tier,
                "f": r.family if isinstance(r.family, str) else None, "pop": _num(r.pop, 0), "n": int(r.n),
                "top": _num(r.top)} for r in pk.itertuples()]

    # Price history shards per set: {sku: [[date, market, lowest_ask], ...]} (last 365 days)
    h = pd.read_sql_query(
        """SELECT p.sku, c.set_id, p.date, p.market, p.lowest_ask FROM price_snapshots p JOIN cards c ON c.sku=p.sku
           WHERE p.source='tcgplayer' AND p.date >= date(?, '-365 day')""", con, params=(asof,))
    h = h[h["sku"].isin(df["sku"])]
    for sid, g in h.groupby("set_id"):
        shard = {sku: [[d, _num(m), _num(lo)] for d, m, lo in zip(gg["date"], gg["market"], gg["lowest_ask"])]
                 for sku, gg in g.sort_values("date").groupby("sku")}
        (data / "hist" / f"{sid}.json").write_text(json.dumps(shard, separators=(",", ":")))

    days = con.execute("SELECT COUNT(DISTINCT date) FROM price_snapshots WHERE source='tcgplayer'").fetchone()[0]
    meta = {"asof": asof, "n_cards": len(cards), "history_days": days, "r2": _num(r2, 2),
            "weekly_basis": "tcg7d" if days >= 6 else "cm7v30"}
    meta.update(export_ja(con, data))
    (data / "cards.json").write_text(json.dumps(_clean(cards), separators=(",", ":"), allow_nan=False))
    (data / "pokemon.json").write_text(json.dumps(_clean(pokemon), separators=(",", ":"), allow_nan=False))
    (data / "meta.json").write_text(json.dumps(meta))
    return meta


def cardmarket_only_cards(con, asof: str, have: set) -> list[dict]:
    """English cards with no TCGPlayer price on TCGdex (WOTC promos, Shiny Vaults, Trainer Galleries...).
    Priced from Cardmarket (EUR -> USD); unpriced ones are kept so they're searchable. Not scored."""
    from .ingest.tcgdex_ja import eur_usd
    fx = eur_usd(con, asof)
    df = pd.read_sql_query(
        """WITH cm AS (SELECT p.* FROM price_snapshots p
                       JOIN (SELECT sku, MAX(date) d FROM price_snapshots WHERE source='cardmarket' GROUP BY sku) l
                         ON l.sku=p.sku AND l.d=p.date AND p.source='cardmarket')
           SELECT c.*, s.name AS set_name, s.release_date, s.printed_total, po.tier, po.family,
                  cm.market AS trend, cm.avg7, cm.avg30
           FROM cards c LEFT JOIN sets s ON s.id=c.set_id LEFT JOIN pokemon po ON po.name=c.pokemon
           LEFT JOIN cm ON cm.sku=c.sku
           WHERE NOT EXISTS (SELECT 1 FROM price_snapshots t WHERE t.sku=c.sku AND t.source='tcgplayer')""", con)
    df = df[~df["sku"].isin(have)]
    # TCGdex sometimes maps several different cards to one Cardmarket product (e.g. XY promos) -> price unusable
    shared = {r[0] for r in con.execute(
        """SELECT cardmarket_id FROM cards WHERE cardmarket_id IS NOT NULL
           GROUP BY cardmarket_id HAVING COUNT(DISTINCT card_id) > 1""")}
    out = []
    for r in df.itertuples():
        eur = next((float(v) for v in (r.trend, r.avg30, r.avg7) if v is not None and not pd.isna(v) and v > 0), None)
        if pd.notna(r.cardmarket_id) and int(r.cardmarket_id) in shared:
            eur = None
        out.append({
            "s": r.sku, "id": r.card_id, "n": r.name, "no": r.number, "set": r.set_name, "sid": r.set_id,
            "rel": r.release_date, "pr": r.printing, "r": r.rarity, "pk": r.pokemon if isinstance(r.pokemon, str) else None,
            "dex": int(r.dex) if pd.notna(r.dex) else None, "t": r.tier if isinstance(r.tier, str) else None,
            "f": r.family if isinstance(r.family, str) else None, "img": r.image_url,
            "tp": int(r.tcgplayer_id) if pd.notna(r.tcgplayer_id) else None,
            "tot": int(r.printed_total) if pd.notna(r.printed_total) else None,
            "m": _num(eur * fx) if eur else None, "eur": _num(eur), "lo": None, "fv": None, "w": None, "wb": None,
            "bk": None, "bh": None, "bf": None, "c": [None] * 6, "fl": [], "ca": [], "sd": None, "ps": "cardmarket",
        })
    return out


def export_ja(con, data: Path) -> dict:
    """Japanese cards -> site/data/cards_ja.json (separate file; the site loads it only in Japanese mode)."""
    from . import config

    last = con.execute("SELECT MAX(date) FROM price_snapshots WHERE source='cardmarket_ja'").fetchone()[0]
    if not last:
        return {"ja_cards": 0}
    fx = con.execute("SELECT rate FROM fx_rates WHERE pair='EURUSD' ORDER BY date DESC LIMIT 1").fetchone()
    fx = fx[0] if fx else 1.08
    df = pd.read_sql_query(
        """WITH px AS (SELECT p.* FROM price_snapshots p
                       JOIN (SELECT sku, MAX(date) d FROM price_snapshots WHERE source='cardmarket_ja' GROUP BY sku) l
                         ON l.sku=p.sku AND l.d=p.date AND p.source='cardmarket_ja')
           SELECT j.*, px.market AS trend, px.lowest_ask AS low, px.avg7, px.avg30, po.tier
           FROM jp_cards j LEFT JOIN px ON px.sku=j.sku LEFT JOIN pokemon po ON po.name=j.pokemon""", con)
    en = config.ja_sets()

    def eur(r):  # best single EUR value: trend, else 30d avg, else 7d avg
        for v in (r.trend, r.avg30, r.avg7):
            if v is not None and not pd.isna(v) and v > 0:
                return float(v)
        return None

    cards = []
    for r in df.itertuples():
        e = eur(r)
        # rough "recent move": 7d vs 30d sold average, only with enough price to be meaningful
        w = None
        if r.avg7 and r.avg30 and not pd.isna(r.avg7) and not pd.isna(r.avg30) and r.avg30 >= 1:
            w = r.avg7 / r.avg30 - 1
            w = w if abs(w) <= 0.6 else None
        cards.append({
            "s": r.sku, "id": r.card_id, "n": r.name, "pk": r.pokemon, "dex": int(r.dex) if pd.notna(r.dex) else None,
            "no": r.number, "set": en.get(str(r.set_id).lower()) or r.set_name, "sjp": r.set_name, "sid": r.set_id,
            "rel": r.release_date, "pr": r.variant, "r": r.rarity, "img": r.image_url, "t": r.tier,
            "tp": int(r.tcgplayer_id) if pd.notna(r.tcgplayer_id) else None,
            "cm": int(r.cardmarket_id) if pd.notna(r.cardmarket_id) else None,
            "m": _num(e * fx) if e else None, "eur": _num(e), "lo": _num(r.low * fx) if pd.notna(r.low) and r.low else None,
            "w": _num(w, 4), "jp": 1,
        })
    (data / "cards_ja.json").write_text(json.dumps(_clean(cards), separators=(",", ":"), ensure_ascii=False, allow_nan=False))
    return {"ja_cards": len(cards), "ja_asof": last, "eur_usd": _num(fx, 4)}


def serve(port: int = 8000):
    import functools
    import http.server

    class NoCache(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            self.send_header("Cache-Control", "no-cache")
            super().end_headers()

    handler = functools.partial(NoCache, directory=str(SITE))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"Serving {SITE} at http://localhost:{port}  (Ctrl+C to stop)")
        httpd.serve_forever()
