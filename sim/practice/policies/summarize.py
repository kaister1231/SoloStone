import csv,statistics as s
from pathlib import Path
def read(file):
 with open(file,encoding="utf-8-sig") as f:
  return [{k:int(v) if v not in ("false","true") else int(v=="true") for k,v in row.items()} for row in csv.DictReader(f)]
with open("summary.csv","w",newline="",encoding="utf-8-sig") as f:
 w=csv.writer(f)
 w.writerow(["规则","样本","策略编号","局数","平均名次","前四率%","第一率%","座位场均黑暗之赐","回合上限局数","战斗截断次数","回退次数"])
 for mode in ("base","separate","time","warp"):
  for case in ["validate","strong"]:
   path=Path(case+"-"+mode+".csv")
   if not path.exists():continue
   r=read(path)
   for x in sorted({a["mode"] for a in r}):
    b=[a for a in r if a['mode']==x]
    assert len(set(i['seed'] for i in b))==len(b)
    w.writerow([mode,case,x,len(b),round(s.mean(i["place"] for i in b),3),round(s.mean(i["place"]<=4 for i in b)*100,2),round(s.mean(i["place"]==1 for i in b)*100,2),round(s.mean(i["seat_gifts"] for i in b),3),sum(i["limit"] for i in b),sum(i["truncated"] for i in b),sum(i["fallback"] for i in b)])
for name in ['base','time','warp','separate','wild','plain','gifts','trinkets','offset']:
 r=read(name+'.csv')
 for m in (0,111):
  b=[x for x in r if x['mode']==m]
  print(name,m,len(b),sum(x['all_gifts'] for x in b),*[sum(x[k]>0 for x in b) for k in ['warp6','warp9','trinket5','trinket6','trinket8','trinket9','quest4','buddy','gift_legal_steps','limit','truncated']])
