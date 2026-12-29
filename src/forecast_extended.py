"""Seasonal backtest on the frozen Q1 station cohort; compare a chronological refit."""
import argparse,json,sqlite3
from pathlib import Path
import joblib
import pandas as pd
import numpy as np
from src.forecast import FEATURES,features,metrics
from src.forecast_multimodal import WEATHER, make_model
from src.forecast_q1 import TZ

def read_cohort(processed, ids, months):
    data=[]; quality=[]; daily=[]; all_ids=set(); sources=[]
    for month in months:
        p=Path(processed)/month
        report=json.loads((p/"quality_report.json").read_text()); quality.append(report)
        if (p/"source.json").exists():sources.append(json.loads((p/"source.json").read_text()))
        with sqlite3.connect(p/"mobility.sqlite") as db:
            rows=pd.read_sql_query("SELECT * FROM departures WHERE station_id IN ("+",".join("?" for _ in ids)+")",db,params=ids)
            data.append(rows)
            all_ids.update(x[0] for x in db.execute("SELECT station_id FROM stations"))
            day=pd.read_sql_query("SELECT substr(hour_local,1,10) date,SUM(departures) departures FROM departures GROUP BY 1 ORDER BY 1",db)
            if int(day.departures.sum())!=report["counts"]["accepted"]: raise ValueError("Daily count mismatch")
            daily.append(day)
    return pd.concat(data,ignore_index=True),quality,pd.concat(daily,ignore_index=True),len(all_ids),sources

def make_panel(data,ids,start,end):
    # The source does not distinguish repeated wall-clock timestamps at fall-back.
    local=pd.to_datetime(data.hour_local)
    zone=local.dt.tz_localize(TZ,ambiguous="NaT",nonexistent="NaT")
    dropped=int(data.loc[zone.isna(),"departures"].sum())
    data=data.assign(hour_local=zone).dropna(subset=["hour_local"])
    hours=pd.date_range(start,end,freq="h",inclusive="left")
    panel=(data.set_index(["station_id","hour_local"]).departures.reindex(pd.MultiIndex.from_product([ids,hours],names=["station_id","hour_local"]),fill_value=0).rename("actual").reset_index())
    # Both physical fall-back hours are unknown; do not invent a split or fill with zeros.
    wall=hours.tz_localize(None)
    ambiguous=hours[wall.duplicated(keep=False)]
    panel.loc[panel.hour_local.isin(ambiguous),"actual"]=np.nan
    panel["station_code"]=panel.station_id.map({s:i for i,s in enumerate(ids)})
    return panel,dropped,len(ambiguous)

