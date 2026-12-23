import json,os,score
os.makedirs("raw",exist_ok=True)
def save(n,f):
    try: json.dump(f(),open(f"raw/{n}.json","w"),ensure_ascii=False)
    except Exception as e: print("#E",n,e)
for k,p in score.CORE.items(): save("L_"+k,lambda:score.get(p))
for k,n in {"info":"t187ap03_O","rev":"t187ap05_O","eps":"t187ap14_O","margin":"t187ap17_O"}.items(): save("O_"+k,lambda:score.fetch(score.MOPS+n+".csv"))
for t in score.SHEETS:
    for q in("06","07"):
        save(f"L_{q}_{t}",lambda:score.get(f"opendata/t187ap{q}_L_{t}"))
        save(f"O_{q}_{t}",lambda:score.fetch(f"{score.MOPS}t187ap{q}_O_{t}.csv"))
save("punish",lambda:score.get("announcement/punish"));save("notice",lambda:score.get("announcement/notice"))
save("otc",lambda:score.otc_market())
print(sorted(os.listdir("raw")))
