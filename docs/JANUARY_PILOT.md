# NYC Urban Mobility Intelligence Platform

**Current milestone:** [PostgreSQL and FastAPI backend](docs/BACKEND.md) — 11 partitioned monthly marts, read-only analytics and model replay/inference. Prior [advanced ML model lab](docs/ADVANCED.md) and [seasonal extension](docs/EXTENDED.md) retained.

**Historical milestone:** January 2026 Citi Bike pilot; executed on the real user-provided NYC monthly archive. PostgreSQL, XGBoost and public deployment remain pending.

Forecast next-hour recorded departures at selected Citi Bike stations, with validated data processing, SQL analytics, reproducible model evaluation and an offline dashboard.

## Observed results
| Measure | Value |
|---|---:|
| Raw records | 1,816,391 |
| Accepted departures | 1,814,791 |
| Missing ride/station ID | 1,334 |
| Outside requested month | 266 |
| Duplicate ride IDs | 0 |
| Stations | 2,207 |
| Observed positive station-hours | 573,504 |

Peak daily activity: January 8 (106,575 departures); lowest: January 25 (3,052). Peak hour of day across the month: 17:00 (162,804 departures). These are descriptive results, not causal findings.

## Train/validation/test

Select the 100 highest-volume stations with at least one departure every training day **using only January 1–21 data**. Reindex their local station-hour grids and interpret unobserved hours as zero recorded departures, not evidence of availability. A 168-hour lag warm-up leaves 33,600 training rows, 9,600 validation rows and 14,400 test rows. Training: January 8–21 after warm-up; validation: January 22–25; held-out test: January 26–31. Choose between two fixed hyperparameter candidates by validation MAE and refit the selected model on train + validation before reporting test results. Use actual prior observations for rolling one-hour-ahead forecasting; these are not 6-day-ahead predictions.

| Model | Test MAE | Test RMSE | Test WAPE |
|---|---:|---:|---:|
| Previous hour | 1.315 | 2.135 | 75.63% |
| Same hour last week | 4.693 | 7.223 | 269.87% |
| Histogram gradient boosting (Poisson) | 1.304 | 1.956 | 74.97% |

The model improves MAE by 0.87% versus the previous-hour baseline. The late-month demand drop makes the test a difficult distribution-shift case. Relative errors are high, so this is a credible pilot, not a production-ready model. No causal explanation of the drop is claimed.

## Reproduce
Python 3.12 was used. Open the folder and run from its root. On Windows, use `py` instead of `python` if necessary.

1. Download NYC January 2026 (not JC/Jersey City) from [Citi Bike System Data](https://citibikenyc.com/system-data). Review the dataset use policy. Save the archive as `data/raw/202601-citibike-tripdata.zip`. Raw trip data are not included.
2. Set up the dependencies:
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```
3. The private milestone archive contains the completed outputs. To reproduce without overwriting them, use these fresh paths:
```bash
python -m src.ingest --input data/raw/202601-citibike-tripdata.zip --month 2026-01 --output data/processed/reproduced-2026-01
python -m src.forecast --db data/processed/reproduced-2026-01/mobility.sqlite --month 2026-01 --output results/reproduced-2026-01 --stations 100
python -m src.dashboard --processed data/processed/reproduced-2026-01 --results results/reproduced-2026-01 --output dashboard/reproduced.html
```
4. Open `dashboard/NYC_Mobility_Dashboard.html` in a browser for the already-generated, self-contained report. Select a station to explore test predictions.
5. Run `sql/explore.sql` against `data/processed/2026-01/mobility.sqlite` in SQLite.

## Architecture
```
Citi Bike monthly ZIP
      → streaming CSV validation + ride-ID deduplication
      → SQL data mart (stations, hourly departures)
      → SQL descriptive analytics
      → leakage-aware active station selection + lag features
      → chronological validation and baseline comparison
      → test predictions, metrics, interactive offline dashboard
```
Station IDs are preserved as text. The mart excludes raw ride IDs. Raw archives and processed outputs should not be committed to a public repo without checking the provider's data use terms. For January, timestamps are local Eastern standard time. DST months require careful handling of repeated/nonexistent hours before expansion. Station metadata is first available value per field.

## Next milestones
- Integrate additional 2026 months and use longer training/validation/test windows.
- Add MTA station-complex ridership from [NY Open Data](https://data.ny.gov/Transportation/MTA-Subway-Hourly-Ridership-Beginning-2025/5wq4-mkjj) as a distinct mobility signal; avoid conflating subway boardings with bike trips.
- Add weather forecasts or lagged weather (from [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api)), avoiding use of future realized weather at prediction time.
- Migrate staging to PostgreSQL, evaluate XGBoost against strong baselines, quantify error under distribution shift, deploy an interactive website, and prepare portfolio documentation.

## Interactive dashboard
See [Phase 7 web application](docs/WEB.md).
