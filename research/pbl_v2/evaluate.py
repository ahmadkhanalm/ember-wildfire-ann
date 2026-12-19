"""Calibrate and pick thresholds on 2021 (calibrate split) only, write a lock file, then score the
2022-2024 test split once.   python research/pbl_v2/evaluate.py --weekly
"""
import json
from datetime import datetime, timezone

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, precision_recall_curve,
                             roc_auc_score, roc_curve)

import sys

from train import DATA, DEV, RUNS, HERE, Net, Prep, add_labels, predict

# Reuse the app's restricted tensor loader for the locally generated checkpoints.
sys.path.insert(0, str(HERE.parents[1]))
from backend.inference import load_checkpoint

WEEKLY = "--daily" not in sys.argv
RUNS_TO_SCORE = {"FINAL_weekly": ""} if WEEKLY else {"FINAL_lead7": "", "FINAL_lead3": "_lag3", "FINAL_lead1": "_lag1"}
HEADLINE = "FINAL_weekly" if WEEKLY else "FINAL_lead7"
SEEDS = [42, 123, 2026, 7, 99]
OUT = HERE / ("results_weekly" if WEEKLY else "results")
FIG = OUT / "figures"
PRIOR_PBL_TEST = {"auc": 0.89972, "ap": 0.59451, "brier": 0.07665, "accuracy_dev_threshold": 0.89215,
                  "source": "PBL_RESULTS.md (enriched_wide, same 2022-2024 test rows)"}


def ensemble(run, df):
    probs = []
    for s in SEEDS:
        ck = load_checkpoint(RUNS / run / f"seed{s}.pt")
        prep = Prep.from_state(ck["prep"])
        cfg = ck["config"]
        net = Net(ck["inputs"], len(ck["cells"]), len(ck["states"]), cfg["emb"], cfg["widths"], cfg["dropout"],
                  2 if cfg.get("target") == "multi" else 1).to(DEV)
        net.load_state_dict(ck["state_dict"])
        X = torch.tensor(prep(df[ck["cols"]].to_numpy(np.float32)), device=DEV)
        c = torch.tensor(pd.Index(ck["cells"]).get_indexer(df.cell_id), device=DEV)
        st = torch.tensor(pd.Index(ck["states"]).get_indexer(df.state), device=DEV)
        probs.append(predict(net, X, c, st))
    return np.mean(probs, axis=0), ck["cols"]


def labelled(run, df):
    """Apply the run's target definition; scoring code below reads `target`."""
    t = json.loads((RUNS / run / "summary.json").read_text())["config"].get("target", "daily")
    df = add_labels(df, t).reset_index(drop=True)
    df["target"] = df["label"].astype(int)
    return df


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))[:, None]


def threshold_metrics(y, p, t):
    tn, fp, fn, tp = confusion_matrix(y, p >= t, labels=[0, 1]).ravel()
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    spec = tn / max(tn + fp, 1)
    return {"threshold": float(t), "accuracy": (tp + tn) / len(y), "balanced_accuracy": (rec + spec) / 2,
            "precision": prec, "recall": rec, "specificity": spec, "f1": 2 * prec * rec / max(prec + rec, 1e-9),
            "tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn)}


def choose_thresholds(y, p):
    grid = np.unique(np.quantile(p, np.linspace(0.5, 0.995, 400)))
    ms = [threshold_metrics(y, p, t) for t in grid]
    return {"max_accuracy": max(ms, key=lambda m: m["accuracy"])["threshold"],
            "max_balanced_accuracy": max(ms, key=lambda m: m["balanced_accuracy"])["threshold"],
            "max_f1": max(ms, key=lambda m: m["f1"])["threshold"]}


def budget_recall(df, prob, share=0.20):
    rank = df.assign(p=prob).groupby("date").p.rank(ascending=False, method="first")
    per_day = df.groupby("date").cell_id.transform("size")
    alert = rank <= np.floor(share * per_day)
    return float(df.target[alert].sum() / df.target.sum())


def main():
    OUT.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)
    lock, results = {"locked_utc": datetime.now(timezone.utc).isoformat(), "models": {}}, {}

    # ---- Phase 1: everything chosen on 2021 only, then written to disk before test is read
    cal_state = {}
    for run, suf in RUNS_TO_SCORE.items():
        cal = labelled(run, pd.read_parquet(DATA / f"features_v2{suf}.parquet", filters=[("split", "==", "calibrate")]))
        raw, cols = ensemble(run, cal)
        platt = LogisticRegression(C=1e6).fit(logit(raw), cal.target)
        pc = platt.predict_proba(logit(raw))[:, 1]
        th = choose_thresholds(cal.target.to_numpy(), pc)
        cal_state[run] = (platt, th, cols)
        lock["models"][run] = {"platt_coef": float(platt.coef_[0, 0]), "platt_intercept": float(platt.intercept_[0]),
                               "thresholds_on_calibrated_prob": th, "seeds": SEEDS,
                               "calibrate_auc": roc_auc_score(cal.target, raw)}
    (OUT / "lock.json").write_text(json.dumps(lock, indent=1))
    print("lock written:", json.dumps(lock["models"][HEADLINE], indent=1))

    # ---- Phase 2: single test pass on 2022-2024
    rows = []
    for run, suf in RUNS_TO_SCORE.items():
        platt, th, cols = cal_state[run]
        te = labelled(run, pd.read_parquet(DATA / f"features_v2{suf}.parquet", filters=[("split", "==", "test")]))
        raw, _ = ensemble(run, te)
        p = platt.predict_proba(logit(raw))[:, 1]
        y = te.target.to_numpy()
        r = {"model": run, "rows": len(y), "positives": int(y.sum()), "prevalence": float(y.mean()),
             "auc": roc_auc_score(y, p), "ap": average_precision_score(y, p), "brier": brier_score_loss(y, p),
             "all_negative_accuracy": 1 - y.mean(), "recall_at_20pct_daily_budget": budget_recall(te, p)}
        for name, t in th.items():
            r[name] = threshold_metrics(y, p, t)
        r["by_year"] = {int(yr): {"auc": roc_auc_score(g.target, p[g.index]), "ap": average_precision_score(g.target, p[g.index])}
                        for yr, g in te.groupby(te.date.dt.year)}
        results[run] = r
        rows.append({"model": run, "AUC": r["auc"], "AP": r["ap"], "Brier": r["brier"],
                     "BalAcc": r["max_balanced_accuracy"]["balanced_accuracy"], "Acc@acc-thr": r["max_accuracy"]["accuracy"],
                     "F1@f1-thr": r["max_f1"]["f1"], "Recall@20%": r["recall_at_20pct_daily_budget"]})
        if run == HEADLINE:
            te_head, p_head = te[["date", "cell_id", "state", "target"]].assign(prob=p), p
            clim = te.clim_freq.to_numpy()
            results["climatology_baseline"] = {"auc": roc_auc_score(y, clim), "ap": average_precision_score(y, clim),
                                               "recall_at_20pct_daily_budget": budget_recall(te, clim)}
    results["prior_pbl_ann"] = PRIOR_PBL_TEST if not WEEKLY else "daily-target model; not comparable (see results/test_results.json)"
    (OUT / "test_results.json").write_text(json.dumps(results, indent=1, default=float))
    te_head.to_parquet(OUT / f"test_predictions_{HEADLINE}.parquet", index=False)
    table = pd.DataFrame(rows)
    table.to_csv(OUT / "test_summary.csv", index=False)
    print(table.round(4).to_string(index=False))
    print("climatology:", results["climatology_baseline"])
    print("headline per year:", results[HEADLINE]["by_year"])
    print("headline thresholds:", {k: {m: round(v[m], 4) for m in ("accuracy", "balanced_accuracy", "precision", "recall", "f1")}
                                   for k, v in results[HEADLINE].items() if isinstance(v, dict) and "accuracy" in v})
    figures(te_head, results)


