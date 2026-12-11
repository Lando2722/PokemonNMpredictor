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
