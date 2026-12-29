"""Compare incremental weather and MTA signals against the same Q1 bike-only holdout."""
import argparse
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from src.forecast import FEATURES, features, metrics
from src.forecast_q1 import read_months, build_panel, TRAIN_END, VAL_END, END
from src.fetch_external import WEATHER_FIELDS

WEATHER = [f+"_previous_day1" for f in WEATHER_FIELDS]
MTA = ["mta_lag_336", "mta_lag_337", "mta_mean_24_lag_336"]
CONFIGS = [dict(max_iter=100,max_leaf_nodes=31,learning_rate=.08),
           dict(max_iter=160,max_leaf_nodes=63,learning_rate=.06)]
VARIANTS = {"bike_only": [], "bike_weather": WEATHER, "bike_mta": MTA,
            "bike_weather_mta": WEATHER+MTA}

def external_features(df, folder):
    folder=Path(folder)
    weather=pd.read_csv(folder/"weather.csv")
    weather["hour_local"]=pd.to_datetime(weather.pop("time"),utc=True).dt.tz_convert("America/New_York")
    mta=pd.read_csv(folder/"mta.csv")
    mta["hour_local"]=pd.to_datetime(mta.hour_local,utc=True).dt.tz_convert("America/New_York")
    mta=mta.set_index("hour_local").sort_index()
    mta=mta.reindex(pd.date_range(mta.index.min(),mta.index.max(),freq="h"))
    # Shift timestamps forward 336 elapsed hours, using only previously reported counts.
    # The rolling mean is based on 24 hours ending at the lagged timestamp.
    mta["mta_lag_336"]=mta.riders
    mta["mta_lag_337"]=mta.riders.shift(1)
    mta["mta_mean_24_lag_336"]=mta.riders.rolling(24,min_periods=24).mean()
    mta.index=mta.index+pd.Timedelta(hours=336)
    mta.index.name="hour_local"
    result=df.merge(weather[["hour_local"]+WEATHER],on="hour_local",how="left",validate="many_to_one")
    result=result.merge(mta[MTA].reset_index(),on="hour_local",how="left",validate="many_to_one")
    if len(result)!=len(df): raise ValueError("External join changed row count")
    missing=result[WEATHER+MTA].isna().sum()
    if missing.any(): raise ValueError(f"Missing external features: {missing.to_dict()}")
    return result

def make_model(cfg):
    return HistGradientBoostingRegressor(loss="poisson",categorical_features=[0],
        random_state=42,early_stopping=False,**cfg)

def run(processed, external, output):
    output=Path(output)
    if output.exists(): raise FileExistsError(output)
    data,meta,quality=read_months(processed)
    panel,selected,_=build_panel(data,meta,100)
    df=external_features(features(panel),external)
    train=df[df.hour_local<TRAIN_END]
    val=df[(df.hour_local>=TRAIN_END)&(df.hour_local<VAL_END)]
    test=df[df.hour_local>=VAL_END].copy()
    fit=pd.concat([train,val])
    report={"train_rows":len(train),"validation_rows":len(val),"test_rows":len(test),
            "stations":len(selected),"period":"2026 Q1","test_start":str(VAL_END),
            "test_end_exclusive":str(END),"comparison":{},
            "source_manifest":json.loads((Path(external)/"manifest.json").read_text()),
            "protocol":"Rolling one-hour-ahead; prior bike actuals; weather predictions archived at 24-hour lead; subway counts lagged 336 elapsed hours (14 days). MTA weekly publication makes this a conservative assumption, not a verified vintage snapshot. One citywide signal per hour; no station-level subway mapping. Same stations, splits, rows and candidate budgets in all variants; select model configuration and feature set by validation MAE before test.",
            "weather_features":WEATHER,"mta_features":MTA}
    output.mkdir(parents=True)
    for label,col in [("last_hour","lag_1"),("last_day","lag_24"),("last_week","lag_168")]:
        test[label]=test[col]
    report["naive_baselines"]={k:metrics(test.actual,test[k]) for k in ["last_hour","last_day","last_week"]}
    chosen={}
    for name,extra in VARIANTS.items():
        columns=FEATURES+extra
        candidates=[]
        for cfg in CONFIGS:
            model=make_model(cfg)
            model.fit(train[columns],train.actual)
            candidates.append({"config":cfg,**metrics(val.actual,model.predict(val[columns]))})
        winner=min(candidates,key=lambda c:c["mae"])
        chosen[name]=(winner,columns,candidates)
        print(name,"validation MAE",round(winner["mae"],4),flush=True)
    selected_variant=min(chosen,key=lambda k:chosen[k][0]["mae"])
    report["validation_selected_variant"]=selected_variant
    for name,(winner,columns,candidates) in chosen.items():
        model=make_model(winner["config"])
        model.fit(fit[columns],fit.actual)
        test[name]=model.predict(test[columns]).clip(0)
        score=metrics(test.actual,test[name])
        report["comparison"][name]={"selected_config":winner["config"],"validation":winner,
                                    "candidates":candidates,"test":score}
        if name==selected_variant:
            joblib.dump({"model":model,"feature_names":columns,"station_ids":selected.station_id.tolist()},output/"model.joblib")
        print(name,"test",score,flush=True)
    base=report["comparison"]["bike_only"]["test"]["mae"]
    for run in report["comparison"].values():
        run["test_mae_improvement_vs_bike_only_pct"]=100*(base-run["test"]["mae"])/base
    test[["station_id","hour_local","actual","last_hour","last_day","last_week"]+list(VARIANTS)].to_csv(output/"test_predictions.csv",index=False,float_format="%.5f")
    (output/"metrics.json").write_text(json.dumps(report,indent=2))
    pd.DataFrame([{"variant":k,**v["test"],"validation_mae":v["validation"]["mae"],
                   "improvement_vs_bike_only_pct":v["test_mae_improvement_vs_bike_only_pct"]} for k,v in report["comparison"].items()]).to_csv(output/"ablation.csv",index=False)
    print("Selected via validation:",selected_variant,flush=True)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--processed",default="data/processed")
    p.add_argument("--external",default="data/external")
    p.add_argument("--output",default="results/2026-q1-multimodal")
    a=p.parse_args()
    run(a.processed,a.external,a.output)
