"""Fetch listed 2026 Citi Bike ZIP archives, verifying byte counts and using atomic downloads."""
import argparse, concurrent.futures as cf, urllib.request as u, xml.etree.ElementTree as ET, pathlib, json,time, shutil
BASE='https://s3.amazonaws.com/tripdata'
def run(raw,start,end,workers):
    root=pathlib.Path(raw);root.mkdir(parents=True,exist_ok=True)
    response=u.urlopen(BASE+'?list-type=2&prefix=2026',timeout=30).read()
    entries=[]
    for node in ET.fromstring(response).findall('{*}Contents'):
        name=node.findtext('{*}Key'); m=name[:6]
        if name.endswith('-citibike-tripdata.zip') and start<=m<=end:
            entries.append({'name':name,'size':int(node.findtext('{*}Size')),'etag':node.findtext('{*}ETag'),'url':BASE+'/'+name})
    (root.parent/'2026_archive_index.json').write_text(json.dumps(entries,indent=2))
    def download(e):
        p=root/e['name']; tmp=p.with_suffix('.part')
        if p.exists() and p.stat().st_size==e['size']: return
        for attempt in range(3):
            try:
                with u.urlopen(e['url'],timeout=90) as r,tmp.open('wb') as f:shutil.copyfileobj(r,f,1024*1024)
                if tmp.stat().st_size!=e['size']: raise ValueError('Length mismatch')
                tmp.rename(p);print('DOWNLOADED',p.name,p.stat().st_size,flush=True);return
            except Exception:
                if attempt==2:raise
                time.sleep(2**attempt)
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:list(pool.map(download,sorted(entries,key=lambda e:e['size'])))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--raw",default="data/raw");p.add_argument("--start",default="202601");p.add_argument("--end",default="202611");p.add_argument("--workers",default=3,type=int);a=p.parse_args();run(a.raw,a.start,a.end,a.workers)
