import json,gzip,score
def g(f):
    try: return f()
    except Exception as e: print("#E",e);return []
KEEP=("公司代號","年度","季別","出表日期","資產總","負債總","每股參考淨值","權益總")
D={"L":{},"O":{}}
for k,p in score.CORE.items(): D["L"][k]=g(lambda:score.get(p))
for k,n in {"info":"t187ap03_O","rev":"t187ap05_O","eps":"t187ap14_O","margin":"t187ap17_O"}.items(): D["O"][k]=g(lambda:score.fetch(score.MOPS+n+".csv"))
for m in "LO":
    D[m]["info"]=[{k:r.get(k) for k in("公司代號","公司名稱","公司簡稱","產業別")} for r in D[m]["info"]]
    for t in score.SHEETS:
        for q in("06","07"):
            u=f"{score.MOPS}t187ap{q}_O_{t}.csv"
            rows=g(lambda:score.get(f"opendata/t187ap{q}_L_{t}") if m=="L" else score.fetch(u))
            if t=="ci" and q=="07": rows=[{k:v for k,v in r.items() if k.startswith(KEEP)} for r in rows]
            if t=="ci" and q=="06": rows=[{k:v for k,v in r.items() if v} for r in rows]
            D[m][q+t]=rows
D["punish"]=g(lambda:score.get("announcement/punish"));D["notice"]=g(lambda:score.get("announcement/notice"));D["otc"]=g(score.otc_market)
gzip.open("raw.json.gz","wt",encoding="utf-8",compresslevel=9).write(json.dumps(D,ensure_ascii=False,separators=(",",":")))
