"""Peer fair-value model: ridge regression of log(price) on card attributes.

log(price) ~ popularity + art type + rarity tier + log(age) + era + print-run proxy + printing
A card whose actual price sits well below the model's fair value is cheap *relative to comparable cards*.
Catalysts and momentum are deliberately excluded so they are not double-counted.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config


def _printing_class(p: str) -> str:
    p = p or ""
    if "1st" in p:
        return "first_ed"
    if "reverse" in p:
        return "reverse"
    if "holo" in p:
        return "holo"
    return "normal"


def design(df: pd.DataFrame) -> pd.DataFrame:
    rm = config.rarity_map()
    tier = df["rarity"].map(lambda r: rm["rarities"].get(r, rm["default"])["tier"]).astype(float)
    X = pd.DataFrame(index=df.index)
    X["pop"] = df["base_popularity"] / 100
    X["pop_sq"] = X["pop"] ** 2           # top-tier Pokemon carry a convex premium
    X["rarity_tier"] = tier / 100
    X["log_age"] = np.log1p(df["age_years"])
    X["print"] = df["print_score"] / 100
    X["is_trainer"] = df["dex"].isna().astype(float)
    for col, vals in (("art_type", df["art_type"].fillna("other")),
                      ("era", df["era"]),
                      ("printing", df["printing"].map(_printing_class))):
        X = X.join(pd.get_dummies(vals, prefix=col, dtype=float))
    # interactions: popular Pokemon on chase art
    X["pop_x_chase"] = X["pop"] * df["art_type"].isin(["SIR", "secret", "IR", "gold"]).astype(float)
    return X


def fit_predict(df: pd.DataFrame, lam: float = 1.0, min_price: float = 1.0) -> pd.Series:
    """Return fair value (USD) for every row in df."""
    X = design(df)
    y = np.log(df["price_ref"].astype(float))
    train = df["price_ref"] >= min_price
    Xt, yt = X[train].to_numpy(), y[train].to_numpy()
    mu, sd = Xt.mean(0), Xt.std(0)
    sd[sd == 0] = 1
    Z = (Xt - mu) / sd
    A = Z.T @ Z + lam * np.eye(Z.shape[1])
    beta = np.linalg.solve(A, Z.T @ (yt - yt.mean()))
    pred = ((X.to_numpy() - mu) / sd) @ beta + yt.mean()
    fair = pd.Series(np.exp(pred), index=df.index, name="fair_value")
    resid = y[train] - pred[train.to_numpy()]
    fair.attrs["r2"] = float(1 - resid.var() / yt.var())
    fair.attrs["coef"] = dict(zip(X.columns, beta))
    return fair
