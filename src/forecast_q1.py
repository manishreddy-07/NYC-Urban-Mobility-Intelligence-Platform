"""Q1 2026 pilot, with DST-aware elapsed-hour features and chronological evaluation."""
import argparse
import json
import sqlite3
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from src.forecast import FEATURES, features, metrics

TZ = "America/New_York"
MONTHS = ["2026-01", "2026-02", "2026-03"]
START = pd.Timestamp("2026-01-01", tz=TZ)
TRAIN_END = pd.Timestamp("2026-03-01", tz=TZ)
VAL_END = pd.Timestamp("2026-03-15", tz=TZ)
END = pd.Timestamp("2026-04-01", tz=TZ)

def read_months(processed):
    departures, stations, quality = [], [], []
    for month in MONTHS:
        base = Path(processed) / month
        quality.append(json.loads((base/"quality_report.json").read_text()))
        with sqlite3.connect(base/"mobility.sqlite") as db:
            departures.append(pd.read_sql_query("SELECT * FROM departures", db))
            stations.append(pd.read_sql_query("SELECT * FROM stations", db))
    data=pd.concat(departures,ignore_index=True)
    local=pd.to_datetime(data.hour_local)
    zoned=local.dt.tz_localize(TZ,ambiguous="raise",nonexistent="NaT")
    bad=zoned.isna()
    if bad.any():
        # Spring-forward skipped hour should have no local trip records.
        raise ValueError(f"{int(data.loc[bad,'departures'].sum())} departures claim nonexistent local times")
    data["hour_local"]=zoned
    if data.duplicated(["station_id","hour_local"]).any():
        raise ValueError("Duplicate station-hour across monthly marts")
    if data.departures.sum()!=sum(x["counts"]["accepted"] for x in quality):
        raise ValueError("Monthly departure totals do not reconcile")
    meta=pd.concat(stations).groupby("station_id",as_index=False).first()
    return data,meta,quality

def build_panel(data,meta,n_stations):
    train=data[data.hour_local<TRAIN_END].copy()
    train["date"]=train.hour_local.dt.date
    daily=train.groupby("station_id").agg(total=("departures","sum"),days=("date","nunique"))
    threshold=int(np.ceil((TRAIN_END.date()-START.date()).days*.90))
    ranked=daily[daily.days>=threshold].sort_values(["total","days"],ascending=False)
    chosen=ranked.head(n_stations).index.tolist()
    if not chosen: raise ValueError("No eligible stations")
    hours=pd.date_range(START,END,freq="h",inclusive="left")
    dense=pd.MultiIndex.from_product([chosen,hours],names=["station_id","hour_local"])
    panel=(data.set_index(["station_id","hour_local"]).departures.reindex(dense,fill_value=0)
           .rename("actual").reset_index())
    panel["station_code"]=panel.station_id.map({s:i for i,s in enumerate(chosen)})
    return panel,meta.set_index("station_id").reindex(chosen).reset_index(),len(ranked)

def run(processed,output,n_stations):
    output=Path(output)
    if output.exists(): raise FileExistsError(output)
    data,meta,quality=read_months(processed)
    panel,selected,eligible=build_panel(data,meta,n_stations)
    df=features(panel)
    train=df[df.hour_local<TRAIN_END]
    validation=df[(df.hour_local>=TRAIN_END)&(df.hour_local<VAL_END)]
    test=df[df.hour_local>=VAL_END].copy()
    candidates=[dict(max_iter=100,max_leaf_nodes=31,learning_rate=.08),
                dict(max_iter=160,max_leaf_nodes=63,learning_rate=.06)]
    evaluated=[]
    for cfg in candidates:
        model=HistGradientBoostingRegressor(loss="poisson",categorical_features=[0],
                random_state=42,early_stopping=False,**cfg)
        model.fit(train[FEATURES],train.actual)
        evaluated.append({"config":cfg,**metrics(validation.actual,model.predict(validation[FEATURES]))})
    best=min(evaluated,key=lambda x:x["mae"])["config"]
    final=HistGradientBoostingRegressor(loss="poisson",categorical_features=[0],
                random_state=42,early_stopping=False,**best)
    refit=pd.concat([train,validation])
    final.fit(refit[FEATURES],refit.actual)
    test["gradient_boosting"]=final.predict(test[FEATURES]).clip(0)
    for label,feature in [("last_hour","lag_1"),("last_day","lag_24"),("last_week","lag_168"),("mean_3","mean_3")]:
        test[label]=test[feature]
    scores={k:metrics(test.actual,test[k]) for k in ("last_hour","last_day","last_week","mean_3","gradient_boosting")}
    report={"period":"2026-01 to 2026-03","raw_records":sum(q["counts"]["input_rows"] for q in quality),
        "accepted":int(data.departures.sum()),"unique_stations":int(data.station_id.nunique()),
        "observed_station_hours":len(data),"monthly_quality":quality,
        "selected_stations":len(selected),"eligible_stations":eligible,
        "train_rows":len(train),"validation_rows":len(validation),"test_rows":len(test),
        "split":{"train_end":str(TRAIN_END),"validation_end":str(VAL_END),"test_end":str(END)},
        "validation_candidates":evaluated,"selected_configuration":best,"test":scores,
        "protocol":"Rolling one-hour-ahead with actual prior observations. Lag 24/168 means elapsed hours, which can differ from local clock hour across DST. Station selection uses Jan-Feb only; at least 90% of train days with positive departures. Missing station-hours are zero recorded starts, not latent demand."}
    output.mkdir(parents=True)
    (output/"metrics.json").write_text(json.dumps(report,indent=2))
    selected.to_csv(output/"selected_stations.csv",index=False)
    test[["station_id","hour_local","actual","last_hour","last_day","last_week","mean_3","gradient_boosting"]].to_csv(output/"test_predictions.csv",index=False,float_format="%.5f")
    joblib.dump({"model":final,"feature_names":FEATURES,"station_ids":selected.station_id.tolist(),"report":report},output/"model.joblib")
    # All-station daily/hourly analytics, not just the model's 100-station cohort.
    daily=data.assign(date=data.hour_local.dt.date).groupby("date",as_index=False).departures.sum()
    daily.to_csv(output/"daily_departures.csv",index=False)
    data.assign(hour=data.hour_local.dt.hour).groupby("hour",as_index=False).departures.sum().to_csv(output/"hourly_departures.csv",index=False)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--processed",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--stations",type=int,default=100)
    args=p.parse_args()
    if not 1<=args.stations<=255: p.error("stations must be between 1 and 255")
    print(json.dumps(run(args.processed,args.output,args.stations),indent=2))
