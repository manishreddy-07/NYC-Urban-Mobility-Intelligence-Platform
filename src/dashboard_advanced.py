"""Render standalone benchmark/explainability dashboard from executed outputs."""
import argparse,json
from pathlib import Path
import pandas as pd
def run(results,out):
    root=Path(results)
    data=json.loads((root/"metrics.json").read_text())
    data["permutation"]=pd.read_csv(root/"permutation_importance.csv").to_dict("records")
    data["shap"]=pd.read_csv(root/"shap_importance.csv").to_dict("records")
    errors=pd.read_csv(root/"error_slices.csv",dtype={"value":str}).astype(object)
    data["errors"]=errors.where(pd.notna(errors),None).to_dict("records")
    payload=json.dumps(data,allow_nan=False).replace("</","<\\/")
    template=(Path(__file__).resolve().parents[1]/"dashboard/advanced_template.html").read_text()
    Path(out).write_text(template.replace("__PAYLOAD__",payload))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--results",default="results/2026-advanced");p.add_argument("--output",required=True);a=p.parse_args();run(a.results,a.output)
