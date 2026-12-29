"""Read-only analytics API and trained-model forecast/replay endpoints."""
from contextlib import asynccontextmanager,contextmanager
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo
import json,os,time
import numpy as np
import pandas as pd
import joblib
import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI,HTTPException,Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field,field_validator
from src.model_input import input_frame,COLS

ROOT=Path(__file__).resolve().parents[1]
NY=ZoneInfo("America/New_York")
UTC=timezone.utc
COUNT=Annotated[int,Field(strict=True,ge=0,le=100000)]
class Weather(BaseModel):
    model_config=ConfigDict(extra="forbid",allow_inf_nan=False)
    temperature_c:float=Field(ge=-80,le=60)
    precipitation_mm:float=Field(ge=0,le=500)
    snowfall_cm:float=Field(ge=0,le=500)
    wind_kmh:float=Field(ge=0,le=350)
class ForecastRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    station_id:str=Field(min_length=1,max_length=64)
    target:datetime
    history: list[COUNT]=Field(min_length=168,max_length=168,description="168 consecutive previous elapsed-hour counts, oldest first; excludes target")
    weather:Weather
    @field_validator("target")
    @classmethod
    def validate_target(cls,v):
        return aware_hour(v)
def aware_hour(v):
    if v.tzinfo is None or v.utcoffset() is None or v.minute or v.second or v.microsecond:raise ValueError("Use timezone-aware whole-hour timestamp")
    t=v.astimezone(UTC)
    if t.minute:raise ValueError("Timestamp must align with an elapsed UTC hour")
    return t

def feature_row(code,target,history,weather):
    t=aware_hour(target).astimezone(NY);h=np.asarray(history,dtype=float)
    if len(h)!=168 or not np.isfinite(h).all() or (h<0).any():raise ValueError("168 valid past observations required")
    v={"station_code":code,"hour_sin":np.sin(2*np.pi*t.hour/24),"hour_cos":np.cos(2*np.pi*t.hour/24),"day_of_week":t.weekday(),"weekend":int(t.weekday()>=5)}
    v.update({f"lag_{k}":float(h[-k]) for k in (1,2,24,168)})
    v.update({f"mean_{k}":float(h[-k:].mean()) for k in (3,24,168)})
    v.update(dict(zip(COLS[-4:],[weather.temperature_c,weather.precipitation_mm,weather.snowfall_cm,weather.wind_kmh])))
    return pd.DataFrame([v],columns=COLS)

