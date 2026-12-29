import unittest
import numpy as np
import pandas as pd
from src.forecast import features,metrics
class ForecastTests(unittest.TestCase):
    def test_lags_only_use_past_and_isolate_stations(self):
        hours=pd.date_range("2026-01-01",periods=180,freq="h")
        rows=[]
        for i in range(2):
            for t,h in enumerate(hours):
                rows.append((str(i),h,t+1000*i,i))
        df=pd.DataFrame(rows,columns=["station_id","hour_local","actual","station_code"])
        result=features(df)
        first=result[result.station_id=="1"].iloc[0]
        self.assertEqual(first.actual,1168)
        self.assertEqual(first.lag_1,1167)
        self.assertEqual(first.lag_168,1000)
        self.assertAlmostEqual(first.mean_168,1083.5)
        self.assertEqual(len(result),24)
    def test_metrics(self):
        result=metrics([2,4],[3,2])
        self.assertEqual(result["mae"],1.5)
        self.assertAlmostEqual(result["wape"],.5)
        self.assertAlmostEqual(result["rmse"],np.sqrt(2.5))
if __name__=="__main__": unittest.main()
