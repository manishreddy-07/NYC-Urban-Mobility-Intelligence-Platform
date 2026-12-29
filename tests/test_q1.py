import unittest
import pandas as pd
from src.forecast_q1 import START,END,TZ
from src.forecast import features
class DSTTest(unittest.TestCase):
    def test_spring_forward_elapsed_hours(self):
        hours=pd.date_range(START,END,freq="h",inclusive="left")
        self.assertEqual(len(hours),90*24-1)
        self.assertFalse(((hours.month==3)&(hours.day==8)&(hours.hour==2)).any())
        df=pd.DataFrame({"station_id":"test","hour_local":hours,
                         "actual":range(len(hours)),"station_code":0})
        result=features(df)
        row=result[(result.hour_local.dt.month==3)&(result.hour_local.dt.day==8)&(result.hour_local.dt.hour==3)].iloc[0]
        self.assertEqual(row.actual-row.lag_1,1)
        self.assertEqual(row.actual-row.lag_168,168)
if __name__=="__main__": unittest.main()
