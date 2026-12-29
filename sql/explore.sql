-- Run against mobility.sqlite. All results refer to observed departures.
SELECT SUM(departures) AS total_departures, COUNT(*) AS observed_station_hours
FROM departures;

SELECT s.station_id, s.name, SUM(d.departures) AS departures
FROM departures d JOIN stations s USING (station_id)
GROUP BY s.station_id, s.name
ORDER BY departures DESC LIMIT 20;

SELECT substr(hour_local,12,2) AS hour_of_day, SUM(departures) AS departures
FROM departures GROUP BY hour_of_day ORDER BY hour_of_day;

SELECT substr(hour_local,1,10) AS date, SUM(departures) AS departures
FROM departures GROUP BY date ORDER BY date;
