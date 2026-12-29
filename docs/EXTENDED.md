# NYC Mobility Intelligence: January–November 2026

## Scope
Official Citi Bike archive listing inspected on December 28, 2026. January–November were available; December was not yet listed. Eight additional monthly ZIPs were downloaded (April–November) and byte lengths checked against the published listing. January–March are the original validated marts. The extended package retains per-month SQLite marts, quality reports, source checksums and aggregated cohort records, not the ~5.3 GiB of new raw archives or duplicate station-hour CSV exports. Original trip IDs are not retained.

## Data design
- Chunked pandas ingestion (250,000 rows per chunk), validated against the original row-at-a-time ingestion with an automated fixture; monthly deduplication of ride IDs, validation of time and station keys, coordinate normalization and SQL upsert of station-hour aggregates.
- Same 100 stations selected using January–February activity; use actual preceding demand observations in rolling one-hour forecasts. Missing recorded starts are zero, but station outages/unmet demand are not observed.
- All hourly archived weather forecasts have a 24-hour lead; forecasts for December 1 UTC cover November 30 local time. No later-month MTA feature update: Q1's validation selected weather without citywide MTA.
- November fall-back repeated local hour is not distinguishable in the source; both actual physical hours are marked unknown in the cohort. Lag-dependent station-hours are also excluded from model scoring; daily totals retain all accepted trip counts.
- No cross-month trip ID deduplication: the date filter assigns trips to their own source month; duplicates are detected within each monthly input.

## Evaluation design
The Q1 weather model is frozen; each subsequent month is an out-of-period backtest. For the expanded model, fit using January–August, measure September validation, refit using January–September, and score October–November. Both models use the same feature set and hyperparameters selected in the earlier Q1 experiment. October–November is not used to tune/refit the expanded model. These are retrospective tests, not prospective deployment performance.

## Reproduction
From repository root, first install requirements. The bundled SQLite marts make the evaluated experiment reproducible without downloading the large raw data again.
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m src.forecast_extended --output results/reproduced-extended
python -m src.dashboard_extended --results results/reproduced-extended --output dashboard/reproduced-extended.html
```
For a clean rebuild from original official archives:
```bash
python -m src.download_2026 --start 202601 --end 202611
python -m src.ingest_downloaded_2026 --processed data/rebuild --workers 2
python -m src.fetch_weather_extended
python -m src.forecast_extended --processed data/rebuild --output results/rebuilt-extended
```
The prior frozen Q1 model is included in results/2026-q1-multimodal/model.joblib (do not load unknown third-party joblib files). Data source URLs and SHA-256 hashes for January–March are in results/2026-q1/source_manifest.json; later hashes in the monthly source.json files. Weather raw responses and query/checksum metadata are under data/external/extended.

Sources: [Citi Bike System Data](https://citibikenyc.com/system-data), [official archive](https://s3.amazonaws.com/tripdata/index.html), [Open-Meteo Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api) (NOAA GFS forecasts).

## Executed results
- 43,961,616 raw records, 43,931,556 accepted departures, 2,509 distinct stations, 9,071,626 positive local station-hour aggregates.
- 566,300 training, 72,000 September validation, 638,300 refit and 129,500 October–November test samples.
- 1,456 selected-station departures at ambiguous fall-back wall-clock hours excluded from ML; daily analytics retain them.

| Model | MAE | RMSE | WAPE |
|---|---:|---:|---:|
| last_hour | 4.836 | 8.105 | 43.96% |
| frozen_q1 | 3.326 | 5.386 | 30.23% |
| expanded_model | 3.044 | 4.817 | 27.67% |

Expanded model: 37.06% lower MAE than persistence; 8.49% lower MAE than frozen Q1 model. Frozen Q1 beats persistence on each of April–November, with month-by-month MAE gains ranging 25.6%–33.9%.

Eight automated tests pass. Dashboard JavaScript and DOM smoke test pass (11 monthly rows, seasonal comparison, holdout table and month selector); visual browser verification was blocked by missing Chromium executable.
