"""PBL v2 feature builder: the 135 prior predictors plus leakage-safe fire-history context.

Every new feature for target day t uses only information dated <= t-7 (the project's
7-day lead), or a climatology built from 1992-2015 records that predate all 2016-2024 rows.
"""
from pathlib import Path
import json
import os

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "data"
LAG = int(os.environ.get("PBL_LAG", 7))   # fire-history lead time in days (weather stays at its stored 7-day lag)
SUFFIX = "" if LAG == 7 else f"_lag{LAG}"
START = pd.Timestamp("2014-01-01")   # history buffer before the first 2016 row
END = pd.Timestamp("2024-12-31")


def base_features():
    groups = json.loads((ROOT / "data/enrichment_v1/default_feature_groups.json").read_text())
    return [c for cols in groups.values() for c in cols]


def daily_counts(cells):
    """Matrix [cell, day] of eligible discovery counts from START to END."""
    e = pd.read_parquet(ROOT / "data/fire_events_qa.parquet",
                        columns=["date", "cell_id", "analytical_eligible", "duplicate_excluded"])
    e = e[e.analytical_eligible & ~e.duplicate_excluded & e.cell_id.notna()]
    e = e[(e.date >= START) & (e.date <= END)]
    idx = pd.Index(cells)
    ci = idx.get_indexer(e.cell_id)
    di = (e.date - START).dt.days.to_numpy()
    keep = ci >= 0
    m = np.zeros((len(cells), (END - START).days + 1), np.float32)
    np.add.at(m, (ci[keep], di[keep]), 1)
    return m


def window_sum(m, width, lag=LAG):
    """out[:, d] = sum of m[:, d-lag-width+1 .. d-lag]  (only days <= d-lag)."""
    c = np.concatenate([np.zeros((m.shape[0], 1), np.float64), np.cumsum(m, axis=1, dtype=np.float64)], axis=1)
    d = np.arange(m.shape[1])
    hi = d - lag + 1
    lo = hi - width
    out = c[:, np.clip(hi, 0, None)] - c[:, np.clip(lo, 0, None)]
    out[:, hi - width < 0] = np.nan   # incomplete window
    return out.astype(np.float32)


def days_since_last(m, lag=LAG, cap=730):
    """Days from t back to the most recent fire on or before t-lag."""
    T = m.shape[1]
    last = np.full(m.shape, -1, np.int64)
    days = np.arange(T)
    for i in range(m.shape[0]):
        seen = np.where(m[i] > 0, days, -1)
        last[i] = np.maximum.accumulate(seen)
    shifted = np.full(m.shape, -1, np.int64)
    shifted[:, lag:] = last[:, :-lag]
    out = np.where(shifted >= 0, days[None, :] - shifted, cap).astype(np.float32)
    return np.minimum(out, cap)


def neighbour_matrix(cells, grid, m, radius):
    """Sum of counts over (2r+1)^2 grid squares around each cell, excluding the cell itself, per region."""
    g = grid.set_index("cell_id").loc[cells]
    key = list(zip(g.region, g.grid_x, g.grid_y))
    sq = pd.Index(sorted(set(key)))
    si = sq.get_indexer(key)
    sq_counts = np.zeros((len(sq), m.shape[1]), np.float32)
    np.add.at(sq_counts, si, m)
    lookup = {k: i for i, k in enumerate(sq)}
    out = np.zeros_like(m)
    for i, (r, x, y) in enumerate(key):
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                j = lookup.get((r, x + dx, y + dy))
                if j is not None:
                    out[i] += sq_counts[j]
        out[i] -= m[i]          # exclude the cell's own fires
    return out


def calendar_bin(dates):
    s = pd.Series(dates)
    return (s.dt.dayofyear - (s.dt.is_leap_year & s.dt.month.ge(3))
            - ((s.dt.month == 2) & (s.dt.day == 29))).to_numpy().astype(np.int16) - 1


