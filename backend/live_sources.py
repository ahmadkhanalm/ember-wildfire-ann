"""External inputs for experimental, on-demand forecasts. No archived score lookup."""
from datetime import date, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pandas as pd
from pyproj import CRS, Transformer
import shapefile
import shapely
from shapely.geometry import shape
from .weather_proxy import SWE, snow_daily

ROOT = Path(__file__).resolve().parents[1] / "data"
CACHE = ROOT / "cache"
POWER = "https://power.larc.nasa.gov/api/temporal/daily/point"
SOLAR = "https://api.open-meteo.com/v1/forecast"
FIRE = ("https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/"
        "WFIGS_Incident_Locations/FeatureServer/0/query")
DROUGHT = "https://droughtmonitor.unl.edu/data/shapefiles_m/USDM_{}_M.zip"
CORE = ["T2M_MAX", "RH2M", "PRECTOTCORR", "WS10M"]
SUN = "ALLSKY_SFC_SW_DWN"
UNITS = dict(T2M_MAX="C", RH2M="%", PRECTOTCORR="mm/day", WS10M="m/s",
             T2M="C", T2M_MIN="C", T2MDEW="C", GWETROOT="1", GWETTOP="1",
             ALLSKY_SFC_SW_DWN="MJ/m^2/day", PS="kPa")


class Unavailable(RuntimeError):
    pass


def fetch(url, **params):
    for attempt in range(2):
        try:
            r = httpx.get(url, params=params, timeout=httpx.Timeout(35, connect=10),
                          follow_redirects=True, headers={"User-Agent":"EmberUniversityProject/1.0"})
            r.raise_for_status()
            return r
        except httpx.HTTPError as exc:
            if attempt or (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500):
                raise Unavailable(f"{httpx.URL(url).host} did not return usable data. Try again later.") from exc
            time.sleep(1)


def snow(cell, dates):
    try:
        response = fetch(SOLAR, latitude=round(cell.latitude, 5), longitude=round(cell.longitude, 5),
                         hourly=SWE, models="ecmwf_ifs", past_days=40, forecast_days=1, timezone="UTC")
        return snow_daily(response.json(), dates)
    except (Unavailable, ValueError, KeyError, TypeError):
        return pd.Series(np.nan, index=dates)


def weather(cell, today):
    location = dict(latitude=round(cell.latitude, 5), longitude=round(cell.longitude, 5))
    raw = fetch(POWER, **location, parameters=",".join(UNITS), community="AG",
                start=(today-timedelta(days=40)).strftime("%Y%m%d"),
                end=(today-timedelta(days=1)).strftime("%Y%m%d"),
                format="JSON", **{"time-standard": "UTC"}).json()
    if raw["header"]["time_standard"] != "UTC" or any(
            raw["parameters"][name]["units"] != u for name, u in UNITS.items()):
        raise Unavailable("NASA POWER time standard or units changed.")
    df = pd.DataFrame(raw["properties"]["parameter"])[list(UNITS)].astype(float)
    df.index = pd.to_datetime(df.index, format="%Y%m%d")
    df = df.replace([-999, -9999, np.inf, -np.inf], np.nan)
    days = df.dropna(subset=CORE).index
    if days.empty:
        raise Unavailable("No complete NASA POWER weather day.")
    cutoff = days.max().date()
    if not 1 <= (today-cutoff).days <= 6:
        raise Unavailable("Weather data is too old to produce a future seven-day window.")
    df = df.reindex(pd.date_range(end=cutoff, periods=30))
    if (df[CORE].isna().any().any() or not df.RH2M.between(0, 100).all()
            or not df.T2M_MAX.between(-90, 65).all() or (df[CORE[2:]] < 0).any().any()
            or any(not df[col].dropna().between(0, 1).all() for col in ("GWETROOT", "GWETTOP"))):
        raise Unavailable("The required 30-day NASA POWER weather series is incomplete or invalid.")
    solar_count = 0
    if df[SUN].isna().any():
        try:
            alt = fetch(SOLAR, **location, daily="shortwave_radiation_sum", timezone="UTC",
                        past_days=40, forecast_days=1).json()
            if alt["daily_units"]["shortwave_radiation_sum"] == "MJ/m²" and alt["utc_offset_seconds"] == 0:
                solar = pd.Series(alt["daily"]["shortwave_radiation_sum"],
                                  index=pd.to_datetime(alt["daily"]["time"]), dtype=float).reindex(df.index)
                use = df[SUN].isna() & solar.between(0, 60)
                solar_count = int(use.sum())
                df.loc[use, SUN] = solar[use]
        except (Unavailable, ValueError, KeyError, TypeError):
            pass  # Unavailable solar values remain missing and are reported.
    return cutoff, df, solar_count


