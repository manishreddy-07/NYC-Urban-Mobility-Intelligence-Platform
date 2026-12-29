"""Train and evaluate a one-hour-ahead station departure forecaster."""
import argparse
import json
import sqlite3
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

FEATURES = ["station_code", "hour_sin", "hour_cos", "day_of_week", "weekend",
            "lag_1", "lag_2", "lag_24", "lag_168", "mean_3", "mean_24",
            "mean_168"]
LAGS = (1, 2, 24, 168)

def metrics(y, predicted):
    y, predicted = np.asarray(y), np.asarray(predicted)
    err = y-predicted
    return dict(mae=float(np.abs(err).mean()), rmse=float(np.sqrt(np.mean(err**2))),
                wape=float(np.abs(err).sum()/np.abs(y).sum()) if np.abs(y).sum() else None,
                n=int(len(y)))

def create_panel(departures, stations, month, train_end, n_stations):
    start = pd.Timestamp(month+"-01")
    end = start + pd.offsets.MonthBegin(1)
    hours = pd.date_range(start,end,freq="h",inclusive="left")
    departures = departures.copy()
    departures["hour_local"] = pd.to_datetime(departures["hour_local"])
    train = departures[departures.hour_local < train_end].copy()
    train["date"] = train.hour_local.dt.normalize()
    summary = train.groupby("station_id").agg(total=("departures","sum"), days=("date","nunique"))
    n_days = (pd.Timestamp(train_end)-start).days
    # Selection uses training only. Retain stations with at least one departure every train day.
    eligible = summary[summary.days == n_days].sort_values("total",ascending=False)
    chosen = eligible.head(n_stations).index.tolist()
    if not chosen:
        raise ValueError("No stations active on every training day")
    index = pd.MultiIndex.from_product([chosen,hours],names=["station_id","hour_local"])
    panel = (departures.set_index(["station_id","hour_local"])["departures"]
             .reindex(index,fill_value=0).rename("actual").reset_index())
    panel["station_code"] = panel.station_id.map({s:i for i,s in enumerate(chosen)})
    info=stations[stations.station_id.isin(chosen)].set_index("station_id").reindex(chosen).reset_index()
    return panel, info, int(len(eligible))

def features(panel):
    df = panel.sort_values(["station_id","hour_local"]).copy()
    groups = df.groupby("station_id",sort=False)["actual"]
    for lag in LAGS:
        df[f"lag_{lag}"] = groups.shift(lag)
    for width in (3,24,168):
        df[f"mean_{width}"] = groups.transform(lambda s:s.shift(1).rolling(width,min_periods=width).mean())
    hour=df.hour_local.dt.hour
    df["hour_sin"] = np.sin(2*np.pi*hour/24)
    df["hour_cos"] = np.cos(2*np.pi*hour/24)
    df["day_of_week"] = df.hour_local.dt.dayofweek
    df["weekend"] = (df.day_of_week>=5).astype(int)
    return df.dropna(subset=FEATURES).reset_index(drop=True)

def fit(db_path, month, output, n_stations=100):
    output=Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    with sqlite3.connect(db_path) as db:
        departures=pd.read_sql_query("SELECT * FROM departures",db)
        stations=pd.read_sql_query("SELECT * FROM stations",db)
    start=pd.Timestamp(month+"-01")
    end=start+pd.offsets.MonthBegin(1)
    train_end=start+pd.Timedelta(days=21)
    val_end=start+pd.Timedelta(days=25)
    if val_end>=end:
        raise ValueError("Month is too short for split")
    panel, selected, eligible = create_panel(departures,stations,month,train_end,n_stations)
    df=features(panel)
    train=df[df.hour_local<train_end]
    val=df[(df.hour_local>=train_end)&(df.hour_local<val_end)]
    test=df[df.hour_local>=val_end].copy()
    # Fixed candidates, selected on validation only. No random temporal split.
    candidates=[dict(max_iter=100,max_leaf_nodes=31,learning_rate=.08),
                dict(max_iter=160,max_leaf_nodes=63,learning_rate=.06)]
    best=None
    validation=[]
    for cfg in candidates:
        model=HistGradientBoostingRegressor(loss="poisson",categorical_features=[0],
                random_state=42,early_stopping=False,**cfg)
        model.fit(train[FEATURES],train.actual)
        result=metrics(val.actual,model.predict(val[FEATURES]))
        validation.append({"config":cfg,**result})
        if best is None or result["mae"]<best[0]:
            best=(result["mae"],cfg)
    final=HistGradientBoostingRegressor(loss="poisson",categorical_features=[0],
        random_state=42,early_stopping=False,**best[1])
    refit=pd.concat([train,val])
    final.fit(refit[FEATURES],refit.actual)
    test["gradient_boosting"]=np.maximum(0,final.predict(test[FEATURES]))
    test["last_hour"]=test.lag_1
    test["last_week"]=test.lag_168
    scores={col:metrics(test.actual,test[col]) for col in ("last_hour","last_week","gradient_boosting")}
    report={"month":month,"target":"observed Citi Bike departures per station per local hour",
      "selected_stations":len(selected),"eligible_stations":eligible,
      "train_rows":int(len(train)),"validation_rows":int(len(val)),"test_rows":int(len(test)),
      "splits":{"training_end_exclusive":str(train_end),"validation_end_exclusive":str(val_end),
                "test_end_exclusive":str(end),"warmup_hours":168},
      "validation_candidates":validation,"selected_configuration":best[1],"test":scores,
      "test_protocol":"Rolling one-hour-ahead: use only previously observed counts; not a multi-step forecast.",
      "limitations":"Only stations with at least one departure every training day; absent station-hours treated as zero recorded trips, not zero latent demand. No weather or subway predictors yet."}
    joblib.dump({"model":final,"feature_names":FEATURES,"station_ids":selected.station_id.tolist(),"report":report},output/"model.joblib")
    test[["station_id","hour_local","actual","last_hour","last_week","gradient_boosting"]].to_csv(output/"test_predictions.csv",index=False,float_format="%.5f")
    selected.to_csv(output/"selected_stations.csv",index=False)
    (output/"metrics.json").write_text(json.dumps(report,indent=2)+"\n")
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True); p.add_argument("--month",required=True)
    p.add_argument("--output",required=True); p.add_argument("--stations",type=int,default=100)
    a=p.parse_args()
    if not 1<=a.stations<=255:
        p.error("stations must be between 1 and 255 for categorical encoding")
    print(json.dumps(fit(a.db,a.month,a.output,a.stations),indent=2))
if __name__=="__main__":
    main()
