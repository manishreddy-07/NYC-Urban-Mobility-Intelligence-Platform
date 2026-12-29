import tempfile
import unittest
from pathlib import Path
import pandas as pd
from src.forecast_multimodal import external_features, WEATHER, MTA

class ExternalTest(unittest.TestCase):
    def test_lag_and_utc_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            hrs=pd.date_range("2026-02-20",periods=500,freq="h",tz="America/New_York")
            pd.DataFrame({"hour_local":hrs,"riders":range(len(hrs))}).to_csv(folder/"mta.csv",index=False)
            targets=hrs[400:405]
            weather=pd.DataFrame({"time":targets.tz_convert("UTC"),**{f:range(5) for f in WEATHER}})
            weather.to_csv(folder/"weather.csv",index=False)
            df=pd.DataFrame({"hour_local":targets,"station_id":"A"})
            result=external_features(df,folder)
            self.assertEqual(result.mta_lag_336.tolist(),list(range(64,69)))
            self.assertEqual(result.mta_lag_337.tolist(),list(range(63,68)))
            self.assertEqual(result.mta_mean_24_lag_336.iloc[0],52.5)
            self.assertEqual(result[WEATHER[0]].tolist(),list(range(5)))
            with self.assertRaises(ValueError):
                external_features(pd.DataFrame({"hour_local":[hrs[-1]],"station_id":"A"}),folder)

if __name__=="__main__": unittest.main()