@lru_cache(maxsize=8)
def drought_map(day):
    """Classify the original 20 km footprint samples in each dated USDM map."""
    tag = day.strftime("%Y%m%d")
    path = CACHE / f"usdm-{tag}.parquet"
    if path.is_file():
        return pd.read_parquet(path)
    raw = fetch(DROUGHT.format(tag)).content
    points = pd.read_parquet(ROOT / "live/samples.parquet")
    lon = np.where(points.longitude > 0, points.longitude - 360, points.longitude)
    classes = np.full(len(points), -1)
    with ZipFile(BytesIO(raw)) as z:
        stem = next((s[:-4] for s in z.namelist() if s.endswith(".shp") and tag in s), None)
        if not stem or sum(f.file_size for f in z.infolist()) > 100_000_000:
            raise Unavailable("Unexpected drought map archive.")
        crs = CRS.from_wkt(z.read(stem+".prj").decode())
        conv = Transformer.from_crs(crs, 4326, always_xy=True)
        records = shapefile.Reader(**{s: BytesIO(z.read(stem+"."+s)) for s in ["shp","shx","dbf"]})
        if not len(records):
            raise Unavailable("Empty drought map.")
        for item in records.iterShapeRecords():
            dm = int(item.record["DM"])
            if dm not in range(5):
                raise Unavailable("Invalid USDM severity.")
            geom = shape(item.shape.__geo_interface__)
            geom = shapely.transform(geom, conv.transform, interleaved=False)
            geom = shapely.transform(geom, lambda xy: np.column_stack(
                (np.where(xy[:,0]>0, xy[:,0]-360, xy[:,0]), xy[:,1])))
            geom = shapely.make_valid(geom)
            shapely.prepare(geom)
            mask = shapely.intersects_xy(geom, lon, points.latitude.to_numpy())
            classes[mask] = np.maximum(classes[mask], dm)
    values = pd.DataFrame({f"usdm_d{i}_fraction": classes == i for i in range(5)})
    values["usdm_none_fraction"] = classes < 0
    values["usdm_mean_severity"] = classes + 1
    for i in [1, 2, 3]:
        values[f"usdm_d{i}plus_fraction"] = classes >= i
    result = values.groupby(points.cell_id).mean()
    CACHE.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    result.to_parquet(tmp)
    tmp.replace(path)
    return result


def drought(cell, cutoff):
    # Tuesday map valid at least 7 days before input cutoff, as in merge_enrichment.py.
    valid = cutoff - timedelta(days=7+(cutoff.weekday()-1)%7)
    current = drought_map(valid).loc[cell.name].to_dict()
    past = drought_map(valid-timedelta(days=28)).loc[cell.name]
    current["usdm_severity_change4weeks"] = current["usdm_mean_severity"] - past.usdm_mean_severity
    current["usdm_age_days"] = (cutoff-valid).days + 7
    return valid, current


def incident_pages(where):
    # Large ArcGIS pages can time out mid-transfer. Use small deterministic
    # pages and check the final count rather than accepting a partial history.
    common = dict(f="json", where=where, returnGeometry="false")
    with httpx.Client(timeout=httpx.Timeout(12, connect=6), follow_redirects=True) as client:
        def query(**params):
            for attempt in range(3):
                try:
                    r = client.get(FIRE, params={**common, **params})
                    r.raise_for_status()
                    data = r.json()
                    if "error" in data:
                        raise ValueError("ArcGIS error")
                    return data
                except (httpx.HTTPError, ValueError) as exc:
                    if attempt == 2:
                        raise Unavailable("NIFC fire reports are unavailable. Retry or use Manual with archived inputs.") from exc
                    time.sleep(.5*(attempt+1))

        size = 500
        def page(offset):
            data = query(outFields="OBJECTID,FireDiscoveryDateTime,InitialLatitude,InitialLongitude,POOState,IrwinID",
                         resultRecordCount=size, resultOffset=offset, orderByFields="OBJECTID")
            return [f["attributes"] for f in data["features"]]

        count = query(returnCountOnly="true")["count"]
        if not 0 < count <= 60000:
            raise Unavailable("Cannot verify regional incident coverage.")
        with ThreadPoolExecutor(max_workers=3) as pool:
            records = [row for batch in pool.map(page, range(0,count,size)) for row in batch]
        if len(records) != count:
            raise Unavailable("Incomplete NIFC history. Please retry.")
        return records


