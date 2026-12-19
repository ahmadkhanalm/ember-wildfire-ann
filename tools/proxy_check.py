"""Paired sensitivity study with archived POWER, never used to fit model parameters."""
from pathlib import Path
import numpy as np
import pandas as pd
import torch

from backend.inference import Ensemble
from backend.weather_proxy import daily_fields

def run(bundle):
    torch.set_num_threads(4)
    model = Ensemble(bundle)
    source = pd.read_parquet(bundle/"features_v2.parquet")
    keep = ["date","cell_id"]
    ref = pd.read_parquet(bundle/"test_predictions_FINAL_weekly.parquet")[keep+["prob","target"]]
    source = source.drop(columns=["target"]).merge(ref, on=keep, validate="1:1").sort_values(["cell_id","date"]).reset_index(drop=True)
    base = ["T2M_MAX","PRECTOTCORR","power_T2M_MIN","power_T2MDEW","power_ALLSKY_SFC_SW_DWN"]
    data = source[[key+"_lag7" for key in base]].copy()
    data.columns = [key.removeprefix("power_") for key in base]
    proxy = daily_fields(data, source.latitude, source.date-pd.Timedelta(days=7))
    cols = [k for k in model.columns if k.startswith("daymet_")]
    # Require a complete 30-day series for the alternative weather inputs.
    valid = (source.date-source.groupby("cell_id").date.shift(29)).dt.days.eq(29)
    valid &= data.notna().all(axis=1).rolling(30).sum().eq(30)
    grouped = proxy.groupby(source.cell_id, sort=False)
    moments = {n:grouped.rolling(n).mean().droplevel(0).sort_index() for n in (7,30)}
    frame = source.loc[valid].copy()
    swe = [k for k in cols if k.startswith("daymet_swe_")]
    original_snow = frame[swe+["daymet_observed_days30","daymet_source_unavailable"]].copy()
    print(len(frame),"eligible of",len(source))
    def report(name, scores):
        actual = frame.target.values
        yes = scores>=model.threshold
        print(name, "accuracy, recall, precision, Brier",
              np.mean(yes==actual), actual[yes].sum()/actual.sum(), actual[yes].mean(),
              np.mean((scores-actual)**2),flush=True)
    def score():
        return np.concatenate([model.predict(frame.iloc[i:i+16384]) for i in range(0,len(frame),16384)])
    report("Original archive",frame.prob.to_numpy())
    frame[cols] = np.nan
    frame["daymet_source_unavailable"]=1
    frame["daymet_observed_days30"]=0
    report("All missing",score())
    for k in proxy:
        frame["daymet_"+k+"_lag7"]=proxy.loc[valid,k]
        for n in (7,30):
            frame[f"daymet_{k}_mean{n}"]=moments[n].loc[valid,k]
    frame["daymet_source_unavailable"]=0
    report("24 replacements, no snow",score())
    frame[original_snow.columns]=original_snow
    report("24 replacements, archived snow and completeness flags",score())

if __name__=="__main__":
    run(Path("data/full"))
