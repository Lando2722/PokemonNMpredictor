"""pokenm command line: init, seed, ingest, score, screen, card, news, backtest, daily."""
from __future__ import annotations

import json

import pandas as pd
import typer

from . import config, db
from .ingest import tcgdex
from .scoring import backtest as bt
from .scoring import score as sc

app = typer.Typer(add_completion=False, help="Raw-NM Pokemon card undervaluation screener")
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_colwidth", 40)


def _con():
    con = db.connect()
    db.init(con)
    return con


@app.command()
def init():
    """Create the database and load popularity + catalysts from config/."""
    con = _con()
    db.seed_pokemon(con)
    db.sync_catalysts(con)
    typer.echo("Database ready; popularity and catalysts loaded.")


@app.command()
def ingest(full: bool = typer.Option(False, help="Refetch every card (weekly)"),
           limit: int = typer.Option(None, help="Only fetch N cards (testing)"),
           workers: int = 6):
    """Snapshot today's TCGPlayer + Cardmarket prices from TCGdex."""
    con = _con()
    db.seed_pokemon(con)
    db.sync_catalysts(con)
    typer.echo(json.dumps(tcgdex.ingest(con, full=full, limit=limit, workers=workers)))


@app.command("ingest-ja")
def ingest_ja(limit: int = typer.Option(None, help="Only fetch N cards (testing)"), workers: int = 8):
    """Snapshot Japanese cards + Cardmarket (EUR) prices from TCGdex. The daily job runs this weekly."""
    from .ingest import tcgdex_ja
    con = _con()
    typer.echo(json.dumps(tcgdex_ja.ingest(con, workers=workers, limit=limit)))


@app.command()
def score(asof: str = typer.Option(None, help="Snapshot date YYYY-MM-DD (default latest)")):
    """Compute Boom scores for all cards in the $5-100 buckets and store them."""
    con = _con()
    db.sync_catalysts(con)
    df = sc.compute(con, asof)
    sc.save(con, df)
    typer.echo(f"Scored {len(df)} printings as of {df.attrs['asof']} (fair-value model R^2={df.attrs['r2']:.2f})")


@app.command()
def screen(bucket: str = typer.Option("20-50", help="5-20 | 20-50 | 50-100"),
           profile: str = typer.Option("hold", help="flip | hold"),
           top: int = 20, popular: bool = typer.Option(False, help="Only S/A-tier Pokemon"),
           family: str = typer.Option(None, help="e.g. eeveelution, pikachu, legendary_beasts"),
           csv: str = typer.Option(None, help="Write results to this CSV path")):
    """Ranked list of undervalued cards for one price bucket."""
    con = _con()
    db.sync_catalysts(con)
    df = sc.compute(con)
    out = sc.screen(df, bucket, profile, top, popular, family)
    show = out[["boom", "name", "number", "set_name", "printing", "tier", "price_ref", "lowest_ask",
                "fair_value", "V", "P", "S", "M", "C", "L", "net_margin"]].round(1)
    typer.echo(show.to_string(index=False))
    for r in out.itertuples():
        fl = json.loads(r.flags)
        if fl:
            typer.echo(f"  ! {r.name} {r.number} ({r.set_name}): " + " | ".join(fl))
    if csv:
        out.to_csv(csv, index=False)
        typer.echo(f"wrote {csv}")


@app.command()
def card(query: str, profile: str = "hold"):
    """Explain the score of every printing whose name matches QUERY (e.g. 'Mimikyu')."""
    con = _con()
    db.sync_catalysts(con)
    df = sc.compute(con)
    d = df[df["name"].str.contains(query, case=False)].sort_values(f"boom_{profile}", ascending=False)
    for r in d.itertuples():
        typer.echo(f"\n{r.name} #{r.number} - {r.set_name} [{r.printing}] {r.rarity}  bucket ${r.bucket}")
        typer.echo(f"  price ${r.price_ref:.2f} ({r.price_source})  lowest ask ${r.lowest_ask or 0:.2f}  "
                   f"fair ${r.fair_value:.2f}  CM 7d/30d EUR {r.cm_avg7}/{r.cm_avg30}")
        typer.echo(f"  V {r.V:.0f}  P {r.P:.0f}  S {r.S:.0f}  M {r.M:.0f} ({r.momentum_basis})  C {r.C:.0f}  "
                   f"L {r.L:.0f}  -> flip {getattr(r, 'boom_flip')}  hold {getattr(r, 'boom_hold')}  "
                   f"net@market ${r.net_margin:.2f}")
        for c in r.catalysts:
            typer.echo(f"  + catalyst: {c}")
        for f in json.loads(r.flags):
            typer.echo(f"  ! {f}")


