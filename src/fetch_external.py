"""Fetch public, hourly external signals; cache immutable responses for reproducibility."""
import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
import pandas as pd

WEATHER_FIELDS = ["temperature_2m", "precipitation", "snowfall", "wind_speed_10m"]
WEATHER_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
MTA_URL = "https://data.ny.gov/resource/5wq4-mkjj.json"

def fetch(url, path):
    if not path.exists():
        for attempt in range(3):
            try:
                with urlopen(url, timeout=90) as response:
                    raw = response.read()
                json.loads(raw)
                path.write_bytes(raw)
                break
            except Exception:
                if attempt == 2: raise
                time.sleep(2**attempt)
    return json.loads(path.read_bytes())

def run(folder):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    sources=[]
    def load(base,params,name):
        url=base+"?"+urlencode(params)
        path=folder/name
        raw=fetch(url,path)
        sources.append({"file":name,"url":url,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
        return raw

    def mta_week(start):
        end=min(start+dt.timedelta(days=7),dt.date(2026,4,1))
        rows=load(MTA_URL,{"$select":"transit_timestamp, sum(ridership) AS riders",
                  "$where":f"transit_mode = 'subway' AND transit_timestamp >= '{start}T00:00:00' AND transit_timestamp < '{end}T00:00:00'",
                  "$group":"transit_timestamp","$order":"transit_timestamp","$limit":"1000"},f"mta_{start}.json")
        expected=(end-start).days*24-(1 if start<=dt.date(2026,3,8)<end else 0)
        print("MTA",start,len(rows),"expected",expected,flush=True)
        return rows

    starts=[]
    d=dt.date(2025,12,17)
    while d<dt.date(2026,4,1):
        starts.append(d)
        d+=dt.timedelta(days=7)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(mta_week,d) for d in starts]
        weather=load(WEATHER_URL,{"latitude":40.7128,"longitude":-74.006,
                     "start_date":"2026-01-01","end_date":"2026-04-01","timezone":"GMT",
                     "models":"gfs_seamless","hourly":",".join(f+"_previous_day1" for f in WEATHER_FIELDS)},"weather_day1.json")
        frame=pd.DataFrame(weather["hourly"])
        frame["time"]=pd.to_datetime(frame.time,utc=True)
        if frame.time.duplicated().any() or frame.drop(columns="time").isna().any().any(): raise ValueError("Incomplete or duplicated archived weather predictions")
        frame.to_csv(folder/"weather.csv",index=False)
        print("Weather",len(frame),"hourly rows",flush=True)
        mta=pd.DataFrame([r for f in futures for r in f.result()])
    mta["hour_local"]=pd.to_datetime(mta.transit_timestamp).dt.tz_localize("America/New_York",ambiguous="raise",nonexistent="NaT")
    skipped=int(mta.hour_local.isna().sum())
    mta=mta.dropna(subset=["hour_local"])
    mta["riders"]=pd.to_numeric(mta.riders)
    if mta.hour_local.duplicated().any() or mta.riders.isna().any() or (mta.riders<0).any(): raise ValueError("Invalid MTA totals")
    mta[["hour_local","riders"]].sort_values("hour_local").to_csv(folder/"mta.csv",index=False)
    manifest={"sources":sorted(sources,key=lambda x:x["file"]),"weather_hours":len(frame),"weather_grid":{k:weather.get(k) for k in ["latitude","longitude","elevation","hourly_units"]},"mta_hours":len(mta),"mta_nonexistent_local_hours_removed":skipped,
              "retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"mta_definition":"Citywide sum, subway only, all fare classes; estimated entries."}
    (folder/"manifest.json").write_text(json.dumps(manifest,indent=2))
    print("Finished",len(mta),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",default="data/external")
    run(p.parse_args().output)
