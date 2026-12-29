# Q1 2026 external-signal experiment

## Data engineering
- Citi Bike monthly station-hour marts: 5,981,588 raw trips; 5,976,627 validated departures, 2,239 stations.
- [Open-Meteo Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api): GFS Seamless, 2,184 hourly forecasts (UTC January 1 through April 1 inclusive); 24-hour fixed lead, temperature (°C), precipitation (mm), snowfall (cm), wind (km/h). One grid location near NYC, not station-specific measurements. Attribution: Open-Meteo and NOAA GFS.
- [MTA Subway Hourly Ridership: Beginning 2025](https://data.ny.gov/Transportation/MTA-Subway-Hourly-Ridership-Beginning-2025/5wq4-mkjj): 2,519 aggregated hourly citywide subway entries from December 17 through March 31 (includes lag context). Source estimate, all fare classes, subway mode only. Query is grouped server-side by timestamp and intentionally excludes other modes.
- API response JSON, SHA-256 checksums, queries, UTC retrieval date, units and normalized CSVs in data/external. All expected hours were returned, including the 23-hour spring-forward day.
- Weather UTC timestamps are converted to America/New_York; MTA local timestamps are localized with DST validation. Many-to-one joins preserve the model panel's row count; all external features are present on the common feature-ready rows.
- MTA features use 336/337 elapsed-hour lag and trailing 24-hour mean ending 336 hours prior. Dataset publishes weekly; 14 days is an assumed reporting buffer, not proof of publication history. Historical revised totals are not point-in-time snapshots.

## ML experiment
Same 100 stations, chronological train/validation/test split, bike lag features and hyperparameter budget as the bike-only benchmark. Train Jan 8–Feb 28; validation Mar 1–14; test Mar 15–31. Four configurations selected individually by validation MAE; feature set selected on validation before refitting and scoring test. Q1 test was already reported in the previous experiment, so this is an incremental benchmark, not an independent new holdout. Confirm on future months before production use.

| Feature set | Validation MAE | Test MAE | Test RMSE | Test WAPE | MAE gain vs bike-only |
|---|---:|---:|---:|---:|---:|
| Bike only | 2.968 | 2.841 | 4.464 | 32.92% | 0.00% |
| Bike + weather (selected) | 2.946 | 2.815 | 4.419 | 32.61% | +0.92% |
| Bike + subway | 3.097 | 2.995 | 4.813 | 34.70% | -5.42% |
| Bike + weather + subway | 3.006 | 2.938 | 4.677 | 34.03% | -3.40% |

The selected histogram gradient boosting Poisson model reduces MAE by 32.72% relative to the previous-hour persistence baseline (4.184) and by 0.92% relative to the bike-only boosting model. It is not established that the small weather gain generalizes to a different season. Citywide subway data may be too coarse; a future experiment should join individual bike stations to nearby subway complexes and use publication-safe inputs. All predictions are rolling one-hour-ahead, with past observed bike starts available.

## Reproduce
From the repository root (processed Q1 databases are included in the private bundle):
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
# Included cached source responses can be reused offline.
python -m src.fetch_external --output data/external
python -m src.forecast_multimodal --output results/reproduced-multimodal
python -m src.dashboard_multimodal --multimodal results/reproduced-multimodal --output dashboard/reproduced-multimodal.html
```
The selected model artifact and all variant predictions are in results/2026-q1-multimodal. The dashboard includes the unchanged bike-only benchmark and the new feature ablation. It has no live network dependencies. Six unit tests pass; browser visual testing remains pending.

## Next steps
Evaluate on subsequent 2026 months, location-matched subway features, additional model benchmarks, PostgreSQL and API/dashboard deployment. Do not report these as implemented yet.
