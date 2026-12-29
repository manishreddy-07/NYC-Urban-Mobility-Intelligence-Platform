"""Shared inference feature order and native categorical adapter; no training-only dependencies."""
import pandas as pd
from src.forecast import FEATURES
from src.forecast_multimodal import WEATHER
COLS=FEATURES+WEATHER

def input_frame(df,family):
    x=df[COLS].copy()
    if family in {"xgboost","lightgbm"}:
        x["station_code"]=pd.Categorical(x.station_code,categories=list(range(100)))
    return x
