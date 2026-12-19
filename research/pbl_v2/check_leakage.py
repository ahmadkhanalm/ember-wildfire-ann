"""Leakage tests for the v2 history features (run: python research/pbl_v2/check_leakage.py)."""
import numpy as np
import pandas as pd

import build_features as bf

rng = np.random.default_rng(0)
grid = pd.read_parquet(bf.ROOT / "data/grid.parquet")
cells = sorted(grid.cell_id)
m = bf.daily_counts(cells)

# 1. Future perturbation: change every count on/after day D; features for t <= D+LAG-1 must not move.
D = 1500
m2 = m.copy()
m2[:, D:] = rng.poisson(3, size=m2[:, D:].shape)
a, b = bf.history_features(cells, grid, m), bf.history_features(cells, grid, m2)
safe = slice(0, D + bf.LAG)
for k in a:
    assert np.allclose(a[k][:, safe], b[k][:, safe], equal_nan=True), f"LEAK in {k}"
    assert not np.allclose(a[k][:, D + 60:], b[k][:, D + 60:], equal_nan=True), f"{k} ignores data (test is vacuous)"
print(f"PASS future-perturbation test on {len(a)} history features (D={D}, lag={bf.LAG})")

# 2. Convention check: our window_sum reproduces the panel's own fires_prior7/30/90.
p = pd.read_parquet(bf.ROOT / "data/enrichment_v1/cell_days_enriched.parquet",
                    columns=["date", "cell_id", "fires_prior7", "fires_prior30", "fires_prior90"]).sample(200_000, random_state=0)
ci = pd.Index(cells).get_indexer(p.cell_id)
di = (p.date - bf.START).dt.days.to_numpy()
for w in (7, 30, 90):
    mine = np.log1p(bf.window_sum(m, w))[ci, di]
    ok = np.isclose(mine, p[f"fires_prior{w}"].to_numpy(), atol=1e-4) | np.isnan(p[f"fires_prior{w}"].to_numpy())
    print(f"fires_prior{w}: agreement {ok.mean():.5f}")
    assert ok.mean() > 0.999

# 3. Climatology source predates all panel rows.
import json
meta = json.loads((bf.ROOT / "reports/wilf_upgrade/sources/historical_prior_vintage.json").read_text())
assert meta["events_end"] < "2016-01-01", meta["events_end"]
print("PASS climatology events end", meta["events_end"], "< first panel date 2016-01-01")
