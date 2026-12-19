"""Local weekly risk API with separate historical and experimental live routes."""
import os
from contextlib import asynccontextmanager
from datetime import date as Day, timedelta
from pathlib import Path
from threading import Lock
from typing import Annotated

import pandas as pd
import torch
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles

from .live import router as live_router
from .manual import router as manual_router
from .inference import Ensemble, read_json, verify_file

ROOT = Path(__file__).resolve().parents[1]
DateQuery = Annotated[str, Query(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


def bundle_directory() -> Path:
    if os.environ.get("EMBER_DATA"):
        return Path(os.environ["EMBER_DATA"]).expanduser().resolve()
    full = ROOT / "data/full"
    return full if (full / "manifest.json").is_file() else ROOT / "data/demo"


def window(day: Day) -> dict:
    return {
        "date": day.isoformat(),
        "input_end": (day - timedelta(days=7)).isoformat(),
        "window_end": (day + timedelta(days=6)).isoformat(),
    }


class Archive:
    """Use only approved feature columns during inference. Join labels afterwards."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.model = Ensemble(folder)
        for name in ("features_v2.parquet", "test_predictions_FINAL_weekly.parquet",
                     "test_results.json", "risk_tiers_test.json", "year.csv"):
            verify_file(folder / name, self.model.hashes)
        manifest = read_json(folder / "manifest.json")
        self.start = Day.fromisoformat(manifest["start_date"])
        self.end = Day.fromisoformat(manifest["end_date"])
        self.info = self.metadata()
        self.compute = Lock()

    def metadata(self):
        scores = read_json(self.folder / "test_results.json")["FINAL_weekly"]
        tiers = read_json(self.folder / "risk_tiers_test.json")
        annual = pd.read_csv(self.folder / "year.csv", index_col=0)
        return {
            "name": "Weekly ANN", "version": "v3",
            "start": self.start.isoformat(), "end": self.end.isoformat(),
            "seeds": self.model.seeds, "features": len(self.model.columns), "grid_km": 160,
            "threshold": self.model.threshold, "watch_band": self.model.band,
            "metrics": {
                **scores["max_accuracy"],
                "rows": scores["rows"], "auc": scores["auc"], "ap": scores["ap"],
                "baseline": scores["all_negative_accuracy"],
                "firm_accuracy": tiers["metrics"]["firm HIGH/LOW cells only"]["accuracy"],
                "coverage": sum(row["share_of_cells"] for row in tiers["tiers"]
                                if row["tier"] != "WATCH"),
            },
            "years": [
                {"year": int(year), "accuracy": row.accuracy,
                 "ap": row.ap, "rows": int(row.rows)}
                for year, row in annual.iterrows()
            ],
        }

    def parse(self, date: str) -> Day:
        try:
            day = Day.fromisoformat(date)
        except ValueError as error:
            raise HTTPException(422, "Invalid calendar date") from error
        if not self.start <= day <= self.end:
            raise HTTPException(422, f"Choose a date from {self.start} through {self.end}.")
        return day

    def run(self, day: Day, cell: str | None = None) -> pd.DataFrame:
        stamp = pd.Timestamp(day)
        filters = [("date", "==", stamp)]
        if cell is not None:
            filters = [("cell_id", "==", cell), ("date", "<=", stamp),
                       ("date", ">=", stamp - pd.Timedelta(days=29))]
        # Bound memory and CPU use if the UI requests several dates in rapid succession.
        with self.compute:
            frame = pd.read_parquet(
                self.folder / "features_v2.parquet", filters=filters,
                columns=["date", "cell_id", "state", *self.model.columns],
            )
            if not frame.date.eq(stamp).any():
                raise HTTPException(404, "No eligible data for this area and date.")
            frame["prob"] = self.model.predict(frame)
            observed = pd.read_parquet(
                self.folder / "test_predictions_FINAL_weekly.parquet", filters=filters,
                columns=["date", "cell_id", "target"],
            )
        rows = frame.merge(observed, on=["date", "cell_id"], how="left", validate="1:1")
        if rows.target.isna().any():
            raise HTTPException(503, "Historical labels do not match the selected data.")
        return rows

    def summary(self, row) -> dict:
        p = float(row.prob)
        return {"id": row.cell_id, "state": row.state,
                "lat": float(row.latitude), "lon": float(row.longitude),
                "prob": p, "tier": self.model.tier(p), "actual": int(row.target)}


@asynccontextmanager
async def lifespan(app: FastAPI):
    torch.set_num_threads(min(4, torch.get_num_threads()))
    app.state.archive = Archive(bundle_directory())
    yield
    del app.state.archive


app = FastAPI(title="Ember · Weekly wildfire discovery risk", version="1.0", lifespan=lifespan,
              description="Historical replay and experimental near-real-time inputs. No emergency warnings.")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/model")
def model(request: Request):
    """Frozen settings and metrics from the complete 2022–24 test set."""
    return request.app.state.archive.info


@app.get("/api/map")
def risk_map(request: Request, date: DateQuery):
    """Compute calibrated probabilities across eligible cells for a window start."""
    archive = request.app.state.archive
    day = archive.parse(date)
    frame = archive.run(day)
    return {**window(day), "cells": [archive.summary(r) for r in frame.itertuples(index=False)]}


@app.get("/api/cell/{cell_id}")
def detail(request: Request, cell_id: str, date: DateQuery):
    """Return up to 30 eligible window starts and the last input day's weather."""
    archive = request.app.state.archive
    day = archive.parse(date)
    frame = archive.run(day, cell_id).sort_values("date")
    latest = frame.iloc[-1]
    return {
        **window(day), **archive.summary(latest),
        "history": [{"date": d.date().isoformat(), "prob": float(p)}
                    for d, p in zip(frame.date, frame.prob)],
        # NASA POWER daily UTC values on the input cutoff day.
        "weather": {
            "temp_c": float(latest.T2M_MAX_lag7),
            "humidity_pct": float(latest.RH2M_lag7),
            "precip_mm": float(latest.PRECTOTCORR_lag7),
            "wind_ms": float(latest.WS10M_lag7),
        },
    }


app.include_router(live_router)
app.include_router(manual_router)

dist = ROOT / "frontend/dist"
if (dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
