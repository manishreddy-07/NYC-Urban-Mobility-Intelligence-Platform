CREATE SCHEMA IF NOT EXISTS mobility;
CREATE TABLE IF NOT EXISTS mobility.station (
    station_id text PRIMARY KEY,
    name text,
    latitude double precision CHECK(latitude BETWEEN -90 AND 90),
    longitude double precision CHECK(longitude BETWEEN -180 AND 180),
    station_code integer UNIQUE CHECK(station_code BETWEEN 0 AND 99)
);
-- Source is a local wall clock, including combined repeated fall-back hour.
CREATE TABLE IF NOT EXISTS mobility.station_hour (
    station_id text NOT NULL REFERENCES mobility.station(station_id),
    hour_local timestamp NOT NULL,
    departures integer NOT NULL CHECK(departures > 0),
    PRIMARY KEY(station_id,hour_local)
) PARTITION BY RANGE(hour_local);
CREATE INDEX IF NOT EXISTS station_hour_time_idx ON mobility.station_hour(hour_local);
CREATE TABLE IF NOT EXISTS mobility.ingestion_month (
    month date PRIMARY KEY CHECK(EXTRACT(DAY FROM month)=1),
    input_rows bigint NOT NULL CHECK(input_rows>=0),
    accepted bigint NOT NULL CHECK(accepted BETWEEN 0 AND input_rows),
    observed_station_hours bigint NOT NULL CHECK(observed_station_hours>=0),
    source_sha256 text,
    source_url text NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS mobility.daily_departures (
    day date PRIMARY KEY,
    departures bigint NOT NULL CHECK(departures>=0)
);
-- UTC elapsed-hour model panel; null means unresolved DST observation, never zero-filled.
CREATE TABLE IF NOT EXISTS mobility.cohort_hour (
    station_id text NOT NULL REFERENCES mobility.station(station_id),
    hour_utc timestamptz NOT NULL,
    actual integer CHECK(actual>=0),
    PRIMARY KEY(station_id,hour_utc)
);
CREATE TABLE IF NOT EXISTS mobility.weather_hour (
    hour_utc timestamptz PRIMARY KEY,
    temperature_c double precision NOT NULL,
    precipitation_mm double precision NOT NULL CHECK(precipitation_mm>=0),
    snowfall_cm double precision NOT NULL CHECK(snowfall_cm>=0),
    wind_kmh double precision NOT NULL CHECK(wind_kmh>=0)
);
CREATE TABLE IF NOT EXISTS mobility.holdout_prediction (
    station_id text NOT NULL REFERENCES mobility.station(station_id),
    hour_utc timestamptz NOT NULL,
    actual integer NOT NULL CHECK(actual>=0),
    last_hour double precision NOT NULL CHECK(last_hour>=0),
    frozen_q1 double precision NOT NULL CHECK(frozen_q1>=0),
    expanded_model double precision NOT NULL CHECK(expanded_model>=0),
    hist_gradient_boosting double precision NOT NULL CHECK(hist_gradient_boosting>=0),
    xgboost double precision NOT NULL CHECK(xgboost>=0),
    lightgbm double precision NOT NULL CHECK(lightgbm>=0),
    PRIMARY KEY(station_id,hour_utc)
);
-- Historical citywide MTA context, Dec 17 2025–Mar 31 2026, not used by selected model.
CREATE TABLE IF NOT EXISTS mobility.subway_hour (
    hour_utc timestamptz PRIMARY KEY,
    estimated_entries double precision NOT NULL CHECK(estimated_entries>=0)
);
