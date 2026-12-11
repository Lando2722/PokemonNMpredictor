"""TCGdex ingest: card universe + daily TCGPlayer (USD) and Cardmarket (EUR) price snapshots.

TCGdex (https://tcgdex.dev) is free/open and refreshes TCGPlayer + Cardmarket prices daily.
We snapshot it every day to build our own price history.

Notes on semantics:
  * TCGPlayer `marketPrice` is derived from recent completed sales (NM-weighted) -> treated as SOLD-based value.
  * TCGPlayer `lowPrice` is the lowest active listing -> treated as an ASK.
  * Cardmarket avg1/avg7/avg30 are average SOLD prices over 1/7/30 days (EUR); null avg1 means no sale yesterday.
"""
from __future__ import annotations

import datetime as dt
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from .. import config

BASE = "https://api.tcgdex.net/v2/en"
UA = {"User-Agent": "pokenm/0.1 (personal price screener)"}
SKIP_PRICE_KEYS = {"unit", "updated"}

_session = requests.Session()
_session.headers.update(UA)


def _get(url, retries=3):
    for i in range(retries):
        try:
            r = _session.get(url, timeout=30)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if i == retries - 1:
                raise
            time.sleep(2 * (i + 1))


# ---------- name -> species / trainer resolution ----------
_PREFIX = re.compile(
    r"^(?:[A-Z][\w.\- ]*?'s |Mega |Dark |Light |Radiant |Shining |Hisuian |Alolan |Galarian |Paldean |Origin Forme |Black |White )+"
)
_SUFFIX = re.compile(
    r"(?:[\s-]+(?:ex|EX|GX|V|VMAX|VSTAR|V-UNION|LV\.X|BREAK|Prime|LEGEND|δ|☆|Star|◇|Prism Star|TAG TEAM|"
    r"Lv\.\s*\d+|G|GL|FB|C|E4|4|\[.*?\]|δ Delta Species))+$"
)


def species_from_name(name: str) -> str:
    n = name.split(" & ")[0]
    n = _PREFIX.sub("", n).strip()
    n = _SUFFIX.sub("", n).strip()
    return n


def resolve_pokemon(card: dict, pop_by_dex: dict, trainers: list[str]) -> tuple[str | None, int | None]:
    """Return (name used for popularity, dex) for a card."""
    dexes = card.get("dexId") or []
    if dexes:
        # Tag teams etc.: pick the most popular species on the card
        best = max(dexes, key=lambda d: pop_by_dex.get(d, (None, 0))[1])
        if best in pop_by_dex:
            return pop_by_dex[best][0], best
        return species_from_name(card.get("name", "")), best
    name = card.get("name", "")
    for t in trainers:
        if re.search(rf"\b{re.escape(t)}\b", name):
            return t, None
    return None, None


def classify(rarity: str, printing: str) -> tuple[float, str]:
    rm = config.rarity_map()
    spec = rm["rarities"].get(rarity, rm["default"])
    tier, art = spec["tier"], spec["art"]
    if rarity == "Rare" and "holo" in printing and "reverse" not in printing:
        tier, art = 50, "holo"
    return tier, art


def era_for(serie_id: str) -> tuple[str, float]:
    eras = config.rarity_map()["eras"]
    e = eras.get(serie_id, eras["default"])
    return e["era"], e["print"]


# ---------- listing ----------
def list_card_ids(exclude_series: list[str] | None = None) -> list[str]:
    """Every English card id on TCGdex, minus sets in excluded series (TCG Pocket is digital-only)."""
    skip = set()
    for serie in exclude_series or []:
        skip |= {s["id"] for s in ((_get(f"{BASE}/series/{serie}") or {}).get("sets") or [])}
    data = _get(f"{BASE}/cards") or []
    return sorted({c["id"] for c in data if c["id"].rsplit("-", 1)[0] not in skip})