def figures(te, results):
    y, p = te.target.to_numpy(), te.prob.to_numpy()
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.5))
    f, t, _ = roc_curve(y, p)
    ax[0].plot(f, t, label=f"ANN (AUC {results[HEADLINE]['auc']:.3f})")
    ax[0].plot([0, 1], [0, 1], "k--", lw=0.8)
    ax[0].set(xlabel="False positive rate", ylabel="True positive rate", title="ROC, test 2022-2024")
    pr, rc, _ = precision_recall_curve(y, p)
    ax[1].plot(rc, pr, label=f"ANN (AP {results[HEADLINE]['ap']:.3f})")
    ax[1].axhline(y.mean(), color="k", ls="--", lw=0.8, label=f"prevalence {y.mean():.3f}")
    ax[1].set(xlabel="Recall", ylabel="Precision", title="Precision-recall, test")
    bins = pd.qcut(p, 20, duplicates="drop")
    rel = pd.DataFrame({"p": p, "y": y, "b": bins}).groupby("b", observed=True).mean()
    ax[2].plot(rel.p, rel.y, "o-")
    ax[2].plot([0, 1], [0, 1], "k--", lw=0.8)
    ax[2].set(xlabel="Predicted probability", ylabel="Observed frequency", title="Reliability (calibrated)")
    for a in ax[:2]:
        a.legend()
    fig.tight_layout()
    fig.savefig(FIG / "roc_pr_reliability.png", dpi=150)

    m = results[HEADLINE]["max_balanced_accuracy"]
    cm = np.array([[m["tn"], m["fp"]], [m["fn"], m["tp"]]])
    fig, a = plt.subplots(figsize=(4.5, 4))
    a.imshow(cm, cmap="Blues")
    for i in range(2):
        for j in range(2):
            a.text(j, i, f"{cm[i, j]:,}", ha="center", va="center", color="black")
    a.set(xticks=[0, 1], yticks=[0, 1], xticklabels=["no fire", "fire"], yticklabels=["no fire", "fire"],
          xlabel="Predicted", ylabel="Recorded", title=f"Test, balanced-accuracy threshold\nBalAcc {m['balanced_accuracy']:.3f}")
    fig.tight_layout()
    fig.savefig(FIG / "confusion_matrix.png", dpi=150)

    s = json.loads((RUNS / HEADLINE / "summary.json").read_text())
    fig, a = plt.subplots(1, 2, figsize=(11, 4))
    for seed, r in s["seeds"].items():
        h = pd.DataFrame(r["history"])
        a[0].plot(h.epoch, h.train_loss, label=f"seed {seed}")
        a[1].plot(h.epoch, h.tune_auc, label=f"seed {seed}")
    a[0].set(xlabel="Epoch", ylabel="Train BCE", title="Training loss")
    a[1].set(xlabel="Epoch", ylabel="AUC (2020 tune)", title="Validation AUC (early stopping on AP)")
    a[1].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "learning_curves.png", dpi=150)


if __name__ == "__main__":
    main()
