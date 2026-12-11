"""Japanese cards from TCGdex (api.tcgdex.net/v2/ja), priced from Cardmarket (EUR).

Japanese cards are a separate universe: no TCGPlayer prices, not scored, used for search,
card pages and collection tracking. Cardmarket splits Japanese printings into separate products:
  * normal / holo variants   -> plain fields (trend, avg7, avg30, low)
  * reverse variants         -> "-holo" fields (Cardmarket's reverse-holo price for that product)
  * a 2nd reverse variant    -> special reverse pattern (e.g. Poke Ball / Master Ball mirror) -> "reverse-2"
Cardmarket is a European market; treat these as rough values and check eBay sold listings.
"""
from __future__ import annotations

import datetime as dt
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from .tcgdex import _get, _session

BASE = "https://api.tcgdex.net/v2/ja"
FX_URL = "https://api.frankfurter.app/latest?from=EUR&to=USD"
FX_FALLBACK = 1.08


def eur_usd(con, today: str) -> float:
    """Today's EUR->USD rate (ECB via frankfurter.app), cached in fx_rates; falls back to the last known rate."""
    row = con.execute("SELECT rate FROM fx_rates WHERE pair='EURUSD' AND date=?", (today,)).fetchone()
    if row:
        return row[0]
    try:
        r = _session.get(FX_URL, timeout=15)
        r.raise_for_status()
        rate = float(r.json()["rates"]["USD"])
        con.execute("INSERT OR REPLACE INTO fx_rates(date,pair,rate) VALUES (?,?,?)", (today, "EURUSD", rate))
        con.commit()
        return rate
    except (requests.RequestException, KeyError, ValueError):
        last = con.execute("SELECT rate FROM fx_rates WHERE pair='EURUSD' ORDER BY date DESC LIMIT 1").fetchone()
        return last[0] if last else FX_FALLBACK


def _dex_names(con) -> dict[int, str]:
    """dex number -> English species name, learned from the English card table."""
    out = {}
    for dex, name, n in con.execute(
            """SELECT dex, pokemon, COUNT(*) n FROM cards WHERE dex>0 AND pokemon IS NOT NULL
               GROUP BY dex, pokemon ORDER BY n DESC"""):
        out.setdefault(int(dex), name)
    for dex, name in con.execute("SELECT dex, name FROM pokemon WHERE dex>0"):
        out[int(dex)] = name  # popularity list wins
    return out


def _variant_prices(cm: dict, vtype: str):
    if not cm:
        return None
    sfx = "-holo" if vtype.startswith("reverse") and cm.get("avg30-holo") is not None else ""
    vals = {k: cm.get(f"{k}{sfx}") for k in ("trend", "low", "avg1", "avg7", "avg30")}
    if all(v in (None, 0) for v in vals.values()):
        return None
    return vals


def store_card(con, card: dict, today: str, dex_names: dict, sets: dict) -> int:
    set_id = (card.get("set") or {}).get("id")
    s = sets.get(set_id) or {}
    dex = (card.get("dexId") or [None])[0]
    pokemon = dex_names.get(int(dex)) if dex else None
    image = card.get("image")
    variants = card.get("variants_detailed") or []
    if not variants:  # older payloads: one product on the card
        variants = [{"type": "normal", "pricing": card.get("pricing") or {}}]
    rows, seen = [], {}
    for v in variants:
        vtype = v.get("type") or "normal"
        base = "-".join([*(v.get("stamp") or []), *([v["subtype"]] if v.get("subtype") else []), vtype])
        seen[base] = seen.get(base, 0) + 1
        name = base if seen[base] == 1 else f"{base}-{seen[base]}"
        cm = (v.get("pricing") or {}).get("cardmarket") or {}
        tp_id = (v.get("thirdParty") or {}).get("tcgplayer")
        rows.append((name, cm.get("idProduct"), _variant_prices(cm, vtype), tp_id))
    priced = [r for r in rows if r[1] or r[2]]
    rows = priced or rows[:1]  # always keep at least one row so the card is searchable
    n = 0
    for vname, cm_id, px, tp_id in rows:
        sku = f"ja:{card['id']}|{vname}"
        con.execute(
            """INSERT INTO jp_cards(sku,card_id,variant,set_id,set_name,release_date,number,name,pokemon,dex,rarity,
                                    image_url,cardmarket_id,tcgplayer_id,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(sku) DO UPDATE SET set_name=excluded.set_name, release_date=excluded.release_date,
                 name=excluded.name, pokemon=excluded.pokemon, dex=excluded.dex, rarity=excluded.rarity,
                 image_url=excluded.image_url, cardmarket_id=excluded.cardmarket_id,
                 tcgplayer_id=excluded.tcgplayer_id, updated_at=excluded.updated_at""",
            (sku, card["id"], vname, set_id, s.get("name"), s.get("releaseDate"), card.get("localId"), card.get("name"),
             pokemon, dex, card.get("rarity"), f"{image}/high.webp" if image else None, cm_id, tp_id, today),
        )
        if px:
            con.execute(
                """INSERT OR REPLACE INTO price_snapshots(sku,source,date,market,lowest_ask,avg1,avg7,avg30)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (sku, "cardmarket_ja", today, px["trend"] or None, px["low"] or None, px["avg1"], px["avg7"], px["avg30"]),
            )
        n += 1
    return n


def ingest(con, workers: int = 8, limit: int | None = None, progress=print) -> dict:
    today = dt.date.today().isoformat()
    rate = eur_usd(con, today)
    dex_names = _dex_names(con)
    set_ids = [s["id"] for s in (_get(f"{BASE}/sets") or [])]
    sets = {}
    for sid in set_ids:
        s = _get(f"{BASE}/sets/{urllib.parse.quote(sid)}") or {}
        sets[sid] = {"name": s.get("name"), "releaseDate": s.get("releaseDate")}
    ids = sorted({c["id"] for c in (_get(f"{BASE}/cards") or [])})
    if limit:
        ids = ids[:limit]
    progress(f"Fetching {len(ids)} Japanese cards from TCGdex (EUR->USD {rate:.4f})...")
    stored = failed = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_get, f"{BASE}/cards/{urllib.parse.quote(i)}"): i for i in ids}
        for k, f in enumerate(as_completed(futs), 1):
            try:
                card = f.result()
            except Exception:
                failed += 1
                continue
            if not card or "id" not in card:
                failed += 1
                continue
            stored += store_card(con, card, today, dex_names, sets)
            if k % 1000 == 0:
                con.commit()
                progress(f"  {k}/{len(ids)} cards, {stored} variants stored")
    con.commit()
    return {"cards_requested": len(ids), "variants_stored": stored, "failed": failed, "date": today, "eur_usd": rate}


def due(con, days: int = 7) -> bool:
    """Japanese prices are refreshed weekly (they're only used for collection value)."""
    last = con.execute("SELECT MAX(date) FROM price_snapshots WHERE source='cardmarket_ja'").fetchone()[0]
    return last is None or (dt.date.today() - dt.date.fromisoformat(last)).days >= days
