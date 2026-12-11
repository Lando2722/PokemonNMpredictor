"""Pull Pokemon TCG news headlines from public RSS feeds and match them to Pokemon names.

Matches become *suggested* catalysts (news_items.status='new'); you confirm them in the dashboard,
which appends a catalyst to config/catalysts.yaml. Nothing changes scores until you confirm.
"""
from __future__ import annotations

import json
import re

import feedparser

FEEDS = {
    "pokebeach": "https://www.pokebeach.com/feed",
    "pokemon.com": "https://www.pokemon.com/us/pokemon-news/rss",
    "icv2-games": "https://icv2.com/rss/news/games",
}


def fetch(con, feeds: dict | None = None) -> dict:
    names = [r[0] for r in con.execute("SELECT name FROM pokemon")]
    names += [r[0] for r in con.execute(
        "SELECT DISTINCT pokemon FROM cards WHERE pokemon IS NOT NULL AND length(pokemon) > 3")]
    names = sorted(set(names), key=len, reverse=True)
    pat = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b") if names else None
    out = {}
    for feed, url in (feeds or FEEDS).items():
        try:
            parsed = feedparser.parse(url)
        except Exception as e:  # network or parse error
            out[feed] = f"error: {e}"
            continue
        n = 0
        for e in parsed.entries[:50]:
            title = e.get("title", "")
            matched = sorted(set(pat.findall(title))) if pat else []
            con.execute(
                "INSERT OR IGNORE INTO news_items(url,feed,title,published,matched_pokemon) VALUES (?,?,?,?,?)",
                (e.get("link", title), feed, title, e.get("published", ""), json.dumps(matched)),
            )
            n += 1
        out[feed] = n
    con.commit()
    return out