def run(processed,weather,q1,output,end_month):
    output=Path(output)
    if output.exists():raise FileExistsError(output)
    output.mkdir(parents=True)
    q1=Path(q1)
    artifact=joblib.load(q1/"model.joblib")
    ids=artifact["station_ids"]
    start=pd.Timestamp("2026-01-01",tz=TZ)
    end=pd.Timestamp(end_month+"-01",tz=TZ)+pd.offsets.MonthBegin()
    months=pd.period_range(start.strftime("%Y-%m"),end_month,freq="M").astype(str).tolist()
    data,quality,daily,stations,sources=read_cohort(processed,ids,months)
    panel,dropped,ambiguous=make_panel(data,ids,start,end)
    panel.to_csv(output/"cohort_hourly.csv.gz",index=False,compression="gzip")
    df=features(panel).dropna(subset=["actual"]).copy()
    weather=pd.read_csv(weather)
    weather["hour_local"]=pd.to_datetime(weather.pop("time"),utc=True).dt.tz_convert(TZ)
    df=df.merge(weather[["hour_local"]+WEATHER],on="hour_local",how="left",validate="many_to_one")
    if df[WEATHER].isna().any().any():raise ValueError("Missing weather")
    later=df[df.hour_local>=pd.Timestamp("2026-04-01",tz=TZ)].copy()
    later["last_hour"]=later.lag_1
    later["frozen_q1"]=artifact["model"].predict(later[artifact["feature_names"]]).clip(0)
    later["month"]=later.hour_local.dt.strftime("%Y-%m")
    monthly=[]
    for month,g in later.groupby("month"):
        baseline=metrics(g.actual,g.last_hour)
        model=metrics(g.actual,g.frozen_q1)
        monthly.append({"month":month,"frozen_q1":model,"last_hour":baseline,"mae_gain_pct":100*(1-model["mae"]/baseline["mae"])})
    report={"months":months,"raw_records":sum(q["counts"]["input_rows"] for q in quality),"accepted":sum(q["counts"]["accepted"] for q in quality),"unique_stations":stations,"quality":quality,"new_sources":sources,"cohort_stations":len(ids),"ambiguous_cohort_departures_excluded":dropped,"ambiguous_clock_hours":ambiguous,"monthly_frozen_q1":monthly,"protocol":"Fixed Q1 station cohort; one-hour ahead using actual prior bike starts and GFS 24-hour-ahead forecasts; ambiguous fall-back source counts excluded from ML and lag-dependent samples omitted; no fabricated counts. Daily totals retain all accepted records."}
    if end_month>="2026-10":
        val_start=pd.Timestamp("2026-09-01",tz=TZ); test_start=pd.Timestamp("2026-10-01",tz=TZ)
        train=df[df.hour_local<val_start]; val=df[(df.hour_local>=val_start)&(df.hour_local<test_start)]; test=later[later.hour_local>=test_start].copy()
        # Use the identical Q1 feature set and validated hyperparameters, no latest-holdout tuning.
        cfg=json.loads((q1/"metrics.json").read_text())["comparison"]["bike_weather"]["selected_config"]
        model=make_model(cfg); cols=artifact["feature_names"]; model.fit(train[cols],train.actual)
        report["september_validation"]=metrics(val.actual,model.predict(val[cols]))
        model=make_model(cfg); fit=pd.concat([train,val]);model.fit(fit[cols],fit.actual)
        test["expanded_model"]=model.predict(test[cols]).clip(0)
        report["latest_holdout"]={"period":f"October through {end_month}","train_rows":len(train),"validation_rows":len(val),"refit_rows":len(fit),"test_rows":len(test),"scores":{k:metrics(test.actual,test[k]) for k in ["last_hour","frozen_q1","expanded_model"]}}
        test[["station_id","hour_local","actual","last_hour","frozen_q1","expanded_model"]].to_csv(output/"latest_predictions.csv.gz",index=False,compression="gzip")
        joblib.dump({"model":model,"station_ids":ids,"feature_names":cols},output/"model.joblib")
        print("HOLDOUT",report["latest_holdout"],flush=True)
    daily.to_csv(output/"daily_departures.csv",index=False)
    pd.DataFrame([{"month":q["month"],**q["counts"],"stations":q["stations"],"station_hours":q["observed_station_hours"]} for q in quality]).to_csv(output/"monthly_quality.csv",index=False)
    pd.DataFrame([{"month":m["month"],"mae":m["frozen_q1"]["mae"],"rmse":m["frozen_q1"]["rmse"],"wape":m["frozen_q1"]["wape"],"baseline_mae":m["last_hour"]["mae"],"gain_pct":m["mae_gain_pct"],"n":m["frozen_q1"]["n"]} for m in monthly]).to_csv(output/"seasonal_backtest.csv",index=False)
    (output/"metrics.json").write_text(json.dumps(report,indent=2))
    print("COMPLETE",report["raw_records"],report["accepted"],monthly,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--processed",default="data/processed");p.add_argument("--weather",default="data/external/extended/weather.csv");p.add_argument("--q1",default="results/2026-q1-multimodal");p.add_argument("--output",default="results/2026-extended");p.add_argument("--end-month",default="2026-11");a=p.parse_args();run(a.processed,a.weather,a.q1,a.output,a.end_month)
