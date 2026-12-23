import json,urllib.request,re,time,csv,io
def raw(u,n=1):
    for i in range(n):
        try:
            r=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0 (stock score page)"})
            with urllib.request.urlopen(r,timeout=45) as f: return f.read().decode("utf-8-sig","replace")
        except Exception as e: err=e;print("#E",u,e);time.sleep(15)
B="https://www.tpex.org.tw/openapi/"
for k in ["t187ap03_O","t187ap05_O","t187ap14_O","t187ap17_O"]+["t187ap07_O_"+t for t in("ci","basi","bd","fh","ins","mim")]:
    t=raw(f"https://mopsfin.twse.com.tw/opendata/{k}.csv")
    if t:
        d=list(csv.DictReader(io.StringIO(t)));print("#M",k,len(d));print("  ",json.dumps(d[0],ensure_ascii=False)[:1400] if d else t[:200])
t=raw(B+"swagger.json",6);want=[]
if t:
    P=json.loads(t)["paths"];print("#BASE",len(P))
    for p,v in P.items():
        m=v.get("get",{});s=str(m.get("summary") or m.get("description"))
        if re.search(r"t187ap(03|05|07|14|17)_O|peratio|quotes|dispos|warning|attention",p,re.I) or re.search("本益比|收盤行情|處置|注意",s): print("#P",p,"|",s[:80]);want.append(p)
want=want or ["/tpex_mainboard_peratio_analysis","/tpex_mainboard_quotes","/tpex_mainboard_daily_close_quotes","/tpex_disposal_information","/tpex_trading_warning_information"]
for p in want:
    if "esb" in p or "bond" in p: continue
    t=raw(B+"v1"+p,2)
    if t:
        try: d=json.loads(t);print("#D",p,len(d));print("  ",json.dumps(d[0],ensure_ascii=False)[:1200] if d else "空")
        except Exception as e: print("#X",p,e,t[:150])
