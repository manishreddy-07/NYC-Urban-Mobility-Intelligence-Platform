"""Chunked Citi Bike ingestion for larger monthly archives; compatible SQL schema."""
import argparse, csv, json, sqlite3, tempfile
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import pandas as pd
from src.ingest import SCHEMA

def ingest_fast(source, month, output, chunksize=250000):
    source, output=Path(source),Path(output)
    if output.exists(): raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    stats=Counter({k:0 for k in ("input_rows","accepted","missing_id","invalid_time","outside_month","duplicate_ride","missing_coordinates")})
    seen=set()
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest=Path(tmp)/"result"; dest.mkdir()
        with sqlite3.connect(dest/"mobility.sqlite") as db, ZipFile(source) as z:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(SCHEMA)
            members=[n for n in z.namelist() if n.lower().endswith(".csv") and not n.startswith("__MACOSX/")]
            if not members: raise ValueError("No CSVs")
            for member in sorted(members):
                with z.open(member) as f:
                    for x in pd.read_csv(f,dtype=str,keep_default_na=False,chunksize=chunksize):
                        required={"ride_id","started_at","start_station_id"}
                        if not required.issubset(x): raise ValueError(f"Missing columns {required-set(x)}")
                        stats["input_rows"]+=len(x)
                        for col in ["ride_id","start_station_id"]: x[col]=x[col].str.strip()
                        ok=x.ride_id.ne("") & x.start_station_id.ne("")
                        stats["missing_id"]+=int((~ok).sum()); x=x.loc[ok].copy()
                        # Reject offset-bearing strings; source provides local wall-clock times.
                        naive=~x.started_at.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$",regex=True)
                        t=pd.to_datetime(x.started_at.where(naive),format="mixed",errors="coerce")
                        valid=t.notna()
                        stats["invalid_time"]+=int((~valid).sum()); x=x.loc[valid].copy(); t=t.loc[valid]
                        inside=t.dt.strftime("%Y-%m").eq(month)
                        stats["outside_month"]+=int((~inside).sum()); x=x.loc[inside].copy();t=t.loc[inside]
                        unique=~x.ride_id.duplicated() & ~x.ride_id.map(seen.__contains__)
                        stats["duplicate_ride"]+=int((~unique).sum());x=x.loc[unique].copy();t=t.loc[unique]
                        seen.update(x.ride_id)
                        x["hour_local"]=t.dt.floor("h").dt.strftime("%Y-%m-%dT%H:%M:%S")
                        for col,lo,hi in [("start_lat",-90,90),("start_lng",-180,180)]:
                            v=pd.to_numeric(x[col] if col in x else pd.Series(index=x.index,dtype=float),errors="coerce")
                            x[col]=v.where(v.between(lo,hi))
                        stats["missing_coordinates"]+=int(x[["start_lat","start_lng"]].isna().any(axis=1).sum())
                        if "start_station_name" not in x: x["start_station_name"]=""
                        x["start_station_name"]=x.start_station_name.str.strip().replace("",None)
                        st=x.groupby("start_station_id",sort=False)[["start_station_name","start_lat","start_lng"]].first().reset_index()
                        db.executemany("""INSERT INTO stations VALUES(?,?,?,?) ON CONFLICT(station_id) DO UPDATE SET name=COALESCE(stations.name,excluded.name),latitude=COALESCE(stations.latitude,excluded.latitude),longitude=COALESCE(stations.longitude,excluded.longitude)""",st.itertuples(index=False,name=None))
                        hour=x.groupby(["start_station_id","hour_local"],sort=False).size().reset_index(name="departures")
                        db.executemany("""INSERT INTO departures VALUES(?,?,?) ON CONFLICT(station_id,hour_local) DO UPDATE SET departures=departures+excluded.departures""",hour.itertuples(index=False,name=None))
                        stats["accepted"]+=len(x)
                        db.commit()
            assert stats["input_rows"]==sum(stats[k] for k in ("accepted","missing_id","invalid_time","outside_month","duplicate_ride"))
            assert stats["accepted"]==db.execute("SELECT SUM(departures) FROM departures").fetchone()[0]
            db.execute("DROP TABLE seen_rides");db.commit();db.execute("VACUUM")
            for name,query in [("station_hourly.csv","SELECT * FROM departures ORDER BY station_id,hour_local"),("stations.csv","SELECT * FROM stations ORDER BY station_id")]:
                with (dest/name).open("w",newline="") as f:
                    c=db.execute(query); w=csv.writer(f);w.writerow([i[0] for i in c.description]);w.writerows(c)
            report={"month":month,"sources":[source.name],"time_basis":"Local wall clock; repeated fall-back hours aggregated","counts":dict(stats),"stations":db.execute("SELECT COUNT(*) FROM stations").fetchone()[0],"observed_station_hours":db.execute("SELECT COUNT(*) FROM departures").fetchone()[0]}
            (dest/"quality_report.json").write_text(json.dumps(report,indent=2))
        dest.rename(output)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--input",required=True);p.add_argument("--month",required=True);p.add_argument("--output",required=True);a=p.parse_args()
    print(json.dumps(ingest_fast(a.input,a.month,a.output),indent=2))
