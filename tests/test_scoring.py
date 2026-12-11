import datetime as dt
import math
import sqlite3

import numpy as np
import pandas as pd
import pytest

from pokenm import db
from pokenm.ingest import manual_import
from pokenm.ingest.tcgdex import species_from_name
from pokenm.scoring import features as F
from pokenm.scoring import score as S


@pytest.fixture
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init(c)
    db.seed_pokemon(c)
    return c


def test_catalyst_decay_and_ramp():
    today = dt.date(2026, 12, 11)
    c = {"announced": "2026-12-11", "impact": 60, "half_life_days": 90, "event_date": ""}
    assert F.catalyst_value(c, today) == pytest.approx(60)
    c["announced"] = "2026-09-12"  # 90 days ago -> e^-1
    assert F.catalyst_value(c, today) == pytest.approx(60 * math.exp(-1))
    c["event_date"] = "2027-06-14"  # 185 days out -> ramp 60*0.5*(1-185/365)
    assert F.catalyst_value(c, today) == pytest.approx(60 * math.exp(-1) + 30 * (1 - 185 / 365))
    assert F.catalyst_value({**c, "announced": "2027-01-01"}, today) == 0


def test_catalyst_targets():
    assert F.catalyst_matches([778], "Mimikyu", 778, None)
    assert F.catalyst_matches(["family:eeveelution"], "Umbreon", 197, "eeveelution")
    assert not F.catalyst_matches(["family:eeveelution"], "Pikachu", 25, "pikachu")
    assert F.catalyst_matches(["Lillie"], "Lillie", None, "trainer")
    assert F.catalyst_matches(["all"], None, None, None)


def test_species_from_name():
    assert species_from_name("Team Rocket's Mimikyu") == "Mimikyu"
    assert species_from_name("Umbreon VMAX") == "Umbreon"
    assert species_from_name("Mega Gengar ex") == "Gengar"
    assert species_from_name("Pikachu & Zekrom-GX") == "Pikachu"
    assert species_from_name("Radiant Charizard") == "Charizard"


def test_two_week_buckets(con):
    for d, p in [("2026-11-30", 10), ("2026-12-01", 12), ("2026-12-14", 20)]:
        con.execute("INSERT INTO price_snapshots(sku,source,date,market) VALUES ('x','tcgplayer',?,?)", (d, p))
    rows = con.execute("SELECT bucket_start, avg_market, n_days FROM buckets_2wk_snapshots ORDER BY bucket").fetchall()
    # anchor 2024-01-01; 2026-11-30 starts a 14-day bucket (both Nov 30 + Dec 1 in it), Dec 14 starts the next
    assert [tuple(r) for r in rows] == [("2026-11-30", 11.0, 2), ("2026-12-14", 20.0, 1)]


def test_manual_import_rejects_graded(con):
    n = manual_import.import_quick(con, "x|holofoil", "2026-12-01, 25.00, 1.00, Umbreon raw NM\n"
                                                      "2026-12-02, 90, 0, PSA 10 Umbreon\nbad line")
    assert n == 1
    assert con.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 1


def test_early_move_shape():
    x = pd.Series([-0.2, 0.0, 0.1, 0.15, 0.4])
    y = S.early_move(x)
    assert y[3] == pytest.approx(0.15) and y[4] < y[2] and y[0] < y[1]


def test_net_margin_positive_when_cheap():
    m = S.net_margin(pd.Series([30.0]), pd.Series([50.0]))
    # 50*(1-.1325) - .40 - 5.00 - (30+1.31)
    assert m.iloc[0] == pytest.approx(50 * 0.8675 - 0.40 - 5.00 - 31.31)


def test_bucket_of():
    b = {"5-20": [5, 20], "20-50": [20, 50], "50-100": [50, 100]}
    assert S.bucket_of(4.99, b) is None and S.bucket_of(5, b) == "5-20" and S.bucket_of(99.99, b) == "50-100"


def test_cm_activity_counts_sale_days(con):
    # avg1 is carried forward when nothing sells: changes on 2 of 3 transitions -> 2 sale-days
    for d, a1 in [("2026-12-01", 10.0), ("2026-12-02", 10.0), ("2026-12-03", 11.0), ("2026-12-04", 12.5)]:
        con.execute("INSERT INTO price_snapshots(sku,source,date,avg1) VALUES ('x','cardmarket',?,?)", (d, a1))
    out = F.cm_activity(con, "2026-12-04").set_index("sku")
    assert out.loc["x", "cm_sale_days_14"] == 2 and out.loc["x", "cm_days_obs"] == 3


def test_weekly_change_fallback_guards(con):
    from pokenm import site
    df = pd.DataFrame({"sku": ["a", "b", "c"], "market": [10.0, 10.0, 10.0],
                       "cm_avg7": [11.0, 30.0, 14.9], "cm_avg30": [10.0, 10.0, 10.0]})
    w = site.weekly_change(con, "2026-12-11", df)
    assert w.loc[0, "w"] == pytest.approx(0.10) and w.loc[0, "wb"] == "cm7v30"
    assert pd.isna(w.loc[1, "w"])          # Cardmarket 7d avg doesn't match TCGPlayer -> ignored
    assert pd.isna(w.loc[2, "w"])          # +49% in a week -> implausible, dropped
    con.execute("INSERT INTO price_snapshots(sku,source,date,market) VALUES ('a','tcgplayer','2026-12-04',8.0)")
    w = site.weekly_change(con, "2026-12-11", df)
    assert w.loc[0, "w"] == pytest.approx(0.25) and w.loc[0, "wb"] == "tcg7d"


def test_clean_nan():
    from pokenm.site import _clean
    assert _clean({"a": float("nan"), "b": [1.0, float("inf")], "c": "x"}) == {"a": None, "b": [1.0, None], "c": "x"}


def test_ja_variants_and_reverse_prices():
    import sqlite3
    from pokenm import db
    from pokenm.ingest import tcgdex_ja
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    db.init(con)
    cm = lambda pid, t, th: {"cardmarket": {"idProduct": pid, "trend": t, "avg30": t, "low": t, "trend-holo": th, "avg30-holo": th}}
    card = {"id": "SV2a-025", "localId": "025", "name": "ピカチュウ", "rarity": "Common", "dexId": [25],
            "set": {"id": "SV2a"}, "image": "https://x/ja/SV/SV2a/025",
            "variants_detailed": [
                {"type": "normal", "pricing": cm(1, 0.2, 3.0)},
                {"type": "reverse", "pricing": cm(2, 0.3, 1.6)},
                {"type": "reverse", "pricing": cm(3, 0, 338.0)},
                {"type": "normal", "stamp": ["1st-edition"], "pricing": {}},
            ]}
    n = tcgdex_ja.store_card(con, card, "2026-12-11", {25: "Pikachu"}, {"SV2a": {"name": "151", "releaseDate": "2023-06-16"}})
    assert n == 3  # the unpriced 1st-edition variant is dropped because priced variants exist
    px = {r["sku"]: r["market"] for r in con.execute("SELECT sku, market FROM price_snapshots WHERE source='cardmarket_ja'")}
    assert px["ja:SV2a-025|normal"] == 0.2          # normal uses plain fields
    assert px["ja:SV2a-025|reverse"] == 1.6         # reverse uses the -holo fields
    assert px["ja:SV2a-025|reverse-2"] == 338.0     # second reverse = special pattern
    assert con.execute("SELECT pokemon FROM jp_cards LIMIT 1").fetchone()[0] == "Pikachu"
