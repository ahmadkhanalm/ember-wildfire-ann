"""Offline controls for temporal alignment, missing data and actual live-route inference."""
from datetime import date, datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch, Mock
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend import live, live_sources as src
from backend.main import app


def power(today, delay):
    dates = pd.date_range(end=today-timedelta(days=delay), periods=30)
    params = {key:dict.fromkeys(dates.strftime("%Y%m%d"), 1.) for key in src.UNITS}
    params["PS"] = dict.fromkeys(params["PS"], 95.)
    return {"header":{"time_standard":"UTC"}, "geometry":{"coordinates":[-119.503,34.517]},
            "parameters":{k:{"units":u} for k,u in src.UNITS.items()},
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
        payload["properties"]["parameter"]["T2M_MIN"] = temps.copy()
        payload["properties"]["parameter"]["T2M"] = temps.copy()
        with patch.object(src,"fetch",return_value=Mock(json=lambda:payload)):
            cutoff,df,used = src.weather(self.cell,today)
        self.assertEqual(cutoff,date(2026,12,16))
        self.assertEqual(used,0)
        out = live.meteorology(df)
        self.assertEqual(out["T2M_MAX_mean7"],26)
        self.assertEqual(out["T2M_MAX_lag7"],29)
        self.assertEqual(out["T2M_MAX_mean30"],14.5)

    def test_wrong_point_and_impossible_observations(self):
        today = date(2026, 12, 18)
        for key, value in [("location", [0,0]), ("PS", 1013), ("T2M_MIN", 4),
                           ("T2MDEW", -190), ("WS10M", 200), (src.SUN, -15),
                           ("T2M", -999), ("T2M_MAX", float("inf"))]:
            payload = power(today, 2)
            if key == "location":
                payload["geometry"]["coordinates"] = value
            else:
                payload["properties"]["parameter"][key]["20261201"] = value
            with self.subTest(key=key), patch.object(src, "fetch", return_value=Mock(json=lambda:payload)):
                with self.assertRaises(src.Unavailable):
                    src.weather(self.cell, today)

    def test_timeout_and_new_area_while_a_request_is_stalled(self):
        started, unblock = Event(), Event()
        def stalled(archive, cell, now, job):
            if cell.name == self.cell.name:
                started.set()
                unblock.wait(3)
                return {"id":cell.name}
            raise src.Unavailable("Second request reached the provider.")
        path = "/api/live/cell/" + self.cell.name
        with patch.object(live, "compute", side_effect=stalled), patch.object(live, "TIME_LIMIT", .6), \
             ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.client.get, path)
            try:
                self.assertTrue(started.wait(2))
                status = self.client.get("/api/live/status/"+self.cell.name).json()
                self.assertTrue(status["running"])
                second = self.client.get("/api/live/cell/NM_-5_8")
                self.assertIn("Second request", second.json()["detail"])
                self.assertEqual(first.result(2).status_code, 504)
                self.assertFalse(self.client.get("/api/live/status/"+self.cell.name).json()["running"])
            finally:
                unblock.set()
        self.assertNotIn(self.cell.name, live.cache)

    def test_solar_fallback_across_providers_and_missing_day(self):
        today = date(2026, 12, 18)
        payload = power(today, 2)
        sunlight = payload["properties"]["parameter"][src.SUN]
        sunlight["20261208"] = -999
        days = pd.to_datetime(list(sunlight)).strftime("%Y-%m-%d")
        field = "shortwave_radiation_sum"
        for units in ("MJ/m²", "W/m²"):
            data = {"latitude":34.5, "longitude":-119.5, "utc_offset_seconds":0,
                    "daily_units":{field:units}, "daily":{"time":days, field:[11.5]*30}}
            with patch.object(src, "fetch", side_effect=[
                    Mock(json=lambda:payload), src.Unavailable("offline"), Mock(json=lambda:data)]):
                if units != "MJ/m²":
                    with self.assertRaisesRegex(src.Unavailable, "solar"):
                        src.weather(self.cell, today)
                    continue
                _, df, used = src.weather(self.cell, today)
                self.assertEqual(used, 1)
                self.assertEqual(df.attrs["ecmwf_ifs"], 1)
                self.assertEqual(df.loc["2026-12-08",src.SUN], 11.5)
                self.assertEqual(df.loc["2026-12-09",src.SUN], 1)

    def test_incident_pages_must_be_complete_and_unique(self):
        with patch.object(src.httpx, "Client") as client:
            get = client.return_value.__enter__.return_value.get
            get.return_value.json.side_effect = [{"count":2}, {"features":[{"attributes":{"OBJECTID":1}}]}]
            with self.assertRaisesRegex(src.Unavailable, "Incomplete"):
                src.incident_pages("sample")
        with patch.object(src,"incident_pages",return_value=[{"OBJECTID":1}]*2):
            with self.assertRaisesRegex(src.Unavailable, "changed"):
                src.incidents(self.cell, date(2026,12,17), self.grid)

    def test_concurrent_requests_for_one_area_share_work(self):
        started, unblock = Event(), Event()
        def stalled(archive, cell, now, job):
            started.set()
            unblock.wait(3)
            return {"id":cell.name}
        path = "/api/live/cell/" + self.cell.name
        with patch.object(live, "compute", side_effect=stalled) as compute, ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.client.get, path)
            try:
                self.assertTrue(started.wait(2))
                second = pool.submit(self.client.get, path)
                for _ in range(100):
                    if live.active[self.cell.name].clients == 2:
                        break
                    unblock.wait(.01)
                self.assertEqual(live.active[self.cell.name].clients, 2)
            finally:
                unblock.set()
            for call in (first,second):
                self.assertEqual(call.result(2).json()["id"],self.cell.name)
            self.assertEqual(compute.call_count,1)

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
             patch.object(live,"snow",return_value=pd.Series(0.,index=weather[1].index)), \
             patch.object(live,"drought",return_value=(cutoff-timedelta(days=8),dry)), \
             patch.object(live,"incidents",return_value=src.fire_features(ages,ages,ages)), \
             patch.object(model,"predict",wraps=model.predict) as predict, \
             patch.object(app.state.archive,"run",side_effect=AssertionError("archive called")):
            r = self.client.get("/api/live/cell/CA_-14_9").raise_for_status().json()
            self.assertEqual(r["date"],str(cutoff+timedelta(days=7)))
            self.assertEqual(r["window_end"],str(cutoff+timedelta(days=13)))
            self.assertNotIn("actual",r)
            self.assertEqual(r["missing"],[])
            self.assertEqual(len(r["inputs"]),159)
            self.assertEqual(len(r["proxy_features"]),27)
            self.assertEqual(r["snow_days"],30)
            self.assertEqual(r["tier"],model.tier(r["prob"]))
            with live.gate:  # A slow network call must not block existing scores.
                second = self.client.get("/api/live/cell/CA_-14_9").json()
            self.assertTrue(second["cached"])
            self.assertEqual(second["prob"],r["prob"])
            self.assertEqual(predict.call_count,1)
            self.assertEqual(source.call_count,1)
            frame = predict.call_args.args[0]
            self.assertEqual(list(frame.columns),model.columns+["cell_id","state"])
            self.assertEqual(frame["weekday"+str((cutoff+timedelta(days=7)).weekday())].iloc[0],1)
            payload=dict(source="live",date=r["date"],snapshot=r["requested_utc"])
            path="/api/manual/CA_-14_9"
            manual = self.client.post(path,json=payload).raise_for_status().json()
            self.assertAlmostEqual(manual["baseline"],r["prob"],places=6)
            self.assertEqual(self.client.post(path,json={**payload,"snapshot":"old"}).status_code,409)
            self.client.get("/api/live/cell/CA_-14_9?refresh=true").raise_for_status()
            self.assertEqual(source.call_count,2)
        live.cache.clear()

    def test_manual_offline_and_validation(self):
        path="/api/manual/CA_-14_9"
        data=dict(source="archive",date="2024-07-15")
        with patch.object(live,"weather",side_effect=AssertionError("network call")):
            first=self.client.post(path,json=data).raise_for_status().json()
            self.assertAlmostEqual(first["prob"],.857017,places=5)
            self.assertEqual(first["baseline"],first["prob"])
            original=first["original"]
            data["conditions"]={**original,"humidity_pct":10,"wind_ms":24}
            result=self.client.post(path,json=data).raise_for_status().json()
            self.assertNotEqual(result["baseline"],result["prob"])
            self.assertEqual(set(result["changed"]),{"humidity_pct","wind_ms"})
            for bad in ({"wind_ms":-1},{"humidity_pct":105},{"min_c":55},{"prob":1}):
                data["conditions"]={**original,**bad}
                self.assertEqual(self.client.post(path,json=data).status_code,422)
            data["conditions"]=original
            self.assertEqual(self.client.post(path,json=data).json()["prob"],first["prob"])

    def test_snow_unit_and_missing_day(self):
        from backend.weather_proxy import SWE, snow_daily, equivalents
        dates=pd.date_range("2026-10-01",periods=30)
        hours=pd.date_range(dates[0],periods=720,freq="h")
        values=[4.]*720
        values[1]=None
        payload={"hourly_units":{SWE:"mm"},"utc_offset_seconds":0,
                 "hourly":{"time":hours.astype(str).tolist(), SWE:values}}
        series=snow_daily(payload,dates)
        self.assertTrue(np.isnan(series.iloc[0]))
        daily=pd.DataFrame(1.,index=dates,columns=list(src.UNITS)).assign(swe=series)
        fields=equivalents(daily,35.)
        self.assertEqual(fields["daymet_swe_lag7"],4)
        self.assertEqual(fields["daymet_swe_mean7"],4)
        self.assertTrue(np.isnan(fields["daymet_swe_mean30"]))
        self.assertEqual(fields["daymet_observed_days30"],29)
        self.assertAlmostEqual(fields["daymet_srad_lag7"]*fields["daymet_dayl_lag7"],1e6)
        payload["hourly_units"][SWE]="m"
        with self.assertRaises(ValueError):
            snow_daily(payload,dates)
