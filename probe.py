import json,urllib.request,re,time
B="https://www.tpex.org.tw/openapi/"
def g(u):
    r=urllib.request.Request(B+u,headers={"User-Agent":"Mozilla/5.0 (stock score page)","Accept":"application/json"})
    with urllib.request.urlopen(r,timeout=60) as f: return json.loads(f.read().decode("utf-8-sig"))
s=g("swagger.json");P=s["paths"];print("#BASE",s.get("servers"),s.get("basePath"),len(P))
want=[]
for p,v in P.items():
    m=v.get("get",{});t=str(m.get("summary") or m.get("description"))
    if re.search(r"t187ap(03|05|06|07|14|17)_|peratio|quotes|dispos|warning|attention|trading_warn",p,re.I) or re.search("本益比|收盤行情|處置|注意",t): print("#P",p,"|",t[:80]);want.append(p)
for p in want:
    if re.search(r"_[RU](_|$)|esb",p): continue
    try:
        d=g("v1"+p);print("#D",p,len(d));print("  ",json.dumps(d[0],ensure_ascii=False)[:1500] if d else "空")
    except Exception as e: print("#E",p,e)
    time.sleep(1)
