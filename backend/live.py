"""On-demand near-real-time forecasts using the original frozen weekly network."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from functools import lru_cache
from threading import Lock
import logging

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Request, Response

from .live_sources import CORE, ROOT, Unavailable, weather, incidents, drought

router = APIRouter(prefix="/api/live")
log = logging.getLogger(__name__)
gate = Lock()
cache = {}
TTL = timedelta(hours=3)


@lru_cache(maxsize=1)
def geography():
    grid = pd.read_parquet(ROOT / "live/grid.parquet").set_index("cell_id", verify_integrity=True)
    priors = pd.read_parquet(ROOT / "live/priors.parquet").set_index(
        ["cell_id","day_bin"], verify_integrity=True).frequency
    return grid, priors


def meteorology(df):
    df = df.copy()
    def pressure(temp):
        return .6108 * np.exp(17.27*temp/(temp+237.3))
    df["VPD_kPa_approx"] = np.maximum(0, pressure(df.T2M) - pressure(df.T2MDEW))
    delta = df.T2M_MAX - df.T2M_MIN
    df["temperature_range_C"] = delta.where(delta >= 0)
    values = {"power_observed_days30": int(df.notna().all(axis=1).sum())}
    for name, series in df.items():
        key = name if name in CORE else "power_" + name
        values[key+"_lag7"] = series.iloc[-1]
        for n in (7,30):
            values[f"{key}_mean{n}"] = series.tail(n).mean(skipna=False)
    return values


def compose(cell, priors, start, daily, dry, fires, columns):
    values = {k: v for k,v in cell.items() if k.startswith(("lc_", "terrain_", "raster_"))}
    angle = 2 * np.pi * start.timetuple().tm_yday / 365.25
    normal = start.replace(year=2001, day=28 if (start.month,start.day)==(2,29) else start.day)
    freq = float(priors.loc[(cell.name, normal.timetuple().tm_yday-1)])
    p = np.clip(freq, .0001, .9999)
    values.update(latitude=cell.latitude, longitude=cell.longitude, log_area=np.log1p(cell.area_km2),
                  doy_sin=np.sin(angle), doy_cos=np.cos(angle),
                  clim_freq=freq, clim_logit=np.log(p/(1-p)),
                  near_july4=int(start.month==7 and start.day<=8),
                  near_newyear=int((start.month,start.day) >= (12,29) or (start.month,start.day) <= (1,2)))
    values.update({f"weekday{i}": int(i==start.weekday()) for i in range(7)})
    values.update(meteorology(daily))
    values.update(dry)
    values.update(fires)
    values["own30_anomaly"] = np.expm1(values["fires_prior30"]) - 30*freq
    # Preserve the trained unavailable-source convention. No substitution of old dates.
    values.update({key:np.nan for key in columns if key.startswith("daymet_")})
    values.update(daymet_source_unavailable=1, daymet_observed_days30=0)
    if set(values) != set(columns):
        raise ValueError(f"Feature mismatch {set(values)^set(columns)}")
    frame = pd.DataFrame([values], columns=columns, dtype=np.float32)
    if np.isinf(frame.to_numpy()).any():
        raise Unavailable("Non-finite environment data.")
    frame["cell_id"], frame["state"] = cell.name, cell.state
    return frame


def compute(archive, cell, now):
    grid, priors = geography()
    cutoff, daily, solar_count = weather(cell, now.date())
    start = cutoff + timedelta(days=7)
    with ThreadPoolExecutor(max_workers=2) as pool:
        dry_job = pool.submit(drought, cell, cutoff)
        fire_job = pool.submit(incidents, cell, cutoff, grid)
        valid, dry = dry_job.result()
        counts, fires = fire_job.result()
    frame = compose(cell, priors, start, daily, dry, fires, archive.model.columns)
    missing = frame.columns[frame.isna().any()].tolist()
    if len(missing)>36 or frame.power_observed_days30.iloc[0] < 20:
        raise Unavailable("Too few complete weather inputs. Forecast withheld.")
    with archive.compute:
        score = float(archive.model.predict(frame)[0])
    last = daily.iloc[-1]
    return {
        "id": cell.name, "state": cell.state, "experimental": True,
        "requested_utc": now.isoformat(),
        "expires_utc": min(now+TTL, (now+timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0)).isoformat(),
        "input_end": cutoff.isoformat(), "date": start.isoformat(),
        "window_end": (start+timedelta(days=6)).isoformat(),
        "prob": score, "tier": archive.model.tier(score), "missing": missing,
        "features": len(archive.model.columns), "solar_proxy_days": solar_count,
        "drought_date": valid.isoformat(), "drought_fraction": dry["usdm_d1plus_fraction"],
        "incidents_30": counts[30], "source": "NASA POWER / USDM / NIFC WFIGS",
        "weather": dict(temp_c=last.T2M_MAX, humidity_pct=last.RH2M,
                        precip_mm=last.PRECTOTCORR, wind_ms=last.WS10M),
        "limitations": ["Daymet unavailable. Training medians and missing indicators used.",
                        "WFIGS reports are a proxy for historical fire records.",
                        "Live accuracy unknown. Research only."]}


@router.get("/grid")
def live_grid():
    grid, _ = geography()
    return [{"id": row.Index, "state": row.state, "lat": row.latitude, "lon": row.longitude}
            for row in grid.itertuples()]


@router.get("/cell/{cell_id}")
def live_cell(cell_id: str, request: Request, response: Response):
    """Run on the latest complete weather day. Never fall back to historical results."""
    grid, _ = geography()
    if cell_id not in grid.index:
        raise HTTPException(404, "Unknown grid cell.")
    response.headers["Cache-Control"] = "no-store"
    if not gate.acquire(timeout=3):
        raise HTTPException(503, "Another live request is running. Retry shortly.")
    try:
        now = datetime.now(timezone.utc)
        entry = cache.get(cell_id)
        if entry and entry[0].date() == now.date() and timedelta(0) <= now-entry[0] < TTL:
            return {**entry[1], "cached": True}
        result = compute(request.app.state.archive, grid.loc[cell_id], now)
        cache[cell_id] = (now, result)
        return {**result, "cached": False}
    except Unavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        log.exception("Live inference failed for %s", cell_id)
        raise HTTPException(503, "Live inputs could not be validated. Forecast withheld.") from exc
    finally:
        gate.release()
