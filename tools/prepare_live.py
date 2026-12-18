"""Export only fixed geospatial features, 20 km sample locations and pre-2016 priors."""
import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def export(source):
    dest = ROOT / "data/live"
    dest.mkdir(exist_ok=True)
    grid = pd.read_parquet(source / "data/grid.parquet")
    static = pd.read_parquet(source / "pbl_v2/data/features_v2.parquet",
                             filters=[("date", "==", pd.Timestamp("2023-07-15"))])
    cols = [c for c in static.columns if c.startswith(("lc_", "terrain_", "raster_"))]
    fixed = grid.merge(static[["cell_id", *cols]], on="cell_id", validate="1:1")
    samples = pd.read_parquet(source / "data/enrichment_v1/samples_20000m.parquet",
                              columns=["cell_id", "longitude", "latitude"])
    priors = pd.read_parquet(source / "reports/wilf_upgrade/sources/historical_prior_vintage.parquet")
    if len(fixed) != 805 or set(samples.cell_id) != set(grid.cell_id) or len(priors) != 805*365:
        raise ValueError("Missing reference cells")
    for name, frame in [("grid", fixed), ("samples", samples), ("priors", priors)]:
        frame.to_parquet(dest / (name+".parquet"), compression="zstd", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    export(parser.parse_args().source)
