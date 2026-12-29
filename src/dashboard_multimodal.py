"""Add a model ablation and external-data provenance panel to the Q1 dashboard."""
import argparse
import html
import json
from pathlib import Path
from src.dashboard_q1 import build

LABELS={"bike_only":"Bike history only","bike_weather":"Bike + weather",
        "bike_mta":"Bike + subway","bike_weather_mta":"Bike + weather + subway"}

def render(processed, q1, multimodal, output):
    build(processed,q1,output)
    output=Path(output)
    report=json.loads((Path(multimodal)/"metrics.json").read_text())
    chosen=report["validation_selected_variant"]
    rows=[]
    for key,v in report["comparison"].items():
        t=v["test"]
        cls=' class="winner"' if key==chosen else ""
        rows.append(f'<tr{cls}><td>{html.escape(LABELS[key])}{" · Selected on validation" if key==chosen else ""}</td>'
                    f'<td class="num">{v["validation"]["mae"]:.3f}</td><td class="num">{t["mae"]:.3f}</td>'
                    f'<td class="num">{t["rmse"]:.3f}</td><td class="num">{100*t["wape"]:.1f}%</td>'
                    f'<td class="num">{v["test_mae_improvement_vs_bike_only_pct"]:+.1f}%</td></tr>')
    section=f"""<section class="section"><p class="eyebrow">External signal evaluation</p><h2>Do weather and subway ridership improve the forecasts?</h2>
    <div class="panel"><p class="muted">All four experiments share identical 100 stations, train/validation/test periods and 40,800 test observations. The selected model uses validation MAE, not test MAE.</p>
    <div class="table-wrap"><table><thead><tr><th>Model inputs</th><th class="num">Validation MAE</th><th class="num">Test MAE</th><th class="num">Test RMSE</th><th class="num">Test WAPE</th><th class="num">MAE gain vs bike-only</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
    <p class="muted">Positive MAE gain indicates improvement. MAE is counted in departures per station-hour.</p></div>
    <div class="dual full"><article class="panel"><h3>Archived weather forecasts</h3><p>Temperature, precipitation, snowfall and wind speed predicted 24 hours in advance. {report['source_manifest']['weather_hours']:,} hourly source records.</p></article>
    <article class="panel"><h3>Subway ridership</h3><p>Citywide hourly MTA subway entries, delayed by 14 days to account for weekly publication. {report['source_manifest']['mta_hours']:,} hourly source records, including lag context.</p></article></div>
    <p class="notice">The subway data is a historical revised snapshot, not a verified record of precisely what was published at each forecast time. Weather is represented by a single citywide forecast grid point.</p></section>"""
    page=output.read_text().replace("MTA and weather integration, more months, PostgreSQL, and a publicly hosted application remain future milestones.","Additional months, spatially matched subway counts, PostgreSQL, and a publicly hosted application remain future milestones.")
    page=page.replace("<h2>Forecasting performance</h2>","<h2>Bike-only forecasting benchmark</h2>")
    page=page.replace('<section class="section"><h2>Scope & limitations</h2>',section+'<section class="section"><h2>Scope & limitations</h2>')
    page=page.replace("Local-only interactive report · No external scripts or live network calls.","Additional sources: MTA Open Data (5wq4-mkjj), Open-Meteo Previous Runs API (GFS). Local-only interactive report · No external scripts or live network calls.")
    page=page.replace("2026 pilot","2026 · multimodal evaluation")
    output.write_text(page)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--processed",default="data/processed")
    p.add_argument("--q1",default="results/2026-q1")
    p.add_argument("--multimodal",default="results/2026-q1-multimodal")
    p.add_argument("--output",required=True)
    a=p.parse_args()
    render(a.processed,a.q1,a.multimodal,a.output)
