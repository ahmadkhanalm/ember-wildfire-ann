"""Verify every bundled feature row against the frozen weekly ANN test export.

From the app directory run:
    python -m tests.parity --data data/demo
    python -m tests.parity --data data/full --reference PATH_TO_ORIGINAL_PARQUET
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import torch

from backend.inference import Ensemble


def verify(data: Path, reference: Path) -> None:
    torch.set_num_threads(4)
    model = Ensemble(data)
    keys = ["date", "cell_id"]
    ref = pd.read_parquet(reference).set_index(keys, verify_integrity=True)
    # The three published cutoffs and both edges of the WATCH band, independently
    # copied from the weekly v3 lock and risk_tier_rule, not inferred from scores.
    thresholds = np.array([0.4776058428381623, 0.3299949528803503, 0.39431848304164147,
                           0.2996745936964692, 0.6555370919798554])
    changed = np.zeros(len(thresholds), dtype=np.int64)
    seen = np.zeros(len(ref), dtype=bool)
    correct = 0
    max_error = 0.0
    for batch in pq.ParquetFile(data / "features_v2.parquet").iter_batches(batch_size=32768):
        frame = batch.to_pandas()
        idx = pd.MultiIndex.from_frame(frame[keys])
        loc = ref.index.get_indexer(idx)
        if idx.has_duplicates or (loc < 0).any() or seen[loc].any():
            raise ValueError("Duplicate feature keys or missing reference rows")
        seen[loc] = True
        expected = ref.iloc[loc]
        if not np.array_equal(frame.state, expected.state):
            raise ValueError("State mapping differs from test export")
        # Deliberately withhold both the reference scores and the daily target.
        actual = model.predict(frame.drop(columns=["target", "prob"], errors="ignore"))
        if actual.shape != (len(frame),) or not np.all((actual >= 0) & (actual <= 1)):
            raise ValueError("Invalid ANN probability output")
        saved = expected.prob.to_numpy()
        max_error = max(max_error, float(np.max(np.abs(actual - saved))))
        changed += ((actual[:, None] >= thresholds) != (saved[:, None] >= thresholds)).sum(axis=0)
        correct += int(np.sum((actual >= thresholds[0]) == expected.target.to_numpy()))

    manifest = json.loads((data / "manifest.json").read_bytes())
    dates = ref.index.get_level_values("date")
    in_bundle = ((dates >= pd.Timestamp(manifest["context_start_date"])) &
                 (dates <= pd.Timestamp(manifest["end_date"])))
    if seen.sum() != manifest["rows"] or not np.array_equal(seen, in_bundle):
        raise ValueError("Bundle is missing rows or contains unexpected dates")
    print(f"Rows {seen.sum():,} | max absolute error {max_error:.3g} | "
          f"changed decisions {changed.tolist()} | accuracy on covered rows {correct / seen.sum():.6%}")
    if max_error > 1e-6 or changed.any():
        raise ValueError("Weekly v3 parity failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/demo"))
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    verify(args.data, args.reference or args.data / "test_predictions_FINAL_weekly.parquet")

