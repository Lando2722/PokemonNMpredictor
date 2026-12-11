"""Import completed-sale comps (e.g. copied from eBay 'Sold items' or TCGPlayer 'Latest Sales').

CSV columns (header required): sku,sold_at,price[,shipping,source,condition,title,url]
Quick-paste format (dashboard): one sale per line -> "YYYY-MM-DD, price[, shipping[, title]]"
Graded copies (PSA/BGS/CGC/TAG) and non-NM rows are rejected so they never pollute raw-NM valuation.
"""
from __future__ import annotations

import csv
import io
import re

GRADED = re.compile(r"\b(PSA|BGS|CGC|SGC|TAG|ACE|graded|slab)\b", re.I)


def _insert(con, sku, sold_at, price, shipping=0.0, source="ebay", condition="NM", title="", url=""):
    if title and GRADED.search(title):
        return False
    con.execute(
        """INSERT OR IGNORE INTO sales(sku,source,sold_at,price,shipping,condition,title,url,is_sold,imported_by)
           VALUES (?,?,?,?,?,?,?,?,1,'manual')""",
        (sku, source, sold_at, float(price), float(shipping or 0), condition or "NM", title, url),
    )
    return True


def import_csv(con, text: str) -> int:
    n = 0
    for row in csv.DictReader(io.StringIO(text)):
        if _insert(con, row["sku"], row["sold_at"], row["price"], row.get("shipping") or 0,
                   row.get("source") or "ebay", row.get("condition") or "NM", row.get("title", ""), row.get("url", "")):
            n += 1
    con.commit()
    return n


def import_quick(con, sku: str, text: str, source: str = "ebay") -> int:
    n = 0
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not re.match(r"\d{4}-\d{2}-\d{2}", parts[0]):
            continue
        price = float(parts[1].replace("$", ""))
        ship = float(parts[2].replace("$", "")) if len(parts) > 2 and parts[2] else 0.0
        title = ",".join(parts[3:]) if len(parts) > 3 else ""
        if _insert(con, sku, parts[0], price, ship, source, "NM", title):
            n += 1
    con.commit()
    return n
