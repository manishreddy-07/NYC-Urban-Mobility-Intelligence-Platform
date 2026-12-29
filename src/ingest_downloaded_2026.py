"""Build all downloaded monthly marts; use this after download_2026."""
import argparse, concurrent.futures, hashlib,json
from pathlib import Path
from src.ingest_fast import ingest_fast

def run(raw,processed,workers):
    raw,processed=Path(raw),Path(processed)
    paths=sorted(raw.glob("2026??-citibike-tripdata.zip"))
    if not paths:raise ValueError("No monthly archives")
    def ingest(p):
        month=p.name[:4]+"-"+p.name[4:6]; out=processed/month
        if not out.exists(): ingest_fast(p,month,out)
        h=hashlib.sha256()
        with p.open("rb") as f:
            for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
        (out/"source.json").write_text(json.dumps({"file":p.name,"sha256":h.hexdigest(),"bytes":p.stat().st_size,"url":"https://s3.amazonaws.com/tripdata/"+p.name},indent=2))
        print("INGESTED",month,flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:list(pool.map(ingest,paths))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--raw",default="data/raw");p.add_argument("--processed",default="data/processed");p.add_argument("--workers",type=int,default=2);a=p.parse_args();run(a.raw,a.processed,a.workers)
