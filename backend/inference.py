"""CPU inference for FINAL_weekly. The serving path never reads saved probabilities."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn


def read_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def verify_file(path: Path, hashes: dict) -> None:
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    if digest != hashes.get(path.name):
        raise RuntimeError(f"Bundle integrity check failed for {path.name}")


def load_checkpoint(path: Path) -> dict:
    # Training serialized the imputation and scaling arrays as NumPy ndarrays.
    # Keep weights_only on and narrowly allow their reconstruction primitives.
    allow = [
        np._core.multiarray._reconstruct, np.ndarray, np.dtype,
        np.dtypes.Float32DType, np.dtypes.Float64DType,
        np.dtypes.Int32DType, np.dtypes.Int64DType,
    ]
    with torch.serialization.safe_globals(allow):
        return torch.load(path, weights_only=True, map_location="cpu")


class WeeklyNetwork(nn.Module):
    """Same module names, activations and two output heads as pbl_v2/train.py."""

    def __init__(self, checkpoint: dict):
        super().__init__()
        config = checkpoint["config"]
        if config["target"] != "multi" or not config["emb"]:
            raise ValueError("Expected a weekly multi-task model with geographic embeddings")
        self.cell_emb = nn.Embedding(len(checkpoint["cells"]), 16)
        self.state_emb = nn.Embedding(len(checkpoint["states"]), 4)
        width = checkpoint["inputs"] + 20
        layers = []
        for hidden in config["widths"]:
            layers.extend([nn.Linear(width, hidden), nn.BatchNorm1d(hidden),
                           nn.SiLU(), nn.Dropout(config["dropout"])])
            width = hidden
        self.mlp = nn.Sequential(*layers, nn.Linear(width, 2))
        self.load_state_dict(checkpoint["state_dict"])
        self.eval()
        self.requires_grad_(False)

    def forward(self, x, cells, states):
        features = torch.cat((x, self.cell_emb(cells), self.state_emb(states)), dim=1)
        return torch.sigmoid(self.mlp(features)[:, 0])


def preprocess(x: np.ndarray, prep: dict) -> np.ndarray:
    """Replay training transforms in order, including the original missing mask."""
    missing = np.isnan(x)
    filled = np.where(missing, prep["med"], x)
    clipped = np.clip(filled, prep["lo"], prep["hi"])
    normalized = (clipped - prep["mu"]) / prep["sd"]
    return np.hstack((normalized, missing[:, prep["miss"]])).astype(np.float32)


class Ensemble:
    def __init__(self, bundle: Path):
        self.hashes = read_json(bundle / "manifest.json")["sha256"]
        for name in ("lock.json", "feature_list.json", "risk_tier_rule.json"):
            verify_file(bundle / name, self.hashes)
        lock = read_json(bundle / "lock.json")["models"]["FINAL_weekly"]
        self.seeds = lock["seeds"]
        if self.seeds != [42, 123, 2026, 7, 99]:
            raise ValueError("Expected the five frozen FINAL_weekly seeds")
        self.coef = lock["platt_coef"]
        self.intercept = lock["platt_intercept"]
        self.threshold = lock["thresholds_on_calibrated_prob"]["max_accuracy"]
        rule = read_json(bundle / "risk_tier_rule.json")
        if rule["threshold"] != self.threshold:
            raise ValueError("Risk rule does not match the locked accuracy threshold")
        self.band = rule["watch_band"]
        spec = read_json(bundle / "feature_list.json")
        self.columns = spec["base"] + spec["new"]
        self.members = []
        for seed in self.seeds:
            path = bundle / f"seed{seed}.pt"
            verify_file(path, self.hashes)
            ck = load_checkpoint(path)
            if ck["cols"] != self.columns or len(self.columns) != 159:
                raise ValueError("Feature schema mismatch")
            self.members.append((WeeklyNetwork(ck), ck["prep"],
                                 pd.Index(ck["cells"]), pd.Index(ck["states"])))

    @torch.inference_mode()
    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        x = frame[self.columns].to_numpy(np.float32)
        outputs = []
        for net, prep, cells, states in self.members:
            ci = cells.get_indexer(frame.cell_id)
            si = states.get_indexer(frame.state)
            if (ci < 0).any() or (si < 0).any():
                raise ValueError("Unknown cell or state in feature archive")
            y = net(torch.from_numpy(preprocess(x, prep)),
                    torch.from_numpy(ci), torch.from_numpy(si))
            outputs.append(y.numpy())
        # The 2021 calibration was fitted on the logit of the ensemble mean.
        # Calibrating each seed first would change the released probabilities.
        raw = np.clip(np.mean(outputs, axis=0), 1e-6, 1 - 1e-6)
        logits = np.log(raw / (1 - raw))
        calibrated = 1 / (1 + np.exp(-(self.coef * logits + self.intercept)))
        if not np.isfinite(calibrated).all():
            raise ValueError("Non-finite model output")
        return calibrated

    def tier(self, probability: float) -> str:
        low, high = self.band
        return "LOW" if probability < low else "HIGH" if probability >= high else "WATCH"
