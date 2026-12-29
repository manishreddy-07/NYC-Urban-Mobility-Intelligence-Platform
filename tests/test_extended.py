import tempfile,unittest,zipfile,sqlite3
from pathlib import Path
import pandas as pd
from src.ingest import ingest
from src.ingest_fast import ingest_fast
from src.forecast_extended import make_panel
from src.forecast_q1 import TZ
class Extended(unittest.TestCase):
    def test_fast_equivalence(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); z=p/'rides.zip'
            content="ride_id,started_at,start_station_id,start_station_name,start_lat,start_lng\nr1,2026-04-01 04:35:01,123,Station,40.7,-74\nr2,2026-04-01 04:45:00,123,Station,40.7,-74\nr1,2026-04-01 04:35:01,123,Station,40.7,-74\nr3,2026-03-01 00:00:00,123,Station,40.7,-74\nr4,bad,123,Station,40.7,-74\n"
            with zipfile.ZipFile(z,'w') as f:f.writestr('trips.csv',content)
            a=ingest([z],"2026-04",p/'old');b=ingest_fast(z,"2026-04",p/'new',chunksize=2)
            self.assertEqual(a["counts"],b["counts"])
            for table in ('stations','departures'):
                with sqlite3.connect(p/'old/mobility.sqlite') as db: expected=db.execute('SELECT * FROM '+table).fetchall()
                with sqlite3.connect(p/'new/mobility.sqlite') as db: actual=db.execute('SELECT * FROM '+table).fetchall()
                self.assertEqual(expected,actual)
    def test_fall_back_is_unknown(self):
        s=pd.Timestamp("2026-11-01",tz=TZ);e=pd.Timestamp("2026-11-02",tz=TZ)
        d=pd.DataFrame({"station_id":["x","x"],"hour_local":["2026-11-01T01:00:00","2026-11-01T02:00:00"],"departures":[9,3]})
        p,dropped,hours=make_panel(d,["x"],s,e)
        self.assertEqual((len(p),dropped,hours),(25,9,2))
        self.assertEqual(p.actual.isna().sum(),2)
        self.assertEqual(p.actual.sum(),3)
