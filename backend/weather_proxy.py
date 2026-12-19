"""Reconstruct Daymet-style quantities from UTC weather. Never presented as Daymet."""
import numpy as np
import pandas as pd

SWE = "snow_depth_water_equivalent"
FIELDS = ["dayl", "prcp", "srad", "swe", "tmax", "tmin", "vp", "VPD_kPa_approx", "solar_MJ_m2_day"]


def pressure(temp):
    return .6108 * np.exp(17.27 * temp / (temp + 237.3))


def snow_daily(body, index):
    """One mm of liquid water equivalent is one kg/m², unlike physical snow depth."""
    if body["utc_offset_seconds"] != 0 or body["hourly_units"][SWE] != "mm":
        raise ValueError("Unexpected ECMWF snow units or time zone")
    hourly = pd.Series(body["hourly"][SWE], index=pd.to_datetime(body["hourly"]["time"]), dtype=float)
    expected = pd.date_range(index[0], periods=len(index)*24, freq="h")
    hourly = hourly.reindex(expected)
    grouped = hourly.where(hourly.between(0, 15000)).resample("D")
    return grouped.mean().where(grouped.count() == 24).reindex(index)


def daily_fields(df, latitude, dates):
    """Daily fields in the units used by the original enrichment_temporal.py."""
    day = pd.DatetimeIndex(dates).dayofyear.to_numpy()
    # FAO solar declination and sunset angle, ideal flat horizon.
    dec = .409 * np.sin(2*np.pi*day/365 - 1.39)
    angle = np.arccos(np.clip(-np.tan(np.radians(latitude))*np.tan(dec), -1, 1))
    daylight = 86400 * angle / np.pi
    high, low = df.T2M_MAX, df.T2M_MIN
    vapour = pressure(df.T2MDEW)
    energy = df.ALLSKY_SFC_SW_DWN
    flux = (energy * 1e6 / np.maximum(daylight, 1)).where(daylight > 0, 0.)
    deficit = np.maximum(0, (pressure(high)+pressure(low))/2 - vapour)
    return pd.DataFrame(dict(dayl=daylight, prcp=df.PRECTOTCORR, srad=flux,
                             swe=df.get("swe", np.nan), tmax=high, tmin=low, vp=vapour*1000,
                             VPD_kPa_approx=deficit, solar_MJ_m2_day=energy), index=df.index)


def equivalents(daily, latitude):
    if len(daily) != 30 or not daily.index.equals(pd.date_range(end=daily.index[-1], periods=30)):
        raise ValueError("Expected 30 contiguous UTC days")
    proxy = daily_fields(daily, latitude, daily.index)
    output = {}
    for key in FIELDS:
        output[f"daymet_{key}_lag7"] = proxy[key].iloc[-1]
        for n in (7,30):
            output[f"daymet_{key}_mean{n}"] = proxy[key].tail(n).mean(skipna=False)
    # These flags describe availability of the replacement channel.
    output["daymet_observed_days30"] = int(proxy.notna().all(axis=1).sum())
    output["daymet_source_unavailable"] = int(proxy.isna().all(axis=1).all())
    return output