@app.command()
def news():
    """Pull RSS headlines and list ones mentioning tracked Pokemon (suggested catalysts)."""
    from .ingest import news_rss
    con = _con()
    typer.echo(json.dumps(news_rss.fetch(con)))
    for r in con.execute("SELECT feed,title,matched_pokemon FROM news_items WHERE status='new' AND matched_pokemon!='[]' "
                         "ORDER BY published DESC LIMIT 30"):
        typer.echo(f"[{r['feed']}] {r['title']}  -> {r['matched_pokemon']}")


@app.command()
def ebay(top: int = 50, profile: str = "hold"):
    """Refresh eBay active-listing lowest asks for the top N scored cards (needs EBAY_CLIENT_ID/SECRET)."""
    from .ingest import ebay_browse
    con = _con()
    skus = [r[0] for r in con.execute(
        "SELECT sku FROM scores WHERE profile=? AND date=(SELECT MAX(date) FROM scores) ORDER BY boom DESC LIMIT ?",
        (profile, top))]
    typer.echo(f"updated {ebay_browse.refresh(con, skus)} cards")


@app.command()
def trends():
    """(Optional, weekly) Google Trends z-scores for S/A-tier Pokemon. Unofficial API; may rate-limit."""
    from .ingest import trends as tr
    typer.echo(json.dumps(tr.refresh(_con())))


@app.command("import-comps")
def import_comps(path: str):
    """Import sold comps from CSV: sku,sold_at,price[,shipping,source,condition,title,url]."""
    from .ingest import manual_import
    with open(path) as f:
        typer.echo(f"imported {manual_import.import_csv(_con(), f.read())} sales")


@app.command()
def backtest(horizon: int = 28, profile: str = "hold"):
    """Spearman IC of each component vs forward price change (needs >= horizon days of history)."""
    res = bt.run(_con(), horizon, profile)
    typer.echo("Not enough history yet." if res.empty else res.to_string())


@app.command()
def site():
    """Export data for the website (site/data/*.json)."""
    from . import site as st
    con = _con()
    db.sync_catalysts(con)
    typer.echo(json.dumps(st.export(con)))


@app.command()
def serve(port: int = 8000):
    """Serve the website locally at http://localhost:PORT."""
    from . import site as st
    st.serve(port)


@app.command()
def publish():
    """Export the site and push it to GitHub Pages (gh-pages branch). The site is PUBLIC."""
    from . import publish as pub
    site()
    typer.echo(pub.publish())


@app.command()
def daily(publish_site: bool = typer.Option(True, "--publish/--no-publish", help="Push to GitHub Pages afterwards")):
    """What the scheduled job runs: ingest (daily mode) -> news -> score."""
    ingest(full=False, limit=None, workers=6)
    from .ingest import tcgdex_ja
    if tcgdex_ja.due(_con()):
        try:
            ingest_ja(limit=None, workers=8)
        except Exception as e:  # Japanese prices are best-effort
            typer.echo(f"japanese ingest skipped: {e}")
    try:
        news()
    except Exception as e:  # news is best-effort
        typer.echo(f"news skipped: {e}")
    score(asof=None)
    site()
    if publish_site:
        from . import publish as pub
        try:
            typer.echo(pub.publish())
        except Exception as e:  # publishing is best-effort; don't fail the daily job
            typer.echo(f"publish skipped: {e}")


if __name__ == "__main__":
    app()
