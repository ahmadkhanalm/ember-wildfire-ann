"""Bundle frozen Weekly v3 artifacts and losslessly subset the held-out feature panel."""

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "3. PBL" / "wildfire_us_2026-10-30"
PREDICTIONS = "test_predictions_FINAL_weekly.parquet"
FEATURES = "features_v2.parquet"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def prepare(source, output, demo):
    project = source / "pbl_v2"
    results = project / "results_weekly"
    report = read_json(results / "web_summary.json")
    if report["model"] != "weekly_v3" or sha256(results / PREDICTIONS) != report["predictions_sha256"]:
        raise ValueError("Wrong or altered reference predictions. Expected the locked Weekly v3 release.")

    start, end = ("2024-06-01", "2024-08-31") if demo else report["test_period"]
    context = datetime.fromisoformat(start) - timedelta(days=29 if demo else 0)
    date_range = [("date", ">=", context), ("date", "<=", datetime.fromisoformat(end))]
    reference = pq.read_table(results / PREDICTIONS, filters=date_range)
    keys = ["date", "cell_id", "state"]
    index = reference.select(keys).to_pandas()
    if index.duplicated(["date", "cell_id"]).any() or not index.date.is_monotonic_increasing:
        raise ValueError("Duplicate or unsorted reference keys")
    if set(index.date.dt.date) != {
        (context + timedelta(days=i)).date()
        for i in range((datetime.fromisoformat(end) - context).days + 1)
    }:
        raise ValueError("Incomplete date range")
    pq.write_table(reference, output / PREDICTIONS, compression="zstd")

    # Bounded memory. Preserve all feature dtypes and missing values and retain
    # source row order. The daily target is distinct from the weekly reference.
    panel = pq.ParquetFile(project / "data" / FEATURES)
    row = 0
    with pq.ParquetWriter(output / FEATURES, panel.schema_arrow, compression="zstd",
                          compression_level=7 if demo else 3) as writer:
        groups = [i for i in range(panel.num_row_groups)
                  if panel.read_row_group(i, columns=["date"])["date"][-1].as_py() >= context]
        for batch in panel.iter_batches(batch_size=14 * 805, row_groups=groups):
            table = pa.Table.from_batches([batch])
            table = table.filter(
                (pc.field("split") == "test") &
                (pc.field("date") >= context) &
                (pc.field("date") <= datetime.fromisoformat(end))
            )
            if not len(table):
                continue
            expected = reference.slice(row, len(table)).select(keys)
            if not table.select(keys).equals(expected):
                raise ValueError("Feature and reference keys do not match")
            writer.write_table(table)
            row += len(table)
    if row != len(reference):
        raise ValueError("Missing feature rows")

    seeds = read_json(results / "lock.json")["models"]["FINAL_weekly"]["seeds"]
    if seeds != [42, 123, 2026, 7, 99]:
        raise ValueError("Expected the five locked Weekly v3 model seeds")
    artifacts = [
        source / "data" / "grid.parquet",
        project / "data" / "feature_list.json",
        project / "audit_v3" / "year.csv",
        *(project / "runs" / "FINAL_weekly" / f"seed{seed}.pt" for seed in seeds),
        *(results / name for name in ("lock.json", "risk_tier_rule.json", "risk_tiers_test.json",
                                      "test_results.json", "web_summary.json")),
    ]
    for artifact in artifacts:
        shutil.copyfile(artifact, output / artifact.name)
    manifest = {
        "model": report["model"], "start_date": start, "end_date": end,
        "context_start_date": context.date().isoformat(), "rows": row,
        "sha256": {f.name: sha256(f) for f in sorted(output.iterdir())},
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE, help="Original wildfire_us_2026-10-30 directory")
    parser.add_argument("--demo", action="store_true", help="Only June through August 2024 with May history")
    args = parser.parse_args()
    destination = ROOT / "data" / ("demo" if args.demo else "full")
    destination.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".prepare-") as tmp:
        stage = Path(tmp)
        prepare(args.source, stage, args.demo)
        destination.mkdir(exist_ok=True)
        manifest = stage / "manifest.json"
        for name in read_json(manifest)["sha256"]:
            (stage / name).replace(destination / name)
        manifest.replace(destination / manifest.name)
    print(f"Prepared {destination} ({read_json(destination / 'manifest.json')['rows']:,} rows)")


if __name__ == "__main__":
    main()