def create_app(dsn=None,model_path=None):
    model_path=Path(model_path or ROOT/"results/2026-advanced/model.joblib")
    @asynccontextmanager
    async def lifespan(app):
        artifact=joblib.load(model_path) # trusted locally trained artifact
        if artifact["feature_names"]!=COLS:raise RuntimeError("Model feature schema mismatch")
        app.state.artifact=artifact;app.state.station_codes={s:i for i,s in enumerate(artifact["station_ids"])}
        app.state.dsn=dsn or os.getenv("DATABASE_URL")
        if not app.state.dsn:raise RuntimeError("Set DATABASE_URL")
        app.state.model_metrics=json.loads((model_path.parent/"metrics.json").read_text())
        yield
    app=FastAPI(title="NYC Urban Mobility Intelligence API",version="1.0.0",description="Historical analytics and rolling one-hour bike departure forecasts. Not a live data feed.",lifespan=lifespan)
    @contextmanager
    def db():
        try:
            with psycopg.connect(app.state.dsn,connect_timeout=3,row_factory=dict_row) as c:
                c.execute("SET TRANSACTION READ ONLY");c.execute("SET LOCAL statement_timeout = '5s'")
                yield c
        except psycopg.Error:
            raise HTTPException(503,"Database temporarily unavailable") from None
    def verify_station(sid):
        code=app.state.station_codes.get(sid)
        if code is None:raise HTTPException(404,"Station not in the model's fixed 100-station cohort")
        return code
    def run_forecast(sid,target,history,weather):
        code=verify_station(sid);artifact=app.state.artifact
        x=feature_row(code,target,history,weather)
        pred=float(max(0,artifact["model"].predict(input_frame(x,artifact["family"]))[0]))
        return {"station_id":sid,"target_utc":target.astimezone(UTC),"target_local":target.astimezone(NY),"predicted_departures":pred,"model":artifact["family"],"model_version":"2026-advanced-v1","horizon_hours":1}
    def date_window(start,end,max_days):
        if end<=start or (end-start).days>max_days:raise HTTPException(422,f"Require start < end and at most {max_days} days (end exclusive)")
        if start<date(2026,1,1) or end>date(2026,12,1):raise HTTPException(422,"Historical data covers Jan–Nov 2026")
    @app.get("/health")
    def health():
        with db() as c:c.execute("SELECT 1").fetchone()
        return {"status":"ok","database":"postgresql","model_loaded":True}
    @app.get("/v1/summary")
    def summary():
        with db() as c:
            r=c.execute("SELECT count(*) AS months,sum(input_rows) AS raw_records,sum(accepted) AS accepted_departures,sum(observed_station_hours) AS observed_station_hours,min(month) AS first_month,max(month) AS last_month FROM mobility.ingestion_month").fetchone()
            s=c.execute("SELECT count(*) AS stations,count(station_code) AS model_stations FROM mobility.station").fetchone()
        return {**r,**s}
    @app.get("/v1/stations")
    def stations(search:Annotated[str,Query(max_length=80)]="",model_only:bool=False,limit:Annotated[int,Query(ge=1,le=500)]=100,offset:Annotated[int,Query(ge=0,le=10000)]=0):
        with db() as c:
            return c.execute("""SELECT station_id,name,latitude,longitude,station_code IS NOT NULL AS model_station FROM mobility.station
                   WHERE (%s=false OR station_code IS NOT NULL) AND (station_id ILIKE %s OR name ILIKE %s) ORDER BY station_id LIMIT %s OFFSET %s""",(model_only,"%"+search+"%","%"+search+"%",limit,offset)).fetchall()
    @app.get("/v1/analytics/daily")
    def daily(start:date=date(2026,1,1),end:date=date(2026,12,1)):
        date_window(start,end,334)
        with db() as c:return c.execute("SELECT d::date AS day,a.departures,(a.day IS NOT NULL) AS has_records FROM generate_series(%s::date,%s::date-1,'1 day') d LEFT JOIN mobility.daily_departures a ON a.day=d::date ORDER BY d",(start,end)).fetchall()
    @app.get("/v1/analytics/station-hourly")
    def hourly(station_id:Annotated[str,Query(min_length=1,max_length=64)],start:date,end:date):
        date_window(start,end,31)
        with db() as c:
            if not c.execute("SELECT 1 FROM mobility.station WHERE station_id=%s",(station_id,)).fetchone():raise HTTPException(404,"Unknown station")
            return {"station_id":station_id,"time_basis":"local wall clock; positive observed hours only; fall-back hour combined","rows":c.execute("SELECT hour_local,departures FROM mobility.station_hour WHERE station_id=%s AND hour_local >= %s AND hour_local < %s ORDER BY hour_local",(station_id,start,end)).fetchall()}
    @app.get("/v1/analytics/weather")
    def weather_history(start:date,end:date):
        date_window(start,end,31)
        lo=datetime.combine(start,datetime.min.time(),NY);hi=datetime.combine(end,datetime.min.time(),NY)
        with db() as c:
            return {"source":"archived GFS forecasts at 24h lead","rows":c.execute("SELECT * FROM mobility.weather_hour WHERE hour_utc >= %s AND hour_utc < %s ORDER BY hour_utc",(lo,hi)).fetchall()}
    @app.get("/v1/analytics/subway")
    def subway_history(start:date,end:date):
        if not date(2025,12,17)<=start<end<=date(2026,4,1) or (end-start).days>31:raise HTTPException(422,"Subway context covers Dec 17 2025–Mar 31 2026; max 31 days")
        lo=datetime.combine(start,datetime.min.time(),NY);hi=datetime.combine(end,datetime.min.time(),NY)
        with db() as c:
            return {"source":"MTA citywide estimated subway entries, retrospective only","rows":c.execute("SELECT * FROM mobility.subway_hour WHERE hour_utc >= %s AND hour_utc < %s ORDER BY hour_utc",(lo,hi)).fetchall()}
    @app.get("/v1/model")
    def model():
        m=app.state.model_metrics
        return {"model":m["selected_family"],"config":m["selected_config"],"features":m["feature_names"],"holdout_scores":m["holdout_scores"],"test_rows":m["test_rows"],"protocol":m["protocol"]}
    @app.post("/v1/forecast")
    def forecast(request:ForecastRequest):
        return {**run_forecast(request.station_id,request.target,request.history,request.weather),"mode":"caller-supplied history and weather forecast; not live data"}
    @app.get("/v1/replay")
    def replay(station_id:Annotated[str,Query(min_length=1,max_length=64)],target:datetime):
        verify_station(station_id)
        try:t=aware_hour(target)
        except ValueError as e:raise HTTPException(422,str(e))
        if not datetime(2026,10,1,tzinfo=NY)<=t<datetime(2026,12,1,tzinfo=NY):raise HTTPException(422,"Replay only supports Oct–Nov 2026 holdout")
        with db() as c:
            history=c.execute("SELECT hour_utc,actual FROM mobility.cohort_hour WHERE station_id=%s AND hour_utc >= %s AND hour_utc < %s ORDER BY hour_utc",(station_id,t-timedelta(hours=168),t)).fetchall()
            wx=c.execute("SELECT temperature_c,precipitation_mm,snowfall_cm,wind_kmh FROM mobility.weather_hour WHERE hour_utc=%s",(t,)).fetchone()
            scored=c.execute("SELECT actual,hist_gradient_boosting FROM mobility.holdout_prediction WHERE station_id=%s AND hour_utc=%s",(station_id,t)).fetchone()
        if len(history)!=168 or any(r["actual"] is None or r["hour_utc"]!=t-timedelta(hours=168-i) for i,r in enumerate(history)) or wx is None or scored is None:
            raise HTTPException(409,"No complete eligible historical holdout sample (including DST or missing observations)")
        result=run_forecast(station_id,t,[r["actual"] for r in history],Weather(**wx))
        # For evaluation display only; actual target and stored prediction are never model inputs.
        return {**result,"actual_departures":scored["actual"],"stored_prediction":scored["hist_gradient_boosting"],"mode":"historical replay; weather forecast archived at 24h lead"}
    web=ROOT/"web"/"dist"
    if web.is_dir():
        app.mount("/app",StaticFiles(directory=web,html=True),name="dashboard")
    return app
app=create_app()
