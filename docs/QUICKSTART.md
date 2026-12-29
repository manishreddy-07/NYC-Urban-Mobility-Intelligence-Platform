# Quick start and demonstration guide (Windows)

## Which copy to use?
- **GitHub-ready ZIP:** small, public-safe project files and interactive historical demo. Upload only this package to a repository.
- **Complete local ZIP:** same code plus the processed SQLite marts, archived weather, and evaluated model outputs. Retain it privately; do not upload it to GitHub.

Unzip either into a folder you can find, for example `C:\Projects\nyc-mobility`. Open the extracted **nyc-mobility** directory in VS Code (File → Open Folder), or use File Explorer. The commands below must be run from that directory (where README.md and compose.yaml are located).

## Option A — offline demo (fastest)
Install Python from https://www.python.org/downloads/ if necessary. In PowerShell:
```powershell
py --version
py -m http.server 8080 --bind 127.0.0.1 --directory web/dist
```
If `py` is unavailable but `python` works, substitute `python`. Or double-click `start-demo.bat`.
Open http://127.0.0.1:8080/ in your browser. Keep the command window open. Ctrl+C stops it. Do not open index.html directly: the app fetches local JSON through HTTP.

## Option B — real model inference and SQL API
Use the complete local archive. Install Docker Desktop from https://docs.docker.com/desktop/setup/install/windows-install/ and launch it. Verify `docker compose version`. On the first run:
```powershell
Copy-Item .env.example .env
notepad .env
```
Set two **different** passwords of your choice using letters, digits, underscores or hyphens. Do not share or commit .env. Save, then:
```powershell
docker compose up --build
```
Wait for the database migration and API startup. It may take several minutes or longer depending on hardware and first-time dependency downloads. Use at least several GB of free disk space. Open http://127.0.0.1:8000/health; expected database/model readiness. Then open http://127.0.0.1:8000/app/ and http://127.0.0.1:8000/docs. For a known eligible replay sample, choose Hanson Pl & Ashland Pl (4395.07), October 1, 2026, 00:00 Eastern. Archived forecast near 2.5531, observed 2. Click Run model using PostgreSQL + FastAPI to recompute using stored features. This runs the model, rather than just displaying a prediction file.

Stop with Ctrl+C; in a second terminal `docker compose down` stops/removes containers while retaining the database volume. On a later run, start with `docker compose up`. Never use `down -v` unless you intend to erase the database and reimport it.

Troubleshooting: if Docker is not running, launch Docker Desktop first. If :8080 is busy, use another port in the Python command and URL. If the API fails, use `docker compose logs db migrate api`; check data presence, .env and migration progress. Compose is configured but not runtime-tested here; the actual backend was tested with local PostgreSQL 16.2.

## GitHub and portfolio publication
1. Open GitHub and create an empty repository named `nyc-urban-mobility-intelligence` (do not add a README automatically if pushing from Git).
2. Extract the **GitHub-ready** ZIP and open precisely its inner folder in VS Code. Do not push the complete local package.
3. Install Git for Windows if needed. From the project folder:
```powershell
git init
git add .
git status
git commit -m "NYC mobility intelligence portfolio project"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/nyc-urban-mobility-intelligence.git
git push -u origin main
```
Replace YOUR_USERNAME with your actual GitHub username. Sign in when prompted. Configure Git name/email if Git requests it; use your GitHub-provided noreply address if desired.
4. The README contains the current public project demo. Optional GitHub Pages mirror: in Settings → Pages set Source to GitHub Actions. Go to Actions → Publish dashboard → Run workflow. The workflow publishes only web/dist. It is not a Python server. The expected project URL is https://YOUR_USERNAME.github.io/nyc-urban-mobility-intelligence/ after a successful run.
5. On your personal portfolio add a project card with two buttons: **Live demo** linking the public dashboard, and **Source code** linking the actual GitHub repository. You can also use the GitHub Pages mirror after it is published. Do not point interviewers to localhost.

GitHub Pages instructions: https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site

## 90-second interview demo
First show 43.93M validated records and 2,509 stations. Filter the station map by month, point out seasonal demand and missing February data. Select Hanson Pl & Ashland Pl, pick a historical date/hour, compare actual/model/persistence. Show benchmark MAE 2.988 vs baseline 4.836 (38.21% lower). Explain chronological selection and retrospective limitation. If using Docker, recompute one prediction and show Swagger endpoints and the README architecture. End by explaining how to turn the local service into an authenticated cloud-hosted API in the future. Do not claim live production inference is already deployed.