def fetch_set(con, set_id: str):
    s = _get(f"{BASE}/sets/{urllib.parse.quote(set_id)}")
    if not s:
        return
    serie = (s.get("serie") or {}).get("id", "")
    era, print_score = era_for(serie)
    cc = s.get("cardCount") or {}
    con.execute(
        "INSERT OR REPLACE INTO sets(id,name,serie,release_date,printed_total,total,era,print_score) VALUES (?,?,?,?,?,?,?,?)",
        (s["id"], s.get("name"), serie, s.get("releaseDate"), cc.get("official"), cc.get("total"), era, print_score),
    )


def _cm_fields(cm: dict, printing: str):
    if not cm:
        return None, None, None, None
    use_holo = "reverse" in printing and cm.get("avg7-holo") is not None
    sfx = "-holo" if use_holo else ""
    return cm.get(f"trend{sfx}"), cm.get(f"avg1{sfx}"), cm.get(f"avg7{sfx}"), cm.get(f"avg30{sfx}")


def store_card(con, card: dict, today: str, pop_by_dex, trainers) -> int:
    pricing = card.get("pricing") or {}
    tp = pricing.get("tcgplayer") or {}
    cm = pricing.get("cardmarket") or {}
    pokemon, dex = resolve_pokemon(card, pop_by_dex, trainers)
    set_id = (card.get("set") or {}).get("id")
    rarity = card.get("rarity") or ""
    image = card.get("image")
    n = 0
    printings = {k: v for k, v in tp.items() if k not in SKIP_PRICE_KEYS and isinstance(v, dict)}
    if not printings:
        return store_card_cm_only(con, card, today, pokemon, dex, set_id, rarity, image, cm)
    for printing, p in printings.items():
        sku = f"{card['id']}|{printing}"
        _, art = classify(rarity, printing)
        con.execute(
            """INSERT INTO cards(sku,card_id,printing,set_id,number,name,pokemon,dex,rarity,art_type,tcgplayer_id,
                                 cardmarket_id,image_url,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(sku) DO UPDATE SET name=excluded.name, pokemon=excluded.pokemon, dex=excluded.dex,
                 rarity=excluded.rarity, art_type=excluded.art_type, tcgplayer_id=excluded.tcgplayer_id,
                 cardmarket_id=excluded.cardmarket_id, image_url=excluded.image_url, updated_at=excluded.updated_at""",
            (sku, card["id"], printing, set_id, card.get("localId"), card.get("name"), pokemon, dex, rarity, art,
             p.get("productId"), cm.get("idProduct"), f"{image}/high.webp" if image else None, today),
        )
        con.execute(
            "INSERT OR REPLACE INTO price_snapshots(sku,source,date,market,lowest_ask,mid,high) VALUES (?,?,?,?,?,?,?)",
            (sku, "tcgplayer", today, p.get("marketPrice"), p.get("lowPrice"), p.get("midPrice"), p.get("highPrice")),
        )
        trend, a1, a7, a30 = _cm_fields(cm, printing)
        if any(v is not None for v in (trend, a7, a30)):
            con.execute(
                "INSERT OR REPLACE INTO price_snapshots(sku,source,date,market,avg1,avg7,avg30) VALUES (?,?,?,?,?,?,?)",
                (sku, "cardmarket", today, trend, a1, a7, a30),
            )
        n += 1
    return n


_CM_PRINTING = {"holo": "holofoil", "reverse": "reverse-holofoil", "normal": "normal"}


