import json
import sqlite3
from importlib import resources

from . import config
from .paths import DB_PATH


def connect(path=None):
    p = path or DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True) if hasattr(p, "parent") else None
    con = sqlite3.connect(str(p))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = OFF")
    return con


def init(con):
    sql = resources.files("pokenm").joinpath("schema.sql").read_text()
    con.executescript(sql)
    con.commit()


def seed_pokemon(con):
    con.execute("DELETE FROM pokemon")
    for r in config.popularity_rows():
        con.execute(
            "INSERT OR REPLACE INTO pokemon(dex,name,base_popularity,tier,family) VALUES (?,?,?,?,?)",
            (int(r["dex"]), r["name"], float(r["base_popularity"]), r["tier"], r["family"] or None),
        )
    for r in config.trainer_rows():
        con.execute(
            "INSERT OR REPLACE INTO pokemon(dex,name,base_popularity,tier,family) VALUES (0,?,?,?,?)",
            (r["name"], float(r["base_popularity"]), r["tier"], "trainer"),
        )
    con.commit()


def sync_catalysts(con):
    """Load config/catalysts.yaml into the DB (YAML is the source of truth; dashboard edits write back to YAML)."""
    con.execute("DELETE FROM catalysts")
    for c in config.catalysts():
        con.execute(
            "INSERT INTO catalysts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                c["id"], c["title"], c.get("kind", "event"), json.dumps(c.get("target", [])),
                float(c.get("impact", 0)), str(c.get("announced")), str(c.get("event_date") or ""),
                float(c.get("half_life_days", 90)), int(bool(c.get("reprint_risk"))),
                int(bool(c.get("confirmed", True))), c.get("source_url", ""),
            ),
        )
    con.commit()
