"""Download archived 24-hour lead GFS forecasts by month, preserving original responses."""
import calendar, concurrent.futures as cf, hashlib, json
from pathlib import Path
from urllib.parse import urlencode
import pandas as pd
from src.fetch_external import fetch, WEATHER_URL, WEATHER_FIELDS

def run(folder=Path("data/external/extended")):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    def month(m):
        start=f"2026-{m:02d}-01";end=f"2026-{m:02d}-{calendar.monthrange(2026,m)[1]}" if m!=12 else "2026-12-01"
        url=WEATHER_URL+"?"+urlencode(dict(latitude=40.7128,longitude=-74.006,start_date=start,end_date=end,timezone="GMT",models="gfs_seamless",hourly=",".join(f+"_previous_day1" for f in WEATHER_FIELDS)))
        p=folder/f"weather_2026-{m:02d}.json";d=fetch(url,p)
        f=pd.DataFrame(d["hourly"]); f["time"]=pd.to_datetime(f.time,utc=True)
        if f.time.duplicated().any() or f.isna().any().any() or len(f)!=24*(calendar.monthrange(2026,m)[1] if m!=12 else 1):raise ValueError(f"Invalid weather month {m}")
        print("WEATHER",m,len(f),flush=True)
        return f,dict(file=p.name,url=url,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),hours=len(f))
    # January–November plus December 1 UTC for November local-time coverage.
    with cf.ThreadPoolExecutor(max_workers=3) as pool: out=list(pool.map(month,range(1,13)))
    f=pd.concat([v[0] for v in out],ignore_index=True).sort_values("time")
    f=f[f.time<pd.Timestamp("2026-12-02",tz="UTC")]
    f.to_csv(folder/"weather.csv",index=False)
    (folder/"manifest.json").write_text(json.dumps([v[1] for v in out],indent=2))
if __name__=="__main__": run()