def store_card_cm_only(con, card, today, pokemon, dex, set_id, rarity, image, cm) -> int:
    """Cards TCGdex has no TCGPlayer price for (e.g. WOTC promos, Shiny Vaults, Trainer Galleries).
    Stored one row per variant with the TCGPlayer product id (for buy links) and a Cardmarket snapshot.
    They are not scored (no TCGPlayer data); the website prices them from Cardmarket in USD."""
    variants = card.get("variants_detailed") or [{"type": "normal"}]
    single = len(variants) == 1
    n, seen = 0, set()
    for v in variants:
        vtype = v.get("type") or "normal"
        stamps = [x for x in (v.get("stamp") or []) if x]
        # TCGdex variant tags are unreliable for single-product cards: only call it reverse when there are several
        kind = ("holofoil" if vtype == "holo" else "normal") if single else _CM_PRINTING.get(vtype, vtype)
        printing = "-".join([*stamps, kind])
        if printing in seen:
            continue
        seen.add(printing)
        sku = f"{card['id']}|{printing}"
        _, art = classify(rarity, printing)
        third = v.get("thirdParty") or {}
        con.execute(
            """INSERT INTO cards(sku,card_id,printing,set_id,number,name,pokemon,dex,rarity,art_type,tcgplayer_id,
                                 cardmarket_id,image_url,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(sku) DO UPDATE SET name=excluded.name, pokemon=excluded.pokemon, dex=excluded.dex,
                 rarity=excluded.rarity, art_type=excluded.art_type, tcgplayer_id=excluded.tcgplayer_id,
                 cardmarket_id=excluded.cardmarket_id, image_url=excluded.image_url, updated_at=excluded.updated_at""",
            (sku, card["id"], printing, set_id, card.get("localId"), card.get("name"), pokemon, dex, rarity, art,
             third.get("tcgplayer"), cm.get("idProduct") or third.get("cardmarket"),
             f"{image}/high.webp" if image else None, today),
        )
        # one product -> plain Cardmarket fields; several -> reverse variants use the "-holo" fields
        trend, a1, a7, a30 = _cm_fields(cm, "normal" if single else printing)
        if any(x not in (None, 0) for x in (trend, a7, a30)):
            con.execute(
                "INSERT OR REPLACE INTO price_snapshots(sku,source,date,market,avg1,avg7,avg30) VALUES (?,?,?,?,?,?,?)",
                (sku, "cardmarket", today, trend or None, a1, a7, a30),
            )
        n += 1
    return n


def ingest(con, full: bool = False, min_price: float = 2.0, workers: int = 6, limit: int | None = None,
           progress=print) -> dict:
    today = dt.date.today().isoformat()
    pop_by_dex = {r["dex"]: (r["name"], r["base_popularity"]) for r in con.execute("SELECT * FROM pokemon WHERE dex>0")}
    trainers = [r["name"] for r in con.execute("SELECT name FROM pokemon WHERE dex=0")]

    all_ids = list_card_ids(config.rarity_map().get("exclude_series", ["tcgp"]))
    known = {r[0] for r in con.execute("SELECT DISTINCT card_id FROM cards")}
    if full or not known:
        ids = all_ids
    else:
        # Daily mode: cards worth >= min_price last time, plus anything new.
        keep = {r[0] for r in con.execute(
            """SELECT DISTINCT c.card_id FROM cards c JOIN price_snapshots p ON p.sku=c.sku AND p.source='tcgplayer'
               WHERE p.date=(SELECT MAX(date) FROM price_snapshots WHERE sku=c.sku AND source='tcgplayer')
                 AND p.market >= ?""", (min_price,))}
        # Cheap cards (< min_price) are refreshed once a week instead of daily.
        stale = {r[0] for r in con.execute(
            """SELECT c.card_id FROM cards c LEFT JOIN price_snapshots p ON p.sku=c.sku AND p.source IN ('tcgplayer','cardmarket')
               GROUP BY c.card_id HAVING MAX(p.date) IS NULL OR MAX(p.date) <= date(?, '-7 days')""", (today,))}
        ids = [i for i in all_ids if i in keep or i in stale or i not in known]
    if limit:
        ids = ids[:limit]
    progress(f"Fetching {len(ids)} cards from TCGdex ({'full' if full or not known else 'daily'} mode)...")

    have_sets = {r[0] for r in con.execute("SELECT id FROM sets")}
    stored = failed = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_get, f"{BASE}/cards/{urllib.parse.quote(i)}"): i for i in ids}
        for k, f in enumerate(as_completed(futs), 1):
            try:
                card = f.result()
            except Exception:
                failed += 1
                continue
            if not card:
                continue
            sid = (card.get("set") or {}).get("id")
            if sid and sid not in have_sets:
                fetch_set(con, sid)
                have_sets.add(sid)
            stored += store_card(con, card, today, pop_by_dex, trainers)
            if k % 500 == 0:
                con.commit()
                progress(f"  {k}/{len(ids)} cards, {stored} printings stored")
    con.commit()
    return {"cards_requested": len(ids), "printings_stored": stored, "failed": failed, "date": today}
