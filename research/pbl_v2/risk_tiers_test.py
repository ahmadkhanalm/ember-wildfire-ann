"""Three-tier output (HIGH / WATCH / LOW) for the frozen weekly ANN. Model unchanged.
Tier rule chosen on 2021 only: accuracy threshold t from results_weekly/lock.json, and a confidence band around t
sized so 80% of 2021 cell-weeks get a firm HIGH/LOW decision. Then applied once to 2022-2024."""
import json
import numpy as np
import pandas as pd
from pathlib import Path


def scores(y, yhat):
    tp = int(((yhat == 1) & (y == 1)).sum()); fp = int(((yhat == 1) & (y == 0)).sum())
    fn = int(((yhat == 0) & (y == 1)).sum()); tn = int(((yhat == 0) & (y == 0)).sum())
    p = tp / max(tp + fp, 1); r = tp / max(tp + fn, 1); s = tn / max(tn + fp, 1)
    return {"F1": 2 * p * r / max(p + r, 1e-9), "precision": p, "recall": r,
            "balanced_acc": (r + s) / 2, "accuracy": (tp + tn) / len(y)}


OUT = Path(__file__).resolve().parent / "results_weekly"
lock = json.loads((OUT / "lock.json").read_text())["models"]["FINAL_weekly"]
t = lock["thresholds_on_calibrated_prob"]["max_accuracy"]

def calibrate(raw):
    z = np.log(np.clip(raw, 1e-6, 1 - 1e-6) / (1 - np.clip(raw, 1e-6, 1 - 1e-6)))
    return 1 / (1 + np.exp(-(lock["platt_coef"] * z + lock["platt_intercept"])))

cal = pd.read_parquet(OUT.parent / "runs/FINAL_weekly/pred_calibrate.parquet")
pc = calibrate(cal.prob.values)
band = float(np.quantile(np.abs(pc - t), 0.20))          # 20% of 2021 cell-weeks fall inside the band
lo, hi = t - band, t + band
rule = {"threshold": t, "watch_band": [lo, hi], "chosen_on": "2021 calibrate", "target_coverage": 0.80}
(OUT / "risk_tier_rule.json").write_text(json.dumps(rule, indent=1))
print("rule (locked on 2021):", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in rule.items()})

te = pd.read_parquet(OUT / "test_predictions_FINAL_weekly.parquet")      # calibrated probabilities, 2022-2024
y, p = te.target.values, te.prob.values
high, low = p >= hi, p < lo
watch = ~(high | low)
firm = ~watch
yhat = (p >= t).astype(int)
res = {"all cells (forced yes/no)": scores(y, yhat), "firm HIGH/LOW cells only": scores(y[firm], yhat[firm])}
print(pd.DataFrame(res).T.round(4).to_string())
tiers = pd.DataFrame({
    "tier": ["HIGH", "WATCH", "LOW"],
    "share_of_cells": [high.mean(), watch.mean(), low.mean()],
    "actual_fire_rate": [y[high].mean(), y[watch].mean(), y[low].mean()],
    "share_of_all_fires": [y[high].sum() / y.sum(), y[watch].sum() / y.sum(), y[low].sum() / y.sum()]})
print(tiers.round(4).to_string(index=False))
json.dump({"rule": rule, "metrics": res, "tiers": tiers.to_dict("records")}, open(OUT / "risk_tiers_test.json", "w"), indent=1, default=float)
