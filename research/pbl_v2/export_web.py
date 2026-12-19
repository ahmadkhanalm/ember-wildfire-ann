"""Package the locked weekly v3 test results for the website and the teacher page.
Reads only files already written by evaluate.py --weekly and risk_tiers_test.py; computes no new model output.
Writes results_weekly/web_summary.json."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

HERE = Path(__file__).resolve().parent
OUT = HERE / "results_weekly"
PRED = OUT / "test_predictions_FINAL_weekly.parquet"

te = pd.read_parquet(PRED)
y, p = te.target.to_numpy(), te.prob.to_numpy()
order = np.argsort(-p, kind="stable")


def top(frac):
    k = int(round(frac * len(p)))
    hit = y[order[:k]].sum()
    return {f"recall_top{int(frac * 100)}pct": hit / y.sum(), f"precision_top{int(frac * 100)}pct": hit / k}


site_metrics = {"model": "weekly_v3", "split": "test", "rows": len(y), "prevalence": y.mean(),
                "average_precision": average_precision_score(y, p), "roc_auc": roc_auc_score(y, p),
                "brier": float(np.mean((p - y) ** 2)), **top(0.05), **top(0.10), **top(0.20)}

results = json.loads((OUT / "test_results.json").read_text())
head = results["FINAL_weekly"]
tiers = json.loads((OUT / "risk_tiers_test.json").read_text())
summary = json.loads((HERE / "runs" / "FINAL_weekly" / "summary.json").read_text())
web = {
    "generated_utc": datetime.now(timezone.utc).isoformat(),
    "model": "weekly_v3",
    "label": "Weekly ANN v3 · next 7 days",
    "target": "At least one reported wildfire discovery in the cell on days t to t+6, predicted from inputs that end at t-7",
    "predictions_file": PRED.relative_to(HERE.parent).as_posix(),
    "predictions_sha256": hashlib.sha256(PRED.read_bytes()).hexdigest(),
    "test_period": [str(te.date.min().date()), str(te.date.max().date())],
    "site_metrics": site_metrics,
    "headline": {k: head[k] for k in ("auc", "ap", "brier", "prevalence", "all_negative_accuracy", "rows", "positives")},
    "thresholds": {k: head[k] for k in ("max_accuracy", "max_balanced_accuracy", "max_f1")},
    "per_year": head["by_year"],
    "climatology": results["climatology_baseline"],
    "risk_tiers": tiers,
    "train_auc_by_seed": [round(v["train"]["auc"], 4) for v in summary["seeds"].values()],
    "config": summary["config"],
}
(OUT / "web_summary.json").write_text(json.dumps(web, indent=1, default=float))
print(json.dumps({k: web[k] for k in ("site_metrics", "headline")}, indent=1, default=float))

# The serving bundle expects annual results at the locked binary threshold.
threshold = head["max_accuracy"]["threshold"]
annual = []
for year, group in te.groupby(te.date.dt.year):
    y = group.target.to_numpy()
    pred = group.prob.to_numpy() >= threshold
    tp = int(((y == 1) & pred).sum())
    tn = int(((y == 0) & ~pred).sum())
    fp = int(pred.sum()) - tp
    fn = int(y.sum()) - tp
    annual.append(dict(rows=len(y), tp=tp, fp=fp, fn=fn, tn=tn,
                       accuracy=(tp + tn) / len(y), precision=tp / max(1, tp + fp),
                       recall=tp / max(1, tp + fn), f1=2*tp / max(1, 2*tp + fp + fn),
                       baseline=1-y.mean(), ap=average_precision_score(y, group.prob)))
audit = HERE / "audit_v3"
audit.mkdir(exist_ok=True)
pd.DataFrame(annual, index=sorted(te.date.dt.year.unique())).to_csv(audit / "year.csv")
