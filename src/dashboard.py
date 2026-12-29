"""Generate a portable interactive dashboard from actual pipeline outputs."""
import argparse
import json
import sqlite3
from pathlib import Path
import pandas as pd

def make_dashboard(processed, results, output):
    processed, results = Path(processed), Path(results)
    quality=json.loads((processed/"quality_report.json").read_text())
    report=json.loads((results/"metrics.json").read_text())
    with sqlite3.connect(processed/"mobility.sqlite") as db:
        daily=pd.read_sql_query("SELECT substr(hour_local,1,10) date,SUM(departures) rides FROM departures GROUP BY date ORDER BY date",db)
        hourly=pd.read_sql_query("SELECT substr(hour_local,12,2) hour,SUM(departures) rides FROM departures GROUP BY hour ORDER BY hour",db)
        top=pd.read_sql_query("SELECT s.station_id,s.name,SUM(departures) rides FROM departures d JOIN stations s USING(station_id) GROUP BY s.station_id ORDER BY rides DESC LIMIT 10",db)
    pred=pd.read_csv(results/"test_predictions.csv",dtype={"station_id":str})
    stations=pd.read_csv(results/"selected_stations.csv",dtype={"station_id":str}).fillna("")
    timeline={}
    for station,g in pred.groupby("station_id",sort=False):
        g=g.sort_values("hour_local")
        timeline[station]=dict(hours=g.hour_local.tolist(),
            actual=g.actual.astype(int).tolist(),predicted=g.gradient_boosting.round(3).tolist(),
            baseline=g.last_hour.astype(int).tolist())
    data={"quality":quality,"report":report,"daily":daily.to_dict("records"),
          "hourly":hourly.to_dict("records"),"top":top.fillna("").to_dict("records"),
          "stations":stations.to_dict("records"),"timeline":timeline}
    out=Path(output);out.parent.mkdir(parents=True,exist_ok=True)
    template=(Path(__file__).resolve().parents[1]/"dashboard/template.html").read_text()
    out.write_text(template.replace("__DATA__",json.dumps(data,allow_nan=False).replace("</","<\\/")),encoding="utf-8")
    summary={"peak_day":daily.loc[daily.rides.idxmax()].to_dict(),
             "lowest_day":daily.loc[daily.rides.idxmin()].to_dict(),
             "peak_hour":hourly.loc[hourly.rides.idxmax()].to_dict(),
             "top_station":top.iloc[0].to_dict()}
    (results/"eda_summary.json").write_text(json.dumps(summary,indent=2))
    return summary
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--processed",required=True);p.add_argument("--results",required=True)
    p.add_argument("--output",required=True)
    a=p.parse_args(); print(json.dumps(make_dashboard(a.processed,a.results,a.output),indent=2))
