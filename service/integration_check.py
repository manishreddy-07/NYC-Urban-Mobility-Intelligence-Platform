"""Integration test against migrated PostgreSQL data and real trained model."""
import json,os,time
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import psycopg
from fastapi.testclient import TestClient
from service.api import create_app
from src.forecast import features
from service.api import feature_row,Weather

def run(dsn):
    results=[];start=time.monotonic()
    def check(name,condition,detail=None):
        assert condition,f"{name}: {detail}"
        results.append({"test":name,"status":"passed","detail":detail});print("PASS",name,detail or "",flush=True)
    with psycopg.connect(dsn) as c:
        role=c.execute("SELECT current_user,has_table_privilege(current_user,'mobility.station_hour','INSERT'),has_table_privilege(current_user,'mobility.station_hour','SELECT')").fetchone()
        check("read-only database role",role[1:]==(False,True),list(role))
        a=c.execute("SELECT count(*),sum(departures) FROM mobility.station_hour").fetchone()
        check("all PostgreSQL station-hour rows and totals",a==(9071626,43931556),list(a))
        partitions=c.execute("SELECT count(*) FROM pg_inherits WHERE inhparent='mobility.station_hour'::regclass").fetchone()[0]
        check("11 monthly partitions",partitions==11,partitions)
        plan=c.execute("EXPLAIN SELECT * FROM mobility.station_hour WHERE station_id='6140.05' AND hour_local >= '2026-10-01' AND hour_local < '2026-10-02'").fetchall()
        text="\n".join(x[0] for x in plan)
        check("partition pruning and station-hour index", "station_hour_2026_10" in text and "station_hour_2026_09" not in text and "Index" in text,text)
        # The replay target features are assembled from actual preceding elapsed hours.
        samples=c.execute("SELECT station_id,hour_utc,actual,hist_gradient_boosting FROM mobility.holdout_prediction ORDER BY hour_utc,station_id LIMIT 5").fetchall()
        samples+=c.execute("SELECT station_id,hour_utc,actual,hist_gradient_boosting FROM mobility.holdout_prediction ORDER BY hour_utc DESC,station_id LIMIT 5").fetchall()
        sid,target,actual,stored=samples[0]
        history=[x[0] for x in c.execute("SELECT actual FROM mobility.cohort_hour WHERE station_id=%s AND hour_utc>=%s AND hour_utc<%s ORDER BY hour_utc",(sid,target-timedelta(hours=168),target))]
        wx=c.execute("SELECT temperature_c,precipitation_mm,snowfall_cm,wind_kmh FROM mobility.weather_hour WHERE hour_utc=%s",(target,)).fetchone()
    with TestClient(create_app(dsn)) as client:
        check("health",client.get("/health").json()["status"]=="ok")
        r=client.get("/v1/summary");d=r.json();check("summary",r.status_code==200 and int(d["accepted_departures"])==43931556 and d["stations"]==2509 and d["months"]==11,d)
        r=client.get("/v1/stations",params={"model_only":True,"limit":100});check("model station list",r.status_code==200 and len(r.json())==100)
        r=client.get("/v1/stations",params={"search":"' OR 1=1 --"});check("parameterized station search",r.status_code==200 and r.json()==[])
        r=client.get("/v1/analytics/daily");d=r.json();check("daily totals",r.status_code==200 and len(d)==334 and sum(int(x["departures"]) for x in d if x["has_records"])==43931556 and [x["day"] for x in d if not x["has_records"]]==["2026-02-23"])
        r=client.get("/v1/analytics/station-hourly",params={"station_id":sid,"start":"2026-10-01","end":"2026-10-03"});check("station-hour analytics",r.status_code==200 and 0<len(r.json()["rows"])<=48)
        r=client.get("/v1/analytics/daily",params={"start":"2026-03-01","end":"2026-01-01"});check("date request validation",r.status_code==422)
        r=client.get("/v1/analytics/weather",params={"start":"2026-10-01","end":"2026-10-02"});check("weather archive analytics",r.status_code==200 and len(r.json()["rows"])==24)
        r=client.get("/v1/analytics/subway",params={"start":"2026-03-08","end":"2026-03-09"});check("subway DST day analytics",r.status_code==200 and len(r.json()["rows"])==23)
        r=client.get("/v1/model");check("model metadata",r.status_code==200 and r.json()["model"]=="hist_gradient_boosting")
        differences=[];latencies=[]
        for station,when,actual,stored in samples:
            before=time.monotonic();r=client.get("/v1/replay",params={"station_id":station,"target":when.isoformat()});latencies.append((time.monotonic()-before)*1000)
            assert r.status_code==200,r.text
            x=r.json();assert x["actual_departures"]==actual
            differences.append(abs(x["predicted_departures"]-stored))
        check("10 replay predictions match stored backtest",max(differences)<1e-8,{"max_absolute_difference":max(differences),"median_local_testclient_ms":float(np.median(latencies))})
        payload={"station_id":sid,"target":target.isoformat(),"history":history,"weather":dict(zip(["temperature_c","precipitation_mm","snowfall_cm","wind_kmh"],wx))}
        r=client.post("/v1/forecast",json=payload)
        check("caller-supplied forecast equals replay",r.status_code==200 and abs(r.json()["predicted_departures"]-samples[0][3])<1e-8,r.json())
        r=client.post("/v1/forecast",json={**payload,"history":history[:-1]});check("reject insufficient lag history",r.status_code==422)
        r=client.post("/v1/forecast",json={**payload,"history":[-1]*168});check("reject negative counts",r.status_code==422)
        r=client.post("/v1/forecast",json={**payload,"target":"2026-10-01T12:00:00"});check("reject naive timestamps",r.status_code==422)
        r=client.post("/v1/forecast",json={**payload,"station_id":"not-known"});check("reject unknown model station",r.status_code==404)
        r=client.get("/v1/replay",params={"station_id":sid,"target":"2026-11-01T03:00:00-05:00"});check("reject DST-ambiguous history",r.status_code==409)
        r=client.get("/openapi.json");check("OpenAPI spec",r.status_code==200 and "/v1/forecast" in r.json()["paths"])
        Path("results/openapi.json").write_text(json.dumps(r.json(),indent=2))
    report={"passed":len(results),"tests":results,"elapsed_seconds":time.monotonic()-start,"test_method":"FastAPI in-process HTTP TestClient with actual PostgreSQL 16.2 and real trained model; not a public load test."}
    Path("results/api_integration.json").write_text(json.dumps(report,indent=2,default=str));print("INTEGRATION COMPLETE",len(results),flush=True)
if __name__=="__main__":run(os.environ["DATABASE_URL"])