def history_features(cells, grid, m):
    """Dict name -> [cell, day] array of new features."""
    f = {}
    lg = lambda a: np.log1p(a)
    f["own_prior365"] = lg(window_sum(m, 365))
    f["own_prior3"] = lg(window_sum(m, 3))
    f["own_days_since_fire"] = np.log1p(days_since_last(m))
    # same 31-day season one year earlier: days t-380 .. t-350 (all <= t-7)
    f["own_lastyear_season"] = lg(window_sum(m, 31, lag=350))
    for r in (1, 2):
        nb = neighbour_matrix(cells, grid, m, r)
        for w in (7, 30, 365):
            f[f"nb{r}_prior{w}"] = lg(window_sum(nb, w))
        f[f"nb{r}_lastyear_season"] = lg(window_sum(nb, 31, lag=350))
    return f


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    base = base_features()
    cols = ["date", "cell_id", "state", "split", "target"] + base
    panel = pd.read_parquet(ROOT / "data/enrichment_v1/cell_days_enriched.parquet", columns=cols)
    for c in base:
        panel[c] = panel[c].astype(np.float32)
    grid = pd.read_parquet(ROOT / "data/grid.parquet")
    cells = sorted(grid.cell_id)

    m = daily_counts(cells)
    # sanity: recomputed counts reproduce the panel target
    ci = pd.Index(cells).get_indexer(panel.cell_id)
    di = (panel.date - START).dt.days.to_numpy()
    recount = (m[ci, di] > 0).astype(int)
    agree = (recount == panel.target.to_numpy()).mean()
    print(f"target reproduced from events: {agree:.5f}")
    assert agree > 0.999, "event counts do not match panel target"

    feats = history_features(cells, grid, m)
    for name, arr in feats.items():
        panel[name] = arr[ci, di]
    if LAG != 7:   # lead-time sensitivity: recompute the original history columns at the new lag
        for w in (7, 30, 90):
            panel[f"fires_prior{w}"] = np.log1p(window_sum(m, w))[ci, di]

    # 1992-2015 seasonal climatology (predates every panel row)
    clim = pd.read_parquet(ROOT / "reports/wilf_upgrade/sources/historical_prior_vintage.parquet")
    panel["day_bin"] = calendar_bin(panel.date)
    panel = panel.merge(clim, on=["cell_id", "day_bin"], how="left").rename(columns={"frequency": "clim_freq"})
    p = panel.clim_freq.clip(1e-4, 1 - 1e-4)
    panel["clim_logit"] = np.log(p / (1 - p)).astype(np.float32)
    panel["clim_freq"] = panel.clim_freq.astype(np.float32)
    # recent activity relative to the cell's normal level for this season
    panel["own30_anomaly"] = (np.expm1(panel.fires_prior30) - 30 * panel.clim_freq).astype(np.float32)

    # calendar (fully known in advance): weekday and major holidays -> human ignitions
    wd = panel.date.dt.weekday
    for k in range(7):
        panel[f"weekday{k}"] = (wd == k).astype(np.float32)
    md = panel.date.dt.month * 100 + panel.date.dt.day
    panel["near_july4"] = md.between(701, 708).astype(np.float32)
    panel["near_newyear"] = ((md >= 1229) | (md <= 102)).astype(np.float32)
    panel = panel.drop(columns="day_bin")

    new = list(feats) + ["clim_freq", "clim_logit", "own30_anomaly"] + [f"weekday{k}" for k in range(7)] + ["near_july4", "near_newyear"]
    panel = panel.sort_values(["date", "cell_id"]).reset_index(drop=True)
    panel.to_parquet(OUT / f"features_v2{SUFFIX}.parquet", index=False)
    (OUT / f"feature_list{SUFFIX}.json").write_text(json.dumps({"base": base, "new": new}, indent=1))
    print(panel.shape, "new features:", len(new))
    print(panel[new].describe().T[["mean", "min", "max"]])
    print("missing share by new feature:\n", panel[new].isna().mean()[lambda s: s > 0])


if __name__ == "__main__":
    build()
