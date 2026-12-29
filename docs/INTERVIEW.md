# NYC Urban Mobility Intelligence — interview preparation

## 30-second explanation
This educational project analyzes NYC bike-share demand and forecasts the next hour of recorded departures at 100 stations. It cleans and aggregates 43.96 million raw 2026 records into SQLite marts and a partitioned PostgreSQL warehouse. It evaluates persistence, histogram gradient boosting, XGBoost and LightGBM using time-ordered splits. The September-selected histogram model attained 2.988 MAE on 129,500 retrospective observations, a 38.21% improvement over the last-hour baseline. FastAPI serves historical analytics and model replay locally; the public dashboard presents archived results.

## Concepts to understand before using resume bullets
| Topic | Explanation |
|---|---|
| ETL | Read monthly trip ZIPs in chunks, filter invalid records and within-month duplicates, then group by station and hour. |
| SQL design | Station dimension, monthly partitioned station-hour fact table, daily aggregate and UTC keyed modeling tables. Partition pruning helps date-range queries. |
| Feature engineering | Prior hour, day/week lags and rolling means computed from prior observations, calendar cyclic encoding, station code and 24h-ahead archived weather. |
| Chronological split | Train Jan–Aug, choose on September, refit Jan–Sep, compare Oct–Nov. Random split risks leakage from time dependence. |
| Persistence | A one-hour-ahead baseline predicts the last observed count. A model must beat this meaningful baseline. |
| HGB | Groups values into histogram bins and sequentially fits corrective decision trees, using a Poisson objective for counts. |
| MAE / RMSE / WAPE | Average absolute error, root mean squared error (penalizes large misses), and sum absolute error divided by total observed departures. |
| Explainability | Permutation importance measures change in validation MAE when shuffled; approximate SHAP explains model output on log scale, not causation. |
| Backend | FastAPI validates input; PostgreSQL retrieves historical observations, and the model predicts from prior features only. |
| Deployment | Static public app is a historical showcase. Full local backend recomputes a forecast. A secure public backend would require separate hosting. |

## Questions to practice
1. Why aggregate raw trips? To create a station-hour prediction target, reduce storage and make time-series queries efficient.
2. Why only 100 stations? Controlled, repeatable modeling cohort chosen on early history; citywide EDA uses all stations.
3. What prevents leakage? Historical lags, archived forecast rather than realized future weather, early cohort selection, chronological train/validation.
4. Why not choose LightGBM from RMSE? Model selection used September MAE; the final comparison is an evaluation, not a tuning input.
5. Why is October–November retrospective? The period was examined in an earlier run, so an untouched future month is needed for independent evaluation.
6. How do you handle daylight saving and missing data? Use UTC elapsed hours for modeling; drop ambiguous repeated-hour records and affected lag windows. Citywide missing February 23 remains null, not zero. Recorded starts and latent demand are different.
7. How do you scale it? Partition by date, batch COPY, read-only role, indexed station-hour lookups; for production use monitoring, authentication, rate limiting and load testing.
8. How do you know API inference is correct? Replay samples match archived trained-model predictions; integration checks validate counts and access restrictions.
9. Is the public app making real-time predictions? No, it presents retrospective archived predictions; inference is supported by the local service using supplied or historical features.
10. What comes next? Fresh forward-period test, drift monitoring, more stations, availability/weather feed ingestion, secure API hosting.

## Resume-ready project description (use after reviewing and understanding the work)
**NYC Urban Mobility Intelligence | Python, SQL, PostgreSQL, scikit-learn, XGBoost, LightGBM, FastAPI**

- Engineered a chunked ETL pipeline to validate 43.96M bike-trip records and aggregate 43.93M accepted departures into 9.07M station-hour observations across 2,509 stations.
- Benchmarked time-series models with chronological validation and lagged demand/weather features, achieving 2.988 MAE (38.21% lower than persistence) on 129,500 retrospective station-hours.
- Developed a partitioned PostgreSQL data mart, FastAPI analytics/model replay service, and publicly accessible interactive geospatial dashboard with historical demand and forecast evaluation.

These are verified project outputs, not prospective results; use wording consistent with your own involvement and be ready to demonstrate the code.
