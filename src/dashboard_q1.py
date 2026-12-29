"""Integrate Q1 analytics and model outputs into a portable HTML report."""
import argparse,json,sqlite3
from pathlib import Path
import pandas as pd
from src.forecast_q1 import MONTHS

def build(processed,results,output):
    processed,results=Path(processed),Path(results)
    report=json.loads((results/"metrics.json").read_text())
    quality={"counts":{"input_rows":report["raw_records"],"accepted":report["accepted"]},
             "stations":report["unique_stations"],"observed_station_hours":report["observed_station_hours"]}
    all_top=[]
    for month in MONTHS:
        with sqlite3.connect(processed/month/"mobility.sqlite") as db:
            all_top.append(pd.read_sql_query("SELECT s.station_id,s.name,SUM(departures) rides FROM departures d JOIN stations s USING(station_id) GROUP BY s.station_id",db))
    top=pd.concat(all_top).groupby("station_id",as_index=False).agg(name=("name","first"),rides=("rides","sum")).nlargest(10,"rides")
    daily=pd.read_csv(results/"daily_departures.csv").rename(columns={"departures":"rides"})
    hourly=pd.read_csv(results/"hourly_departures.csv",dtype={"hour":str}).rename(columns={"departures":"rides"})
    pred=pd.read_csv(results/"test_predictions.csv",dtype={"station_id":str})
    stations=pd.read_csv(results/"selected_stations.csv",dtype={"station_id":str}).fillna("")
    timeline={}
    for station,g in pred.groupby("station_id",sort=False):
        g=g.sort_values("hour_local")
        timeline[station]={"hours":g.hour_local.tolist(),"actual":g.actual.astype(int).tolist(),
            "predicted":g.gradient_boosting.round(3).tolist(),"baseline":g.last_hour.astype(int).tolist()}
    data={"quality":quality,"report":report,"daily":daily.to_dict("records"),
          "hourly":hourly.to_dict("records"),"top":top.fillna("").to_dict("records"),
          "stations":stations.to_dict("records"),"timeline":timeline}
    template=(Path(__file__).resolve().parents[1]/"dashboard/template.html").read_text()
    for a,b in [
      ("January 2026","January–March 2026"),("January 26–31","March 15–31"),
      ("January trip departures","Q1 trip departures"),("Total January departures","Total Q1 departures"),
      ("v.date.slice(8)","v.date.slice(5)"),
      ('last_week:"Same hour last week"','last_week:"Previous 168 hours",last_day:"Previous 24 hours",mean_3:"Trailing 3-hour mean"'),
      ("the model's MAE improved","the model's MAE changed by"),
      ("Citi Bike January–March 2026 NYC trip histories, user-provided archive","Citi Bike January–March 2026 NYC trip histories, official monthly archives")
    ]:template=template.replace(a,b)
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(template.replace("__DATA__",json.dumps(data,allow_nan=False).replace("</","<\\/")),encoding="utf-8")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--processed",required=True);p.add_argument("--results",required=True);p.add_argument("--output",required=True)
    a=p.parse_args();build(a.processed,a.results,a.output)
