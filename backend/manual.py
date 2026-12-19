"""Selected-cell counterfactuals. Never mutate the weather cache or saved data."""
from datetime import datetime, timedelta, timezone
import math
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
import numpy as np
import pandas as pd

from .live import cache
from .weather_proxy import pressure

router = APIRouter(prefix="/api/manual")


class Conditions(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    temp_c: float = Field(ge=-90, le=65)
    min_c: float = Field(ge=-95, le=60)
    humidity_pct: float = Field(ge=0, le=100)
    wind_ms: float = Field(ge=0, le=100)
    precip_mm: float = Field(ge=0, le=2000)
    solar_mj: float = Field(ge=0, le=60)


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["archive", "live"]
    date: str
    snapshot: str | None = None
    conditions: Conditions | None = None


KEYS = dict(temp_c="T2M_MAX", min_c="power_T2M_MIN", humidity_pct="RH2M",
            wind_ms="WS10M", precip_mm="PRECTOTCORR", solar_mj="power_ALLSKY_SFC_SW_DWN")


def get_frame(archive, cell_id, scenario):
    """Resolve the baseline on the server so clients cannot supply arbitrary features."""
    if scenario.source == "live":
        entry = cache.get(cell_id)
        if (not entry or entry[1]["requested_utc"] != scenario.snapshot
                or entry[1]["date"] != scenario.date
                or datetime.fromisoformat(entry[1]["expires_utc"]) <= datetime.now(timezone.utc)):
            raise HTTPException(409, "Live inputs expired or changed. Run a new live forecast.")
        row = entry[1]
        frame = pd.DataFrame([row["inputs"]], dtype=np.float32)
        frame["cell_id"], frame["state"] = cell_id, row["state"]
        return frame
    day = archive.parse(scenario.date)
    frame = pd.read_parquet(archive.folder/"features_v2.parquet",
                            columns=[*archive.model.columns, "cell_id", "state"],
                            filters=[("cell_id", "==", cell_id), ("date", "==", pd.Timestamp(day))])
    if len(frame) != 1:
        raise HTTPException(404, "No archived inputs for this cell and date. Choose another date or area.")
    return frame


def adjust(frame, original, proposed):
    """Change one day. Update each finite rolling mean by (new - old) / length."""
    if proposed["min_c"] > proposed["temp_c"]:
        raise HTTPException(422, "Minimum temperature must be at or below maximum.")
    row = frame.iloc[0].to_dict()
    outcome = row.copy()

    def update(key, value):
        before = row[key+"_lag7"]
        if not np.isfinite(before) or not np.isfinite(value):
            return
        outcome[key+"_lag7"] = value
        for n in (7,30):
            field = f"{key}_mean{n}"
            outcome[field] = row[field] + (value-before)/n

    changes = {name: value for name, value in proposed.items() if value != original[name]}
    for name, value in changes.items():
        update(KEYS[name], value)
    # Keep differences between the historical products for unchanged fields.
    for name, key in [("min_c","tmin"), ("temp_c","tmax"), ("precip_mm","prcp"),
                      ("solar_mj","solar_MJ_m2_day")]:
        if name in changes:
            update("daymet_"+key, changes[name])
    if "solar_mj" in changes and row["daymet_dayl_lag7"] > 0:
        update("daymet_srad", proposed["solar_mj"]*1e6/row["daymet_dayl_lag7"])
    if {"min_c","temp_c","humidity_pct"} & changes.keys():
        high, low = proposed["temp_c"], proposed["min_c"]
        shift = ((high-original["temp_c"]) + (low-original["min_c"]))/2
        mean = min(high, max(low, row["power_T2M_lag7"]+shift))
        update("power_T2M", mean)
        update("power_temperature_range_C", high-low)
        vapour = pressure(mean)*max(.001,proposed["humidity_pct"]/100)
        log = math.log(vapour/.6108)
        update("power_T2MDEW", 237.3*log/(17.27-log))
        update("power_VPD_kPa_approx", max(0, pressure(mean)-vapour))
        update("daymet_vp", vapour*1000)
        sat = (pressure(outcome["daymet_tmax_lag7"])+pressure(outcome["daymet_tmin_lag7"]))/2
        update("daymet_VPD_kPa_approx", max(0, sat-vapour))
    return pd.DataFrame([outcome])


@router.post("/{cell_id}")
def simulate(cell_id: str, scenario: Scenario, request: Request):
    archive = request.app.state.archive
    frame = get_frame(archive,cell_id,scenario)
    original = {k:float(frame[v+"_lag7"].iloc[0]) for k,v in KEYS.items()}
    if not all(map(math.isfinite,original.values())):
        raise HTTPException(422, "Incomplete base weather. Choose another input date.")
    proposed = scenario.conditions.model_dump() if scenario.conditions else original
    changed = adjust(frame, original, proposed)
    with archive.compute:
        before, after = map(float, archive.model.predict(pd.concat([frame,changed], ignore_index=True)))
    day = datetime.fromisoformat(scenario.date).date()
    return dict(id=cell_id, date=scenario.date, input_end=str(day-timedelta(days=7)),
                source=scenario.source, manual=True, original=original, conditions=proposed,
                baseline=before, prob=after, tier=archive.model.tier(after),
                changed=[k for k in original if original[k]!=proposed[k]])