def incidents(cell, cutoff, grid):
    """Use WFIGS discoveries as a proxy. Do not substitute empty results for a failed query."""
    crs = {"AK": "EPSG:3338", "HI": "+proj=laea +lat_0=20.5 +lon_0=-157 +datum=WGS84 +units=m +no_defs"}
    projection = crs.get(cell.region, "EPSG:5070")
    x, y = int(cell.grid_x), int(cell.grid_y)
    step = 160000
    low = cutoff - timedelta(days=729)
    where = ("IncidentTypeCategory='WF' AND IsValid=1 "
             f"AND FireDiscoveryDateTime >= DATE '{low}' "
             f"AND FireDiscoveryDateTime < DATE '{cutoff+timedelta(days=1)}'")
    if cell.region in ("AK", "HI"):
        where += f" AND POOState='US-{cell.region}'"
    else:
        west, south, east, north = Transformer.from_crs(projection, 4326, always_xy=True).transform_bounds(
            (x-2)*step, (y-2)*step, (x+3)*step, (y+3)*step, densify_pts=41)
        where += (f" AND InitialLatitude BETWEEN {south-.02:.5f} AND {north+.02:.5f}"
                  f" AND InitialLongitude BETWEEN {west-.02:.5f} AND {east+.02:.5f}")
    records = incident_pages(where)
    events = pd.DataFrame(records)
    if events.OBJECTID.duplicated().any():
        raise Unavailable("NIFC pages changed during retrieval. Retry.")
    events = events.dropna(subset=["InitialLatitude", "InitialLongitude", "FireDiscoveryDateTime", "POOState"])
    events = events[events.IrwinID.isna() | ~events.IrwinID.duplicated()]
    px, py = Transformer.from_crs(4326, projection, always_xy=True).transform(
        events.InitialLongitude.to_numpy(), events.InitialLatitude.to_numpy())
    gx, gy = np.floor(px/step).astype(int), np.floor(py/step).astype(int)
    ids = events.POOState.str[-2:] + "_" + gx.astype(str) + "_" + gy.astype(str)
    days = (pd.Timestamp(cutoff, tz="UTC") - pd.to_datetime(
        events.FireDiscoveryDateTime, unit="ms", utc=True).dt.normalize()).dt.days
    valid = ids.isin(grid.index[grid.region == cell.region]) & days.between(0,729)
    if not valid.any():
        raise Unavailable("No valid NIFC records mapped to this region.")
    distances = np.maximum(abs(gx-x), abs(gy-y))
    own = valid & (ids == cell.name)
    return fire_features(days[own], days[valid & ~own & (distances <= 1)],
                         days[valid & ~own & (distances <= 2)])


def fire_features(own, near, wide):
    counts = {w: int((own < w).sum()) for w in (3,7,30,90,365)}
    values = {f"fires_prior{w}": np.log1p(counts[w]) for w in (7,30,90)}
    values.update(own_prior3=np.log1p(counts[3]), own_prior365=np.log1p(counts[365]),
                  own_days_since_fire=np.log1p(min(730, 7+int(own.min())) if len(own) else 730),
                  history_missing=0)
    for prefix, series in (("own", own), ("nb1",near), ("nb2",wide)):
        values[prefix+"_lastyear_season"] = np.log1p(series.between(343,373).sum())
        if prefix != "own":
            for w in (7,30,365):
                values[f"{prefix}_prior{w}"] = np.log1p((series < w).sum())
    return counts, values
