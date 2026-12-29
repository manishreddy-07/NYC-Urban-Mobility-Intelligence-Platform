# NYC Urban Mobility Intelligence

**Data engineering · Data science · Applied machine learning** | January–November 2026

An end-to-end, independent educational project that analyzes recorded bike departures and forecasts one-hour-ahead demand at a fixed cohort of stations.

**[Explore the public demo](https://manish-nyc-mobility-intelligence.independentluck4.chatgpt.site)** · [Local setup](docs/QUICKSTART.md) · [ML evaluation](docs/ADVANCED.md) · [API](docs/BACKEND.md) · [Interview guide](docs/INTERVIEW.md)

## Project results

| Metric | Recorded result |
|---|---:|
| Input trip records | 43,961,616 |
| Accepted departures | 43,931,556 |
| Distinct station IDs | 2,509 |
| Positive local station-hour records | 9,071,626 |
| Forecast cohort | 100 stations |
| Retrospective evaluated station-hours | 129,500 |
| Last-hour baseline MAE | 4.836 |
| Selected model MAE | 2.988 |
| MAE reduction vs baseline | 38.21% |
| Selected model WAPE | 27.16% |

MAE measures departures per station-hour, not percentage accuracy. Station selection uses Jan–Feb activity; the advanced model fits Jan–Aug, selects on September, refits Jan–Sep, and evaluates Oct–Nov. The latter period was inspected during earlier experiments: results are retrospective and do not establish prospective performance.

## System architecture

```mermaid
flowchart LR
    A[Official monthly trip archives] --> B[Chunked validation and aggregation]
    B --> C[Monthly SQLite marts]
    C --> D[PostgreSQL partitioned warehouse]
    C --> E[Station-hour panel and lag features]
    W[Archived 24h weather forecasts] --> E
    E --> F[Chronological model selection]
    F --> G[Trained HGB model]
    F --> H[Evaluated predictions and metrics]
    D --> I[FastAPI analytics and replay]
    G --> I
    H --> J[Static portfolio dashboard]
    D --> J
    I --> K[Local dashboard with inference]
```

MTA subway ridership was assessed during the Q1 ablation, but the validation-selected final model uses lagged demand and archived forecast weather, not MTA. The web export uses the equivalent monthly SQLite marts, not live database queries.

## Model benchmark

| Model | Oct–Nov MAE | RMSE | WAPE |
|---|---:|---:|---:|
| Previous-hour persistence | 4.836 | 8.105 | 43.96% |
| Frozen Q1 model | 3.326 | 5.386 | 30.23% |
| Earlier expanded model | 3.044 | 4.817 | 27.67% |
| **Histogram gradient boosting (selected)** | **2.988** | 4.743 | **27.16%** |
| XGBoost | 3.052 | 4.811 | 27.74% |
| LightGBM | 2.991 | 4.738 | 27.19% |

Validation chose histogram gradient boosting before the retrospective comparison. Permutation importance and approximate SHAP analyze model behavior on September validation data; they do not identify causal effects. See [evidence](evidence/) for the saved benchmark and backend verification.

## Run the static dashboard in under a minute

Install Python 3.12 (or any current Python 3 version for this static mode). From the project root:

```bash
python -m http.server 8080 --bind 127.0.0.1 --directory web/dist
```

Visit **http://127.0.0.1:8080/**. On Windows, double-click `start-demo.bat` instead. No Python packages, database or internet connection required after extraction.

## Run the full app with PostgreSQL and FastAPI

Use the separately supplied **complete local package** (includes processed SQLite marts, archived weather, trained model and forecast artifacts). Install Docker Desktop on Windows, start it, and run from the project root:

```powershell
Copy-Item .env.example .env
notepad .env
docker compose up --build
```

Replace both example passwords with distinct URL-safe local passwords before starting. The first import is substantial. When ready, open http://127.0.0.1:8000/app/ or http://127.0.0.1:8000/docs. Choose a station and historical time, then click **Run model using PostgreSQL + FastAPI**. The database is not exposed to the public internet. Stop with Ctrl+C, or `docker compose down` in another terminal. Docker configuration is provided but the actual Docker runtime was not exercised; the real PostgreSQL migration and FastAPI inference were tested independently.

The small GitHub package intentionally omits private local data and model files. To reproduce the full pipeline, download the official sources subject to their terms or use the separately supplied complete local package. See [extended reproduction](docs/EXTENDED.md) and [advanced modeling](docs/ADVANCED.md).

## Repository layout

    src/           Ingestion, feature engineering, modeling, dashboard export
    service/       FastAPI, PostgreSQL migration, integration checks
    sql/           SQL analytics and partitioned schema
    web/dist/      Static analysis app and derived display data
    tests/          Automated fixture tests
    evidence/       Recorded experiment and backend checks
    docs/           Setup, methodology, and interview walkthrough
    data/           Local-only input and processed data (complete package)
    results/        Local-only model artifacts (complete package)

## Data attribution and scope

- [Official Citi Bike system data](https://citibikenyc.com/system-data) and [Data Sharing Policy](https://citibikenyc.com/data-sharing-policy).
- [Open-Meteo Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api) for archived 24-hour forecast weather.
- [MTA open data](https://data.ny.gov/Transportation/MTA-Subway-Hourly-Ridership-Beginning-2025/5wq4-mkjj) for Q1 comparison/context.
- [NYC DCP borough boundaries](https://data.cityofnewyork.us/d/gthc-hcne), simplified for display.

No raw trip archives, individual trip IDs, private database credentials or stand-alone source datasets in the public GitHub package. The dashboard includes aggregated analysis and archived model results for educational display only. This project is not affiliated with, endorsed by or sponsored by the data providers. Data rights remain with the respective providers. No license to redistribute source datasets is granted here.

## Limitations

The public front end replays historical forecasts; it does not serve live bike availability or Python inference. Predictions are rolling one-hour forecasts using real prior observations. Only 100 selected stations are modeled. February 23 has no accepted data and is shown as missing in citywide charts. Unobserved station-hours are not evidence of zero latent demand; ambiguous fall-back hours are excluded from model evaluation. Future generalization and production load/security are untested.
