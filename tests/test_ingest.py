import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from src.ingest import ingest

HEADER = "ride_id,started_at,start_station_id,start_station_name,start_lat,start_lng\n"
class PipelineTest(unittest.TestCase):
    def test_multi_csv_zip_and_validation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            source = path / "synthetic.zip"
            with ZipFile(source,"w") as z:
                z.writestr("a.csv",HEADER+
                    "a,2025-01-02 08:12:00,001,Test,40.7,-73.9\n"
                    "b,2025-01-02 08:50:00,001,Test,40.7,-73.9\n"
                    "c,bad,001,Test,40.7,-73.9\n")
                z.writestr("b.csv",HEADER+
                    "a,2025-01-02 08:12:00,001,Test,40.7,-73.9\n"
                    "d,2025-02-02 09:00:00,001,Test,40.7,-73.9\n"
                    "e,2025-01-02 09:00:00,,Test,40.7,-73.9\n"
                    "f,2025-01-02 09:00:00,002,Other,,\n")
            out=path/"processed"
            report=ingest([source],"2025-01",out)
            self.assertEqual(report["counts"]["input_rows"],7)
            for key in ["duplicate_ride","outside_month","missing_id","invalid_time","missing_coordinates"]:
                self.assertEqual(report["counts"][key],1)
            self.assertEqual(report["counts"]["accepted"],3)
            with sqlite3.connect(out/"mobility.sqlite") as db:
                self.assertEqual(db.execute("SELECT * FROM departures ORDER BY station_id").fetchall(),
                  [("001","2025-01-02T08:00:00",2),("002","2025-01-02T09:00:00",1)])
                self.assertNotIn("seen_rides",[r[0] for r in db.execute("SELECT name FROM sqlite_master")])
            with self.assertRaises(FileExistsError):
                ingest([source],"2025-01",out)
    def test_invalid_schema_leaves_no_output(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)
            source=path/"bad.csv"
            source.write_text("wrong\nvalue\n")
            with self.assertRaises(ValueError):
                ingest([source],"2025-01",path/"out")
            self.assertFalse((path/"out").exists())

if __name__ == "__main__":
    unittest.main()
