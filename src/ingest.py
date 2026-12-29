"""Stream modern Citi Bike CSVs into a local SQL station-hour demand mart."""
import argparse
import csv
import io
import json
import sqlite3
import tempfile
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

REQUIRED = {"ride_id", "started_at", "start_station_id"}
SCHEMA = """
CREATE TABLE stations (
    station_id TEXT PRIMARY KEY,
    name TEXT,
    latitude REAL,
    longitude REAL
);
CREATE TABLE departures (
    station_id TEXT NOT NULL REFERENCES stations(station_id),
    hour_local TEXT NOT NULL,
    departures INTEGER NOT NULL CHECK(departures > 0),
    PRIMARY KEY(station_id, hour_local)
);
CREATE TABLE seen_rides (ride_id TEXT PRIMARY KEY);
"""

@contextmanager
def csv_input(path):
    """Read a plain CSV or each CSV within a ZIP without extracting files."""
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            yield [(path.name, csv.DictReader(handle))]
    elif path.suffix.lower() == ".zip":
        with ZipFile(path) as archive:
            members = [n for n in archive.namelist()
                       if n.lower().endswith(".csv") and not n.startswith("__MACOSX/")]
            if not members:
                raise ValueError(f"No CSV files in {path}")
            def readers():
                for name in sorted(members):
                    with archive.open(name) as raw, io.TextIOWrapper(
                        raw, encoding="utf-8-sig", newline=""
                    ) as handle:
                        yield name, csv.DictReader(handle)
            yield readers()
    else:
        raise ValueError(f"Expected a CSV or ZIP: {path}")

def coordinate(value, minimum, maximum):
    try:
        number = float(value)
        return number if minimum <= number <= maximum else None
    except (TypeError, ValueError):
        return None

def ingest(sources, month, output_dir):
    # January pilot uses local Eastern standard time. Do not infer missing hours.
    parsed = datetime.strptime(month, "%Y-%m")
    if parsed.strftime("%Y-%m") != month:
        raise ValueError("Month must be YYYY-MM")
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"Output already exists: {output_dir}")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stats = Counter({key: 0 for key in
                     ("input_rows", "accepted", "missing_id", "invalid_time",
                      "outside_month", "duplicate_ride", "missing_coordinates")})
    with tempfile.TemporaryDirectory(dir=output_dir.parent) as temp:
        work = Path(temp) / "result"
        work.mkdir()
        db = sqlite3.connect(work / "mobility.sqlite")
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(SCHEMA)
            for source in map(Path, sources):
                with csv_input(source) as inputs:
                    for name, rows in inputs:
                        if not REQUIRED.issubset(rows.fieldnames or []):
                            raise ValueError(f"{name}: missing columns {REQUIRED-set(rows.fieldnames or [])}")
                        for row in rows:
                            stats["input_rows"] += 1
                            ride = (row.get("ride_id") or "").strip()
                            station = (row.get("start_station_id") or "").strip()
                            if not ride or not station:
                                stats["missing_id"] += 1
                                continue
                            try:
                                timestamp = datetime.fromisoformat(row.get("started_at") or "")
                                if timestamp.tzinfo is not None:
                                    raise ValueError("expected local timestamp")
                            except ValueError:
                                stats["invalid_time"] += 1
                                continue
                            if timestamp.strftime("%Y-%m") != month:
                                stats["outside_month"] += 1
                                continue
                            result = db.execute("INSERT OR IGNORE INTO seen_rides VALUES (?)", (ride,))
                            if result.rowcount != 1:
                                stats["duplicate_ride"] += 1
                                continue
                            lat = coordinate(row.get("start_lat"), -90, 90)
                            lon = coordinate(row.get("start_lng"), -180, 180)
                            if lat is None or lon is None:
                                stats["missing_coordinates"] += 1
                            db.execute("""INSERT INTO stations VALUES (?, ?, ?, ?)
                              ON CONFLICT(station_id) DO UPDATE SET
                              name=COALESCE(stations.name,excluded.name),
                              latitude=COALESCE(stations.latitude,excluded.latitude),
                              longitude=COALESCE(stations.longitude,excluded.longitude)""",
                              (station, (row.get("start_station_name") or "").strip() or None, lat, lon))
                            hour = timestamp.replace(minute=0, second=0, microsecond=0).isoformat()
                            db.execute("""INSERT INTO departures VALUES (?, ?, 1)
                              ON CONFLICT(station_id,hour_local) DO UPDATE
                              SET departures=departures+1""", (station,hour))
                            stats["accepted"] += 1
                            if stats["accepted"] % 50000 == 0:
                                db.commit()
            count = db.execute("SELECT COALESCE(SUM(departures),0) FROM departures").fetchone()[0]
            if not count:
                raise ValueError("No valid departures in selected month")
            assert count == stats["accepted"]
            # Remove trip-level identifiers from the delivered mart.
            db.execute("DROP TABLE seen_rides")
            db.commit()
            db.execute("VACUUM")
            for name, query in [
                ("station_hourly.csv", "SELECT station_id,hour_local,departures FROM departures ORDER BY station_id,hour_local"),
                ("stations.csv", "SELECT station_id,name,latitude,longitude FROM stations ORDER BY station_id")
            ]:
                with (work / name).open("w", newline="", encoding="utf-8") as handle:
                    cursor = db.execute(query)
                    writer = csv.writer(handle)
                    writer.writerow([x[0] for x in cursor.description])
                    writer.writerows(cursor)
            report = {"month": month, "sources": [Path(s).name for s in sources],
                      "time_basis": "Local clock time; no DST disambiguation",
                      "counts": dict(stats),
                      "stations": db.execute("SELECT COUNT(*) FROM stations").fetchone()[0],
                      "observed_station_hours": db.execute("SELECT COUNT(*) FROM departures").fetchone()[0]}
            (work/"quality_report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
        finally:
            db.close()
        work.rename(output_dir)
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", nargs="+", required=True)
    parser.add_argument("--month", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(ingest(args.input,args.month,args.output),indent=2))

if __name__ == "__main__":
    main()
