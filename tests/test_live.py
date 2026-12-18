"""Offline controls for temporal alignment, missing data and actual live-route inference."""
from datetime import date, datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch, Mock

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend import live, live_sources as src
from backend.main import app


def power(today, delay):
    dates = pd.date_range(end=today-timedelta(days=delay), periods=30)
    params = {key:dict.fromkeys(dates.strftime("%Y%m%d"), 1.) for key in src.UNITS}
    return {"header":{"time_standard":"UTC"}, "parameters":{k:{"units":u} for k,u in src.UNITS.items()},
            "properties":{"parameter":params}}


class LiveTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(app))
        cls.grid, cls.priors = live.geography()
        cls.cell = cls.grid.loc["CA_-14_9"]

    def setUp(self):
        live.cache.clear()

    def test_weather_rejects_stale_gap_and_wrong_units(self):
        today = date(2026, 12, 18)
        for key in ("stale","gap","units"):
            payload = power(today, 7 if key=="stale" else 2)
            if key=="gap":
                payload["properties"]["parameter"]["WS10M"]["20261205"] = -999
            if key=="units":
                payload["parameters"]["T2M_MAX"]["units"] = "F"
            with self.subTest(key=key), patch.object(src,"fetch",return_value=Mock(json=lambda:payload)):
                with self.assertRaises(src.Unavailable):
                    src.weather(self.cell,today)

    def test_feature_windows(self):
        today = date(2026, 12, 18)
        payload = power(today, 2)
        temps = payload["properties"]["parameter"]["T2M_MAX"]
        temps.update(dict(zip(temps,range(30))))
        with patch.object(src,"fetch",return_value=Mock(json=lambda:payload)):
            cutoff,df,used = src.weather(self.cell,today)
        self.assertEqual(cutoff,date(2026,12,16))
        self.assertEqual(used,0)
        out = live.meteorology(df)
        self.assertEqual(out["T2M_MAX_mean7"],26)
        self.assertEqual(out["T2M_MAX_lag7"],29)
        self.assertEqual(out["T2M_MAX_mean30"],14.5)

    def test_history_boundaries(self):
        ages = pd.Series([0,2,3,6,7,29,30,89,90,342,343,373,374])
        counts,values = src.fire_features(ages,ages,ages)
        self.assertEqual(counts,{3:2,7:4,30:6,90:8,365:11})
        self.assertAlmostEqual(values["own_lastyear_season"],np.log1p(2))
        self.assertAlmostEqual(values["own_days_since_fire"],np.log1p(7))
        self.assertAlmostEqual(values["nb2_prior30"],np.log1p(6))

    def test_live_grid_and_no_replay_fallback(self):
        self.assertEqual(len(self.client.get("/api/live/grid").json()),805)
        self.assertEqual(self.client.get("/api/live/cell/invalid").status_code,404)
        with patch.object(live,"weather",side_effect=src.Unavailable("offline")):
            r = self.client.get("/api/live/cell/CA_-14_9")
            self.assertEqual(r.status_code,503)
            self.assertNotIn("prob",r.json())

    def test_full_schema_and_prediction_without_archive_scores(self):
        today = datetime.now(timezone.utc).date()
        cutoff = today-timedelta(days=2)
        with patch.object(src,"fetch",return_value=Mock(json=lambda:power(today,2))):
            weather = src.weather(self.cell,today)
        model = app.state.archive.model
        dry = {k:0. for k in model.columns if k.startswith("usdm_")}
        dry.update(usdm_age_days=15,usdm_none_fraction=1.)
        ages = pd.Series([1,50])
        with patch.object(live,"weather",return_value=weather) as source, \
             patch.object(live,"drought",return_value=(cutoff-timedelta(days=8),dry)), \
             patch.object(live,"incidents",return_value=src.fire_features(ages,ages,ages)), \
             patch.object(model,"predict",wraps=model.predict) as predict, \
             patch.object(app.state.archive,"run",side_effect=AssertionError("archive called")):
            r = self.client.get("/api/live/cell/CA_-14_9").raise_for_status().json()
            self.assertEqual(r["date"],str(cutoff+timedelta(days=7)))
            self.assertEqual(r["window_end"],str(cutoff+timedelta(days=13)))
            self.assertNotIn("actual",r)
            self.assertEqual(len(r["missing"]),27)
            self.assertTrue(all(k.startswith("daymet_") for k in r["missing"]))
            self.assertEqual(r["tier"],model.tier(r["prob"]))
            second = self.client.get("/api/live/cell/CA_-14_9").json()
            self.assertTrue(second["cached"])
            self.assertEqual(second["prob"],r["prob"])
            self.assertEqual(predict.call_count,1)
            self.assertEqual(source.call_count,1)
            frame = predict.call_args.args[0]
            self.assertEqual(list(frame.columns),model.columns+["cell_id","state"])
            self.assertEqual(frame["weekday"+str((cutoff+timedelta(days=7)).weekday())].iloc[0],1)
        live.cache.clear()
