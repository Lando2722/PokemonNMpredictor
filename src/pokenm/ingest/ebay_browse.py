"""eBay Browse API (free developer account): ACTIVE listings only -> lowest ask + listing count.

Set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET (https://developer.ebay.com). eBay *sold* data
(Marketplace Insights API) is restricted, so sold comps come in via manual import.
Only run this for your top candidates / watchlist (default limit 5000 calls/day).
"""
from __future__ import annotations

import base64
import datetime as dt
import os
import re

import requests

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
CATEGORY = "183454"  # CCG Individual Cards
GRADED = re.compile(r"\b(PSA|BGS|CGC|SGC|TAG|graded|slab|lot|proxy|custom|japanese)\b", re.I)


def _token():
    cid, sec = os.environ.get("EBAY_CLIENT_ID"), os.environ.get("EBAY_CLIENT_SECRET")
    if not cid or not sec:
        raise RuntimeError("EBAY_CLIENT_ID / EBAY_CLIENT_SECRET not set")
    auth = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    r = requests.post(TOKEN_URL, headers={"Authorization": f"Basic {auth}",
                                          "Content-Type": "application/x-www-form-urlencoded"},
                      data={"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"},
                      timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def query_for(card) -> str:
    total = card["printed_total"] or ""
    num = card["number"]
    return f"pokemon {card['name']} {num}/{total}" if total else f"pokemon {card['name']} {num}"


def refresh(con, skus: list[str]) -> int:
    tok = _token()
    today = dt.date.today().isoformat()
    n = 0
    for sku in skus:
        card = con.execute(
            "SELECT c.*, s.printed_total FROM cards c LEFT JOIN sets s ON s.id=c.set_id WHERE sku=?", (sku,)).fetchone()
        if not card:
            continue
        r = requests.get(SEARCH_URL, headers={"Authorization": f"Bearer {tok}",
                                              "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"},
                         params={"q": query_for(card), "category_ids": CATEGORY, "limit": 50,
                                 "filter": "buyingOptions:{FIXED_PRICE},itemLocationCountry:US"}, timeout=30)
        if r.status_code != 200:
            continue
        items = [i for i in r.json().get("itemSummaries", []) if not GRADED.search(i.get("title", ""))]
        prices = []
        for i in items:
            p = float(i["price"]["value"])
            ship = i.get("shippingOptions", [{}])[0].get("shippingCost", {}).get("value")
            prices.append(p + float(ship or 0))
        con.execute(
            "INSERT OR REPLACE INTO price_snapshots(sku,source,date,lowest_ask,listing_count) VALUES (?,?,?,?,?)",
            (sku, "ebay_active", today, min(prices) if prices else None, len(prices)),
        )
        n += 1
    con.commit()
    return n
