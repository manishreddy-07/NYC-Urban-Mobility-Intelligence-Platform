"""Build a portable seasonal backtest dashboard from verified experiment outputs."""
import argparse,json
from pathlib import Path
import pandas as pd

def run(results,out):
    r=Path(results); data=json.loads((r/"metrics.json").read_text())
    daily=pd.read_csv(r/"daily_departures.csv").to_dict("records")
    monthly=pd.read_csv(r/"monthly_quality.csv").to_dict("records")
    payload={"report":data,"daily":daily,"monthly":monthly}
    template=(Path(__file__).resolve().parents[1]/"dashboard/extended_template.html").read_text()
    Path(out).write_text(template.replace("__PAYLOAD__",json.dumps(payload,allow_nan=False).replace("</","<\\/")),encoding="utf8")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--results",default="results/2026-extended");p.add_argument("--output",required=True);a=p.parse_args();run(a.results,a.output)
