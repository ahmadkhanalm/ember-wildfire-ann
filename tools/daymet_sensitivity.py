"""Sensitivity only. Remove Daymet from historical rows without changing any weights."""
import torch
from pathlib import Path
import pandas as pd
import numpy as np
import pyarrow.parquet as pq
from backend.inference import Ensemble
import sys

def run(bundle):
    torch.set_num_threads(4)
    ann = Ensemble(bundle)
    results = []
    for b in pq.ParquetFile(bundle / "features_v2.parquet").iter_batches(batch_size=32768):
        frame = b.to_pandas()
        base = ann.predict(frame)
        for col in ann.columns:
            if col.startswith("daymet_"):
                frame[col] = np.nan
        frame["daymet_source_unavailable"] = 1
        frame["daymet_observed_days30"] = 0
        results.append(pd.DataFrame(dict(cell_id=frame.cell_id, date=frame.date,
                                         original=base, masked=ann.predict(frame))))
    scores = pd.concat(results).merge(pd.read_parquet(bundle / "test_predictions_FINAL_weekly.parquet"),
                                      on=["date", "cell_id"], validate="1:1")
    print("Historical sensitivity only", len(scores))
    for key in ["original","masked"]:
        positive = scores[key] >= ann.threshold
        print(key, "accuracy", (positive == scores.target).mean(),
              "recall", positive[scores.target == 1].mean())
    print("mean absolute score difference", (scores.original-scores.masked).abs().mean())

if __name__ == "__main__":
    run(Path(sys.argv[1]))
