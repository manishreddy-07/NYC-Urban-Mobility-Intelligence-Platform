"""Transactional, repeatable COPY migration of the 2026 aggregate marts into PostgreSQL."""
import argparse,csv,gzip,io,json,os,sqlite3,time
from datetime import date
from pathlib import Path
import joblib
import psycopg
from psycopg import sql

ROOT=Path(__file__).resolve().parents[1]
def copy_rows(cur,table,columns,rows,batch=20000):
    query=sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, NULL '\\N')").format(sql.Identifier("mobility",table),sql.SQL(",").join(map(sql.Identifier,columns)))
    with cur.copy(query) as cp:
        buf=io.StringIO();writer=csv.writer(buf,lineterminator="\n")
        n=0
        for row in rows:
            writer.writerow([r if r is not None else r"\N" for r in row]);n+=1
            if n%batch==0:
                cp.write(buf.getvalue());buf.seek(0);buf.truncate(0)
        if buf.tell():cp.write(buf.getvalue())
    return n

def csv_rows(path,fields,converters=None):
    opener=gzip.open if str(path).endswith(".gz") else open
    with opener(path,"rt",newline="",encoding="utf-8") as f:
        for r in csv.DictReader(f):
            yield tuple((converters or {}).get(k,lambda v:v)(r[k]) for k in fields)
def int_or_null(v):return None if not v else int(float(v))
def float_or_null(v):return None if not v else float(v)

