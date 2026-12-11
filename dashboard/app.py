"""PokeNM dashboard: streamlit run dashboard/app.py"""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse

import altair as alt
import pandas as pd
import streamlit as st
import yaml

from pokenm import config, db
from pokenm.ingest import manual_import
from pokenm.paths import CONFIG, DB_PATH
from pokenm.scoring import score as sc

st.set_page_config(page_title="PokeNM Screener", layout="wide")


def con():
    c = db.connect()
    db.init(c)
    return c


def config_stamp() -> float:
    return max(p.stat().st_mtime for p in CONFIG.glob("*")) + (DB_PATH.stat().st_mtime if DB_PATH.exists() else 0)


@st.cache_data(show_spinner="Scoring cards...")
def scored(stamp: float) -> pd.DataFrame:
    config.weights.cache_clear()
    config.rarity_map.cache_clear()
    config.fees.cache_clear()
    c = con()
    db.sync_catalysts(c)
    df = sc.compute(c)
    df["catalysts"] = df["catalysts"].map(lambda x: " | ".join(x))
    df["reprint_risk"] = df["reprint_risk"].map(lambda x: " | ".join(x))
    return df


def tcgplayer_url(pid) -> str:
    return f"https://www.tcgplayer.com/product/{int(pid)}?Condition=Near+Mint" if pd.notna(pid) else ""


def ebay_sold_url(name, number, total) -> str:
    q = f"{name} {number}/{int(total)}" if pd.notna(total) else f"{name} {number}"
    q += " -psa -bgs -cgc -sgc -graded -lot -japanese"
    return ("https://www.ebay.com/sch/i.html?_sacat=183454&LH_Sold=1&LH_Complete=1&_nkw="
            + urllib.parse.quote_plus(q))


if not DB_PATH.exists():
    st.error("No database yet. Run `pokenm init && pokenm ingest --full && pokenm score` first.")
    st.stop()

df = scored(config_stamp())
W = config.weights()
st.title("PokeNM: undervalued raw Near Mint screener")
st.caption(f"Prices as of {df.attrs.get('asof')}; fair-value model R² = {df.attrs.get('r2', 0):.2f}. "
           "Market = TCGPlayer market (recent-sales based); Ask = lowest TCGPlayer listing. "
           "Scores show where to look, not what to buy.")

tab_screen, tab_card, tab_cat, tab_weights, tab_watch = st.tabs(
    ["Screener", "Card detail", "Catalysts & news", "Weights", "Watchlist & purchases"])

# ------------------------------------------------------------------ Screener
with tab_screen:
    c1, c2, c3, c4 = st.columns([1, 1, 1.5, 2])
    profile = c1.radio("Profile", ["hold", "flip"], horizontal=True)
    popular = c2.checkbox("Popular only (S/A tier)", value=False)
    fams = sorted(f for f in df["family"].dropna().unique())
    family = c3.selectbox("Family", ["(any)"] + fams)
    hide = c4.multiselect("Hide flagged", ["FALLING KNIFE", "ILLIQUID", "RECENT SET", "REPRINT RISK",
                                           "CONDITION RISK", "LOW CONFIDENCE"], default=["FALLING KNIFE"])
    top = st.slider("Rows", 10, 100, 25)
    btabs = st.tabs([f"${b}" for b in W["buckets"]])
    for bt, bucket in zip(btabs, W["buckets"]):
        with bt:
            out = sc.screen(df, bucket, profile, top, popular, None if family == "(any)" else family, tuple(hide))
            out = out.assign(
                flags=out["flags"].map(lambda f: " | ".join(json.loads(f))),
                tcgplayer=out["tcgplayer_id"].map(tcgplayer_url),
                ebay_sold=[ebay_sold_url(n, num, t) for n, num, t in
                           zip(out["name"], out["number"], out["printed_total"])],
            )
            cols = ["boom", "name", "number", "set_name", "printing", "rarity", "tier", "price_ref", "lowest_ask",
                    "fair_value", "V", "P", "S", "M", "C", "L", "net_margin", "catalysts", "flags",
                    "tcgplayer", "ebay_sold"]
            st.dataframe(
                out[cols], hide_index=True, width="stretch",
                column_config={
                    "boom": st.column_config.ProgressColumn("Boom", min_value=0, max_value=110, format="%.1f"),
                    "price_ref": st.column_config.NumberColumn("Market $", format="$%.2f"),
                    "lowest_ask": st.column_config.NumberColumn("Low ask $", format="$%.2f"),
                    "fair_value": st.column_config.NumberColumn("Fair $", format="$%.2f"),
                    "net_margin": st.column_config.NumberColumn("Net @mkt", format="$%.2f",
                                                                help="Resell at market on eBay after fees & shipping, "
                                                                     "having bought at the lowest TCGPlayer ask"),
                    **{k: st.column_config.NumberColumn(k, format="%.0f") for k in "VPSMCL"},
                    "tcgplayer": st.column_config.LinkColumn("TCGPlayer", display_text="NM listings"),
                    "ebay_sold": st.column_config.LinkColumn("eBay", display_text="sold comps"),
                })

