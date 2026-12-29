import unittest
from datetime import datetime,timezone,timedelta
import numpy as np
import pandas as pd
from pydantic import ValidationError
from service.api import feature_row, ForecastRequest, Weather
from src.forecast import features, FEATURES
from src.forecast_q1 import TZ
class ServiceFeatures(unittest.TestCase):
    def test_inference_parity_across_spring_dst(self):
        target=pd.Timestamp("2026-03-08T03:00:00",tz=TZ)
        hours=pd.date_range(end=target,periods=169,freq="h")
        history=[i%19 for i in range(168)]
        frame=pd.DataFrame({"station_id":"s","station_code":1,"actual":history+[999],"hour_local":hours})
        expected=features(frame).iloc[-1]
        actual=feature_row(1,target.to_pydatetime(),history,Weather(temperature_c=3,precipitation_mm=0,snowfall_cm=0,wind_kmh=10)).iloc[0]
        np.testing.assert_allclose(actual[FEATURES].astype(float),expected[FEATURES].astype(float),rtol=0,atol=1e-12)
    def test_forecast_input_rejects_missing_offset(self):
        payload=dict(station_id="s",target="2026-10-01T12:00:00",history=[0]*168,weather=dict(temperature_c=0,precipitation_mm=0,snowfall_cm=0,wind_kmh=0))
        with self.assertRaises(ValidationError):ForecastRequest.model_validate(payload)
    def test_forecast_input_rejects_extra_fields(self):
        with self.assertRaises(ValidationError):Weather(temperature_c=0,precipitation_mm=0,snowfall_cm=0,wind_kmh=0,foo=1)
