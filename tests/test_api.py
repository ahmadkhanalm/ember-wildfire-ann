"""Integration tests for the on-device FastAPI + PyTorch app. No network required."""
import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import torch
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path(os.environ.get("EMBER_TEST_DATA", ROOT / "data/demo")).resolve()


class WeeklyInferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch.dict(os.environ, {"EMBER_DATA": str(BUNDLE)}))
        from backend.main import app

        cls.client = cls.enterClassContext(TestClient(app))
        cls.reference = pd.read_parquet(BUNDLE / "test_predictions_FINAL_weekly.parquet")

    def get_json(self, route, **params):
        response = self.client.get(route, params=params)
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.json()

    def test_model_reports_locked_metrics_for_entire_test_set(self):
        self.assertEqual(self.get_json("/api/health")["status"], "ok")
        info = self.get_json("/api/model")
        self.assertEqual(sorted(info["seeds"]), [7, 42, 99, 123, 2026])
        self.assertEqual(info["features"], 159)
        self.assertEqual(info["grid_km"], 160)
        self.assertAlmostEqual(info["threshold"], 0.4776058428381623)
        self.assertAlmostEqual(info["watch_band"][0], 0.2996745936964692)
        self.assertAlmostEqual(info["watch_band"][1], 0.6555370919798554)
        metrics = info["metrics"]
        self.assertEqual(metrics["rows"], 868585)
        self.assertAlmostEqual(metrics["accuracy"], 0.8470443307)
        self.assertAlmostEqual(metrics["ap"], 0.8630889857)
        self.assertAlmostEqual(metrics["firm_accuracy"], 0.9098784934)
        self.assertAlmostEqual(metrics["coverage"], 695106 / 868585)
        self.assertEqual([metrics[k] for k in ("tp", "fp", "tn", "fn")],
                         [222790, 61839, 512940, 71016])
        self.assertEqual(sum(row["rows"] for row in info["years"]), metrics["rows"])

    def test_map_runs_networks_on_request(self):
        # Verify that the endpoint executes five separate two-output ANN heads.
        # A static replay could satisfy all of the numerical checks below.
        heads = set()

        def observe(module, args, result):
            if isinstance(module, torch.nn.Linear) and module.out_features == 2:
                heads.add(id(module))

        hook = torch.nn.modules.module.register_module_forward_hook(observe)
        try:
            self.get_json("/api/map", date="2024-07-17")
        finally:
            hook.remove()
        self.assertEqual(len(heads), 5)

    def test_map_matches_locked_probabilities_tiers_and_outcomes(self):
        info = self.get_json("/api/model")
        for day in (info["start"], "2024-07-15", info["end"]):
            with self.subTest(date=day):
                response = self.get_json("/api/map", date=day)
                start = date.fromisoformat(day)
                self.assertEqual(response["date"], day)
                self.assertEqual(response["input_end"], (start - timedelta(days=7)).isoformat())
                self.assertEqual(response["window_end"], (start + timedelta(days=6)).isoformat())
                expected = self.reference[self.reference.date.eq(day)].set_index("cell_id")
                self.assertCountEqual([row["id"] for row in response["cells"]], expected.index)
                for row in response["cells"]:
                    source = expected.loc[row["id"]]
                    self.assertEqual(row["state"], source.state)
                    self.assertTrue(-90 <= row["lat"] <= 90 and -180 <= row["lon"] <= 180)
                    self.assertEqual(row["actual"], source.target)
                    self.assertAlmostEqual(row["prob"], source.prob, delta=1e-6)
                    tier = ("HIGH" if source.prob >= 0.6555370919798554 else
                            "LOW" if source.prob < 0.2996745936964692 else "WATCH")
                    self.assertEqual(row["tier"], tier)

    def test_detail_includes_lagged_weather_and_chronological_history(self):
        cell = "AZ_-10_10"
        result = self.get_json("/api/cell/" + cell, date="2024-07-15")
        self.assertAlmostEqual(result["prob"], 0.9464916587, delta=1e-6)
        self.assertEqual(result["tier"], "HIGH")
        self.assertEqual(result["actual"], 1)
        self.assertEqual(result["input_end"], "2024-07-08")
        self.assertEqual(result["window_end"], "2024-07-21")
        for field, value in {"temp_c": 39.28, "humidity_pct": 9.34,
                             "wind_ms": 4.13, "precip_mm": 0.0}.items():
            self.assertAlmostEqual(result["weather"][field], value, delta=0.01)
        reference = self.reference[self.reference.cell_id.eq(cell)].set_index("date")
        history = result["history"]
        self.assertEqual([row["date"] for row in history],
                         list(pd.date_range(end="2024-07-15", periods=30).strftime("%Y-%m-%d")))
        for row in history:
            self.assertAlmostEqual(row["prob"], reference.at[pd.Timestamp(row["date"]), "prob"],
                                   delta=1e-6)

    def test_first_selectable_date_uses_only_available_context(self):
        start = self.get_json("/api/model")["start"]
        record = self.get_json("/api/cell/AZ_-10_10", date=start)
        available = self.reference[self.reference.cell_id.eq("AZ_-10_10") &
                                   self.reference.date.le(pd.Timestamp(start))]
        expected = available.date.sort_values().tail(30).dt.strftime("%Y-%m-%d")
        self.assertEqual([r["date"] for r in record["history"]], list(expected))

    def test_missing_cells_and_invalid_dates_fail_explicitly(self):
        info = self.get_json("/api/model")
        early = date.fromisoformat(info["start"]) - timedelta(days=1)
        late = date.fromisoformat(info["end"]) + timedelta(days=1)
        for route in ("/api/map", "/api/cell/AZ_-10_10"):
            for value in (early, late, "2024-02-30", "future", ""):
                with self.subTest(route=route, date=value):
                    self.assertEqual(self.client.get(route, params={"date": value}).status_code, 422)
        for cell in ("CA_999_999", "DE_10_11"):
            response = self.client.get("/api/cell/" + cell, params={"date": "2024-07-15"})
            self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()