# ------------------------------------------------------------------ Card detail
with tab_card:
    q = st.text_input("Search card name", "Mimikyu")
    cand = df[df["name"].str.contains(q, case=False, na=False)].sort_values(f"boom_{profile}", ascending=False)
    if cand.empty:
        st.info("No scored cards ($5–100) match.")
    else:
        label = cand.apply(lambda r: f"{r['name']} #{r['number']} · {r['set_name']} · {r['printing']} · "
                                     f"${r['price_ref']:.2f}", axis=1)
        pick = st.selectbox("Printing", cand.index, format_func=lambda i: label[i])
        r = cand.loc[pick]
        a, b = st.columns([1, 2])
        if r["image_url"]:
            a.image(r["image_url"], width=260)
        with b:
            st.subheader(f"{r['name']} #{r['number']} ({r['set_name']})")
            st.write(f"**{r['rarity']}** · {r['printing']} · {r['pokemon']} (tier {r['tier']}, family {r['family']}) "
                     f"· released {r['release_date']} · era {r['era']}")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Market (sold-based)", f"${r['price_ref']:.2f}", help=r["price_source"])
            m2.metric("Lowest ask", f"${r['lowest_ask']:.2f}" if pd.notna(r["lowest_ask"]) else "-")
            m3.metric("Peer fair value", f"${r['fair_value']:.2f}")
            m4.metric(f"Boom ({profile})", f"{r[f'boom_{profile}']:.1f}")
            comp = pd.DataFrame({"component": list("VPSMCL"), "score": [r[k] for k in "VPSMCL"]})
            st.altair_chart(alt.Chart(comp).mark_bar().encode(x=alt.X("score", scale=alt.Scale(domain=[0, 100])),
                                                               y=alt.Y("component", sort=None)), width="stretch")
            st.write(f"Momentum basis: *{r['momentum_basis']}*. Cardmarket sold avg EUR: 1d {r['cm_avg1']}, "
                     f"7d {r['cm_avg7']}, 30d {r['cm_avg30']}")
            if r["catalysts"]:
                st.success("Catalysts: " + r["catalysts"])
            for f in json.loads(r["flags"]):
                st.warning(f)
            st.markdown(f"[TCGPlayer NM listings]({tcgplayer_url(r['tcgplayer_id'])}) · "
                        f"[eBay sold comps (raw)]({ebay_sold_url(r['name'], r['number'], r['printed_total'])})")
        c = con()
        hist = pd.read_sql_query(
            "SELECT date, source, market, lowest_ask, avg7 FROM price_snapshots WHERE sku=? ORDER BY date", c,
            params=(r["sku"],))
        st.markdown("#### Price history (daily snapshots; 2-week buckets below)")
        tp = hist[hist.source == "tcgplayer"].melt("date", ["market", "lowest_ask"], var_name="series")
        if len(tp):
            st.altair_chart(alt.Chart(tp).mark_line(point=True).encode(x="date:T", y="value:Q", color="series"),
                            width="stretch")
        st.dataframe(pd.read_sql_query("SELECT * FROM buckets_2wk_snapshots WHERE sku=? ORDER BY bucket", c,
                                       params=(r["sku"],)), hide_index=True)
        st.markdown("#### Sold comps (NM, raw)")
        st.dataframe(pd.read_sql_query("SELECT sold_at, source, price, shipping, title FROM sales WHERE sku=? "
                                       "ORDER BY sold_at DESC", c, params=(r["sku"],)), hide_index=True)
        with st.form("comps"):
            st.write("Paste sold comps, one per line: `YYYY-MM-DD, price, shipping, title`. "
                     "Graded/PSA titles are rejected automatically.")
            txt = st.text_area("Comps", height=120)
            src = st.selectbox("Source", ["ebay", "tcgplayer", "other"])
            if st.form_submit_button("Import comps"):
                n = manual_import.import_quick(c, r["sku"], txt, src)
                st.success(f"Imported {n} comps.")
                st.cache_data.clear()
        with st.form("watch"):
            tgt = st.number_input("Target buy price", value=float(round(r["price_ref"] * 0.9, 2)))
            note = st.text_input("Note")
            if st.form_submit_button("Add to watchlist"):
                c.execute("INSERT OR REPLACE INTO watchlist VALUES (?,?,?,?)",
                          (r["sku"], dt.date.today().isoformat(), note, tgt))
                c.commit()
                st.success("Added.")

