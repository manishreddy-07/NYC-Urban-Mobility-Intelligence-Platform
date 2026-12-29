# Interactive web application (Phase 7)
The public static demo includes real aggregate daily and station-month counts, 100 station forecast archives (129,500 rows), model metrics and permutation importance. Map geometry comes from NYC Department of City Planning's 26c borough boundaries (https://data.cityofnewyork.us/d/gthc-hcne) simplified to ~0.00015-degree tolerance. Station points are the latest available metadata from each monthly source. The public demo never connects to an exposed database or runs the Python model.

## Local usage
Use the complete local package for backend operation; the GitHub-ready package supports the public-style static demo.
Start the existing PostgreSQL/FastAPI stack per docs/BACKEND.md; browse http://localhost:8000/app/ and select a forecast station, date and eligible hour. The local-only button calls GET /v1/replay and recomputes the model prediction from archived feature inputs. This is historical inference, not live predictions.
For a static preview: python -m http.server 8080 --directory web/dist
To regenerate aggregate snapshot with available processed datasets: python src/export_web.py web/dist/data
The exporter does not replace the borough geometry file.

Published public read-only snapshot: https://manish-nyc-mobility-intelligence.independentluck4.chatgpt.site
