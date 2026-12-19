"""PBL v2 ANN training. Uses train (2016-2019) for fitting and tune (2020) for early stopping
and model selection. The test split (2022-2024) is never loaded here.

  See research/README.md for the original Weekly v3 multi-task configuration.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import average_precision_score, roc_auc_score

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
RUNS = HERE / "runs"
DEV = torch.device("cuda" if torch.cuda.is_available() else "cpu")
MULTI = False


def feature_columns(kind, suffix=""):
    f = json.loads((DATA / f"feature_list{suffix}.json").read_text())
    return f["base"] + (f["new"] if kind == "v2" else [])


def load(splits, cols, suffix=""):
    df = pd.read_parquet(DATA / f"features_v2{suffix}.parquet", columns=["date", "cell_id", "state", "split", "target"] + cols,
                         filters=[("split", "in", splits)])
    assert "test" not in splits or Path(__file__).name == "evaluate.py"
    return df


class Prep:
    """Train-only median imputation, missing indicators, percentile clipping, standardization."""

    def fit(self, X):
        self.med = np.nanmedian(X, axis=0)
        self.miss = np.where(np.isnan(X).any(axis=0))[0]
        Xf = np.where(np.isnan(X), self.med, X)
        self.lo, self.hi = np.percentile(Xf, [0.1, 99.9], axis=0)
        Xc = np.clip(Xf, self.lo, self.hi)
        self.mu, self.sd = Xc.mean(0), Xc.std(0) + 1e-6
        return self

    def __call__(self, X):
        ind = np.isnan(X[:, self.miss]).astype(np.float32)
        Xf = np.where(np.isnan(X), self.med, X)
        Xc = (np.clip(Xf, self.lo, self.hi) - self.mu) / self.sd
        return np.hstack([Xc, ind]).astype(np.float32)

    def state(self):
        return {k: getattr(self, k) for k in ("med", "miss", "lo", "hi", "mu", "sd")}

    @classmethod
    def from_state(cls, s):
        p = cls()
        for k, v in s.items():
            setattr(p, k, v)
        return p


SPLIT_END = {"train": "2019-12-31", "tune": "2020-12-31", "calibrate": "2021-12-31", "test": "2024-12-31"}


def add_labels(df, target):
    """'daily' = stored label. 'weekly' = any fire on days t..t+6. 'multi' = weekly (primary) + daily (auxiliary).
    For window targets, rows in the last 6 days of each split are dropped so no label reaches into the next split."""
    if target == "daily":
        return df.assign(label=df.target)
    import build_features as bf
    grid = pd.read_parquet(HERE.parent / "data/grid.parquet")
    cells = sorted(grid.cell_id)
    m = bf.daily_counts(cells)
    c = np.concatenate([np.zeros((m.shape[0], 1)), np.cumsum(m, 1)], 1)
    T = m.shape[1]
    week = (c[:, np.minimum(np.arange(T) + 7, T)] - c[:, np.arange(T)]) > 0
    ci = pd.Index(cells).get_indexer(df.cell_id)
    di = (df.date - bf.START).dt.days.to_numpy()
    df = df.assign(label=week[ci, di].astype(np.float32), aux=df.target.astype(np.float32))
    end = pd.to_datetime(df.split.map(SPLIT_END))
    return df[df.date <= end - pd.Timedelta(days=6)].reset_index(drop=True)


class Net(nn.Module):
    def __init__(self, d_in, n_cells, n_states, emb, widths=(512, 256, 128), dropout=0.2, n_out=1):
        super().__init__()
        self.emb = emb
        extra = 0
        if emb:
            self.cell_emb = nn.Embedding(n_cells, 16)
            self.state_emb = nn.Embedding(n_states, 4)
            extra = 20
        layers, d = [], d_in + extra
        for w in widths:
            layers += [nn.Linear(d, w), nn.BatchNorm1d(w), nn.SiLU(), nn.Dropout(dropout)]
            d = w
        layers.append(nn.Linear(d, n_out))
        self.mlp = nn.Sequential(*layers)
        self.n_out = n_out

    def forward(self, x, cell, state):
        if self.emb:
            x = torch.cat([x, self.cell_emb(cell), self.state_emb(state)], 1)
        out = self.mlp(x)
        return out.squeeze(1) if self.n_out == 1 else out


def predict(model, X, c, s, bs=65536):
    """Probability of the primary target (column 0 for multi-task networks)."""
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(X), bs):
            p = torch.sigmoid(model(X[i:i + bs], c[i:i + bs], s[i:i + bs])).float().cpu()
            out.append(p if p.dim() == 1 else p[:, 0])
    return torch.cat(out).numpy()


def metrics(y, p):
    return {"auc": float(roc_auc_score(y, p)), "ap": float(average_precision_score(y, p)), "n": int(len(y)), "prev": float(y.mean())}


def primary(y):
    return y if y.dim() == 1 else y[:, 0]


def fit_one(seed, tr, tu, n_cells, n_states, emb, epochs, lr, wd, dropout, widths, pos_weight, log, n_out=1):
    torch.manual_seed(seed)
    np.random.seed(seed)
    model = Net(tr[0].shape[1], n_cells, n_states, emb, widths, dropout, n_out).to(DEV)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=wd)
    bs = 8192
    steps = epochs * ((len(tr[0]) + bs - 1) // bs)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=steps, pct_start=0.1)
    lossf = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(pos_weight, device=DEV))
    best, best_state, bad, hist = -1, None, 0, []
    g = torch.Generator(device=DEV).manual_seed(seed)
    for ep in range(epochs):
        model.train()
        perm = torch.randperm(len(tr[0]), device=DEV, generator=g)
        tot = 0.0
        for i in range(0, len(perm), bs):
            b = perm[i:i + bs]
            loss = lossf(model(tr[0][b], tr[1][b], tr[2][b]), tr[3][b])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            tot += loss.item() * len(b)
        ptu = predict(model, tu[0], tu[1], tu[2])
        m = metrics(primary(tu[3]).cpu().numpy(), ptu)
        hist.append({"epoch": ep + 1, "train_loss": tot / len(perm), "tune_auc": m["auc"], "tune_ap": m["ap"]})
        log(f"  seed {seed} ep {ep + 1:2d} loss {tot / len(perm):.4f} tune AUC {m['auc']:.4f} AP {m['ap']:.4f}")
        if m["ap"] > best:
            best, bad = m["ap"], 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= 4:
                break
    model.load_state_dict(best_state)
    return model, hist


def to_dev(df, cols, prep, cell_ix, state_ix):
    X = torch.tensor(prep(df[cols].to_numpy(np.float32)), device=DEV)
    c = torch.tensor(cell_ix.get_indexer(df.cell_id), device=DEV)
    s = torch.tensor(state_ix.get_indexer(df.state), device=DEV)
    ycols = ["label", "aux"] if "aux" in df and MULTI else ["label"]
    y = torch.tensor(df[ycols].to_numpy(np.float32), device=DEV)
    y = y[:, 0] if y.shape[1] == 1 else y
    return X, c, s, y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--features", default="v2", choices=["base", "v2"])
    ap.add_argument("--emb", type=int, default=1)
    ap.add_argument("--seeds", type=int, nargs="+", default=[42])
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--wd", type=float, default=1e-4)
    ap.add_argument("--dropout", type=float, default=0.2)
    ap.add_argument("--widths", type=int, nargs="+", default=[512, 256, 128])
    ap.add_argument("--pos_weight", type=float, default=1.0)
    ap.add_argument("--target", default="daily", choices=["daily", "weekly", "multi"])
    ap.add_argument("--suffix", default="", help="feature file suffix, e.g. _lag1 for the lead-time sensitivity")
    a = ap.parse_args()

    out = RUNS / a.name
    out.mkdir(parents=True, exist_ok=True)
    logf = open(out / "log.txt", "w")

    def log(msg):
        print(msg, flush=True)
        logf.write(msg + "\n")
        logf.flush()

    cols = feature_columns(a.features, a.suffix)
    df = add_labels(load(["train", "tune", "calibrate"], cols, a.suffix), a.target)
    global MULTI
    MULTI = a.target == "multi"
    grid = pd.read_parquet(HERE.parent / "data/grid.parquet")
    cell_ix, state_ix = pd.Index(sorted(grid.cell_id)), pd.Index(sorted(grid.state.unique()))
    tr_df, tu_df, ca_df = (df[df.split == s].reset_index(drop=True) for s in ("train", "tune", "calibrate"))
    del df
    prep = Prep().fit(tr_df[cols].to_numpy(np.float32))
    tr, tu, ca = (to_dev(d, cols, prep, cell_ix, state_ix) for d in (tr_df, tu_df, ca_df))
    log(f"{a.name}: features={a.features} ({len(cols)} cols -> {tr[0].shape[1]} inputs) emb={a.emb} device={DEV} "
        f"train={len(tr_df):,} tune={len(tu_df):,} calibrate={len(ca_df):,} target={a.target} prevalence(tune)={tu_df.label.mean():.3f}")

    summary = {"config": vars(a), "inputs": int(tr[0].shape[1]), "seeds": {}}
    preds = {"tune": [], "calibrate": []}
    for seed in a.seeds:
        t0 = time.time()
        model, hist = fit_one(seed, tr, tu, len(cell_ix), len(state_ix), a.emb, a.epochs, a.lr, a.wd,
                              a.dropout, a.widths, a.pos_weight, log, 2 if MULTI else 1)
        # train metrics on a fixed 300k subsample (overfitting check)
        sub = torch.arange(0, len(tr[0]), max(1, len(tr[0]) // 300_000), device=DEV)
        ptr = predict(model, tr[0][sub], tr[1][sub], tr[2][sub])
        ptu, pca = predict(model, *tu[:3]), predict(model, *ca[:3])
        res = {"train": metrics(primary(tr[3][sub]).cpu().numpy(), ptr), "tune": metrics(tu_df.label.to_numpy(), ptu),
               "calibrate": metrics(ca_df.label.to_numpy(), pca), "history": hist, "minutes": (time.time() - t0) / 60}
        summary["seeds"][seed] = res
        preds["tune"].append(ptu)
        preds["calibrate"].append(pca)
        torch.save({"state_dict": model.state_dict(), "prep": prep.state(), "cols": cols, "config": vars(a),
                    "cells": list(cell_ix), "states": list(state_ix), "inputs": int(tr[0].shape[1])}, out / f"seed{seed}.pt")
        log(f"seed {seed}: train AUC {res['train']['auc']:.4f} | tune AUC {res['tune']['auc']:.4f} AP {res['tune']['ap']:.4f} "
            f"| calibrate AUC {res['calibrate']['auc']:.4f} AP {res['calibrate']['ap']:.4f} | {res['minutes']:.1f} min")

    ens = {k: np.mean(v, axis=0) for k, v in preds.items()}
    summary["ensemble"] = {"tune": metrics(tu_df.label.to_numpy(), ens["tune"]),
                           "calibrate": metrics(ca_df.label.to_numpy(), ens["calibrate"])}
    for k, d in (("tune", tu_df), ("calibrate", ca_df)):
        d[["date", "cell_id", "state", "target", "label"]].assign(prob=ens[k]).to_parquet(out / f"pred_{k}.parquet", index=False)
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    log(f"ENSEMBLE tune AUC {summary['ensemble']['tune']['auc']:.4f} AP {summary['ensemble']['tune']['ap']:.4f} | "
        f"calibrate AUC {summary['ensemble']['calibrate']['auc']:.4f} AP {summary['ensemble']['calibrate']['ap']:.4f}")


if __name__ == "__main__":
    main()
