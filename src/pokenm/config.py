import csv
from functools import lru_cache

import yaml

from .paths import CONFIG


def _yaml(name):
    with open(CONFIG / name) as f:
        return yaml.safe_load(f)


@lru_cache
def weights():
    return _yaml("weights.yaml")


@lru_cache
def rarity_map():
    return _yaml("rarity_map.yaml")


@lru_cache
def fees():
    return _yaml("fees.yaml")


def catalysts():
    return _yaml("catalysts.yaml") or []


def popularity_rows():
    with open(CONFIG / "popularity.csv") as f:
        return list(csv.DictReader(f))


def trainer_rows():
    with open(CONFIG / "trainers.csv") as f:
        return list(csv.DictReader(f))


def ja_sets() -> dict:
    """Japanese set id -> English name (case-insensitive lookup by callers)."""
    return {str(k).lower(): v for k, v in (_yaml("ja_sets.yaml") or {}).items()}
