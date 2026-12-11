from pathlib import Path
import os

ROOT = Path(os.environ.get("POKENM_ROOT", Path(__file__).resolve().parents[2]))
CONFIG = ROOT / "config"
DATA = ROOT / "data"
CACHE = DATA / "cache"
DB_PATH = Path(os.environ.get("POKENM_DB", DATA / "pokenm.db"))
