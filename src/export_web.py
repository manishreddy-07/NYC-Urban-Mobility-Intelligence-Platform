"""Export public aggregate data and retrospective predictions to a static web directory."""
import csv, gzip, json, sqlite3, sys
from pathlib import Path
from collections import defaultdict
from datetime import date, timedelta

root = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
(out/'replay').mkdir(exist_ok=True)
def save(name, value):
    (out/name).write_text(json.dumps(value,separators=(',',':'),allow_nan=False))
def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))
ext=root/'results/2026-extended'
adv=root/'results/2026-advanced'
stations={}
months=rows(ext/'monthly_quality.csv')
for i,m in enumerate(months):
    with sqlite3.connect(root/'data/processed'/m['month']/'mobility.sqlite') as db:
        for sid,name,lat,lon in db.execute('SELECT station_id,name,latitude,longitude FROM stations'):
            s=stations.setdefault(sid,dict(id=sid,name=name,lat=lat,lon=lon,months=[0]*len(months)))
            if name: s['name']=name
            if lat is not None and lon is not None: s.update(lat=round(lat,6),lon=round(lon,6))
        for sid,count in db.execute('SELECT station_id,SUM(departures) FROM departures GROUP BY station_id'):
            stations[sid]['months'][i]=count
preds=defaultdict(list)
with gzip.open(adv/'holdout_predictions.csv.gz','rt') as f:
    for r in csv.DictReader(f):
        preds[r['station_id']].append([r['hour_local'],int(float(r['actual'])),round(float(r['hist_gradient_boosting']),4),int(float(r['last_hour']))])
for i,(sid,p) in enumerate(sorted(preds.items())):
    stations[sid]['replay']=i
    save(f'replay/{i}.json',p)
daily={r['date']:int(r['departures']) for r in rows(ext/'daily_departures.csv')}
days=[[(date(2026,1,1)+timedelta(days=i)).isoformat(),None] for i in range(334)]
for d in days: d[1]=daily.get(d[0])
metric=json.loads((adv/'metrics.json').read_text())
assert sum(d[1] or 0 for d in days)==sum(int(m['accepted']) for m in months)==sum(sum(s['months']) for s in stations.values())
assert sum(map(len,preds.values()))==metric['test_rows'] and len(preds)==100
save('summary.json',dict(months=months,daily=days,stations=sorted(stations.values(),key=lambda s:-sum(s['months'])),metrics=metric,importance=rows(adv/'permutation_importance.csv'),slices=rows(adv/'error_slices.csv')))
print('Exported',len(stations),'stations;',sum(map(len,preds.values())),'predictions;',len(days),'days')