# ------------------------------------------------------------------ Catalysts
with tab_cat:
    st.markdown("Catalysts move the **C** score for matching Pokémon. They're stored in `config/catalysts.yaml`. "
                "`target` takes dex numbers, `family:<name>`, trainer names, or `all`.")
    cats = config.catalysts()
    st.dataframe(pd.DataFrame(cats).assign(target=lambda d: d["target"].astype(str)), hide_index=True, width="stretch")
    with st.form("newcat"):
        st.write("Add a catalyst")
        cc = st.columns(3)
        title = cc[0].text_input("Title")
        target = cc[1].text_input("Target (comma separated: 778, family:eeveelution, Lillie)")
        kind = cc[2].selectbox("Kind", ["movie", "anime", "game", "set", "anniversary", "rotation", "event"])
        cc2 = st.columns(5)
        impact = cc2[0].slider("Impact", -100, 100, 40)
        announced = cc2[1].date_input("Announced", dt.date.today())
        event = cc2[2].date_input("Event date", dt.date.today() + dt.timedelta(days=90))
        hl = cc2[3].number_input("Half-life days", 7, 720, 90)
        rr = cc2[4].checkbox("Reprint risk")
        url = st.text_input("Source URL")
        if st.form_submit_button("Save catalyst") and title:
            tgt = [int(t) if t.strip().isdigit() else t.strip() for t in target.split(",") if t.strip()]
            cats.append({"id": f"user-{dt.datetime.now():%Y%m%d%H%M%S}", "title": title, "kind": kind,
                         "target": tgt, "impact": impact, "announced": announced.isoformat(),
                         "event_date": event.isoformat(), "half_life_days": int(hl), "reprint_risk": rr,
                         "confirmed": True, "source_url": url})
            with open(CONFIG / "catalysts.yaml", "w") as f:
                yaml.safe_dump(cats, f, sort_keys=False, allow_unicode=True)
            st.cache_data.clear()
            st.success("Saved. Scores will update.")
    st.markdown("#### News headlines mentioning tracked Pokémon (`pokenm news`)")
    news = pd.read_sql_query("SELECT published, feed, title, matched_pokemon, url FROM news_items "
                             "WHERE matched_pokemon != '[]' ORDER BY rowid DESC LIMIT 50", con())
    st.dataframe(news, hide_index=True, width="stretch",
                 column_config={"url": st.column_config.LinkColumn("link")})

# ------------------------------------------------------------------ Weights
with tab_weights:
    st.markdown("Profile weights should each sum to 1. Saving writes them to `config/weights.yaml`.")
    newW = json.loads(json.dumps(W))
    for prof in W["profiles"]:
        st.markdown(f"**{prof}**")
        cols = st.columns(5)
        for i, k in enumerate("VPSMC"):
            newW["profiles"][prof][k] = cols[i].number_input(f"{prof} {k}", 0.0, 1.0,
                                                             float(W["profiles"][prof][k]), 0.05)
        st.caption(f"sum = {sum(newW['profiles'][prof].values()):.2f}")
    cols = st.columns(2)
    newW["popularity_premium"]["S"] = cols[0].number_input("S-tier premium", 0, 30, int(W["popularity_premium"]["S"]))
    newW["popularity_premium"]["A"] = cols[1].number_input("A-tier premium", 0, 30, int(W["popularity_premium"]["A"]))
    if st.button("Save weights"):
        with open(CONFIG / "weights.yaml", "w") as f:
            yaml.safe_dump(newW, f, sort_keys=False)
        config.weights.cache_clear()
        st.cache_data.clear()
        st.success("Saved.")

# ------------------------------------------------------------------ Watchlist
with tab_watch:
    c = con()
    wl = pd.read_sql_query("SELECT * FROM watchlist", c)
    if len(wl):
        wl = wl.merge(df[["sku", "name", "number", "set_name", "price_ref", "lowest_ask", "boom_hold", "boom_flip"]],
                      on="sku", how="left")
        wl["at_target"] = wl["lowest_ask"] <= wl["target_buy"]
    st.dataframe(wl, hide_index=True, width="stretch")
    with st.form("buy"):
        st.write("Log a purchase (feeds future backtests)")
        cc = st.columns(5)
        sku = cc[0].text_input("SKU (card_id|printing)")
        price = cc[1].number_input("Price", 0.0)
        ship = cc[2].number_input("Shipping", 0.0)
        venue = cc[3].selectbox("Venue", ["tcgplayer", "ebay", "other"])
        note = cc[4].text_input("Note")
        if st.form_submit_button("Log") and sku:
            c.execute("INSERT INTO purchases(sku,date,price,shipping,venue,note) VALUES (?,?,?,?,?,?)",
                      (sku, dt.date.today().isoformat(), price, ship, venue, note))
            c.commit()
            st.success("Logged.")
    st.dataframe(pd.read_sql_query("SELECT * FROM purchases", c), hide_index=True, width="stretch")