def migrate(dsn,root=ROOT,report_path=None,resume=False):
    root=Path(root);start=time.monotonic()
    processed=root/"data/processed";months=[f"2026-{m:02d}" for m in range(1,12)]
    model=joblib.load(root/"results/2026-advanced/model.joblib")
    codes={s:i for i,s in enumerate(model["station_ids"])}
    manifests={x["name"][:6]:x for x in json.loads((root/"results/2026-q1/source_manifest.json").read_text())}
    stations={}
    # Latest known non-null metadata, stable source station IDs.
    for month in months:
        with sqlite3.connect(processed/month/"mobility.sqlite") as s:
            for sid,name,lat,lon in s.execute("SELECT * FROM stations"):
                old=stations.get(sid,(None,None,None))
                stations[sid]=tuple(new if new is not None else prev for new,prev in zip((name,lat,lon),old))
    if not set(codes).issubset(stations):raise ValueError("Missing cohort stations")
    monthly=[]
    with psycopg.connect(dsn) as db:
        with db.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(627016)")  # serialize concurrent imports
            cur.execute((root/"sql/postgres_schema.sql").read_text())
            cur.execute("SELECT current_setting('server_version')")
            version=cur.fetchone()[0]
            cur.execute("CREATE TEMP TABLE stage_station (LIKE mobility.station INCLUDING DEFAULTS) ON COMMIT DROP")
            with cur.copy("COPY stage_station (station_id,name,latitude,longitude,station_code) FROM STDIN") as cp:
                for sid,(name,lat,lon) in stations.items():cp.write_row((sid,name,lat,lon,codes.get(sid)))
            cur.execute("""INSERT INTO mobility.station SELECT * FROM stage_station ON CONFLICT(station_id) DO UPDATE SET name=excluded.name,latitude=excluded.latitude,longitude=excluded.longitude,station_code=excluded.station_code""")
            db.commit()
            for month in months:
                p=processed/month
                q=json.loads((p/"quality_report.json").read_text())
                source=json.loads((p/"source.json").read_text()) if (p/"source.json").exists() else manifests[month.replace("-","")]
                y,m=map(int,month.split("-"));lo=date(y,m,1);hi=date(y,m+1,1) if m<12 else date(y+1,1,1)
                partition="station_hour_"+month.replace("-","_")
                cur.execute(sql.SQL("CREATE TABLE IF NOT EXISTS {} PARTITION OF mobility.station_hour FOR VALUES FROM ({}) TO ({})").format(sql.Identifier("mobility",partition),sql.Literal(lo),sql.Literal(hi)))
                if resume:
                    cur.execute("SELECT input_rows,accepted,observed_station_hours,source_sha256 FROM mobility.ingestion_month WHERE month=%s",(lo,))
                    audit=cur.fetchone()
                    if audit==(q["counts"]["input_rows"],q["counts"]["accepted"],q["observed_station_hours"],source.get("sha256")):
                        cur.execute(sql.SQL("SELECT count(*),sum(departures) FROM {}").format(sql.Identifier("mobility",partition)))
                        count,total=cur.fetchone()
                        if (count,total)==(q["observed_station_hours"],q["counts"]["accepted"]):
                            db.commit();monthly.append({"month":month,"station_hours":count,"departures":total})
                            print("VERIFIED EXISTING",month,count,total,flush=True);continue
                # Monthly replace is atomic, safe to rerun; a failed COPY rolls back prior contents.
                cur.execute(sql.SQL("TRUNCATE {}").format(sql.Identifier("mobility",partition)))
                with sqlite3.connect(p/"mobility.sqlite") as source_db:
                    n=copy_rows(cur,partition,["station_id","hour_local","departures"],source_db.execute("SELECT station_id,hour_local,departures FROM departures"))
                cur.execute(sql.SQL("SELECT count(*),sum(departures) FROM {}").format(sql.Identifier("mobility",partition)))
                count,total=cur.fetchone()
                if (n,count,total)!=(q["observed_station_hours"],q["observed_station_hours"],q["counts"]["accepted"]):raise ValueError(f"Reconciliation failed {month}")
                cur.execute("""INSERT INTO mobility.ingestion_month(month,input_rows,accepted,observed_station_hours,source_sha256,source_url) VALUES(%s,%s,%s,%s,%s,%s)
                ON CONFLICT(month) DO UPDATE SET input_rows=excluded.input_rows,accepted=excluded.accepted,observed_station_hours=excluded.observed_station_hours,source_sha256=excluded.source_sha256,source_url=excluded.source_url,loaded_at=now()""",(lo,q["counts"]["input_rows"],total,count,source.get("sha256"),source["url"]))
                cur.execute("DELETE FROM mobility.daily_departures WHERE day >= %s AND day < %s",(lo,hi))
                cur.execute(sql.SQL("INSERT INTO mobility.daily_departures SELECT hour_local::date,sum(departures) FROM {} GROUP BY 1").format(sql.Identifier("mobility",partition)))
                db.commit();monthly.append({"month":month,"station_hours":count,"departures":total});print("POSTGRES",month,count,total,flush=True)
            # Reload auxiliary tables in a single transaction, preserving timezone-aware UTC keys.
            cur.execute("TRUNCATE mobility.cohort_hour,mobility.weather_hour,mobility.holdout_prediction,mobility.subway_hour")
            cohort=copy_rows(cur,"cohort_hour",["station_id","hour_utc","actual"],csv_rows(root/"results/2026-extended/cohort_hourly.csv.gz",["station_id","hour_local","actual"],{"actual":int_or_null}))
            weather=copy_rows(cur,"weather_hour",["hour_utc","temperature_c","precipitation_mm","snowfall_cm","wind_kmh"],csv_rows(root/"data/external/extended/weather.csv",["time","temperature_2m_previous_day1","precipitation_previous_day1","snowfall_previous_day1","wind_speed_10m_previous_day1"]))
            predcols=["station_id","hour_utc","actual","last_hour","frozen_q1","expanded_model","hist_gradient_boosting","xgboost","lightgbm"]
            predictions=copy_rows(cur,"holdout_prediction",predcols,csv_rows(root/"results/2026-advanced/holdout_predictions.csv.gz",["station_id","hour_local"]+predcols[2:],{"actual":int_or_null}))
            subway=copy_rows(cur,"subway_hour",["hour_utc","estimated_entries"],csv_rows(root/"data/external/mta.csv",["hour_local","riders"]))
            assert subway==2519
            expected=(801600,8040,129500)
            if (cohort,weather,predictions)!=expected:raise ValueError(f"Auxiliary rows: {(cohort,weather,predictions)} expected {expected}")
            cur.execute("SELECT count(*) FROM mobility.station");station_count=cur.fetchone()[0]
            cur.execute("SELECT count(*),sum(departures) FROM mobility.daily_departures");days,departures=cur.fetchone()
            cur.execute("SELECT count(*) FROM mobility.cohort_hour WHERE actual IS NULL");unknown=cur.fetchone()[0]
            cur.execute("SELECT d::date FROM generate_series('2026-01-01'::date,'2026-11-30'::date,'1 day') d LEFT JOIN mobility.daily_departures a ON a.day=d::date WHERE a.day IS NULL");missing_days=[str(x[0]) for x in cur.fetchall()]
            cur.execute("SELECT sum(input_rows),sum(accepted),sum(observed_station_hours) FROM mobility.ingestion_month");raw,accepted,observed=cur.fetchone()
            reconciled=(raw,accepted,observed,station_count,days,departures,unknown)
            print("RECONCILIATION",reconciled,flush=True)
            assert reconciled==(43961616,43931556,9071626,2509,333,43931556,200),reconciled
            cur.execute("ANALYZE mobility.station_hour; ANALYZE mobility.cohort_hour; ANALYZE mobility.weather_hour; ANALYZE mobility.holdout_prediction")
            db.commit()
            cur.execute("SELECT pg_advisory_unlock(627016)")
            report={"postgres_version":version,"months":monthly,"raw_records":int(raw),"accepted":int(accepted),"station_hours":int(observed),"stations":station_count,"cohort_rows":cohort,"weather_rows":weather,"subway_rows":subway,"holdout_predictions":predictions,"daily_rows":days,"missing_record_dates":missing_days,"unknown_cohort_hours":unknown,"elapsed_seconds":time.monotonic()-start}
    if report_path:Path(report_path).write_text(json.dumps(report,indent=2))
    return report
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--dsn",default=os.getenv("DATABASE_URL"));p.add_argument("--report",default="results/postgres_migration.json");p.add_argument("--resume",action="store_true");a=p.parse_args()
    if not a.dsn:p.error("Set DATABASE_URL or pass --dsn")
    print(json.dumps(migrate(a.dsn,report_path=a.report,resume=a.resume),indent=2))
