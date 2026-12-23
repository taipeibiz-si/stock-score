"""台股體質評分儀：抓證交所 OpenAPI，算出五個分項分數，寫成 data.json。
用法：python score.py [離線資料夾]   （有給資料夾就讀裡面的檔案，測試用）
只用 Python 內建套件，不需要安裝任何東西。"""
import csv, json, os, re, sys, time, urllib.request
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone

BASE = "https://openapi.twse.com.tw/v1/"
CORE = {
    "info": "opendata/t187ap03_L",          # 公司基本資料
    "rev": "opendata/t187ap05_L",           # 每月營收
    "eps": "opendata/t187ap14_L",           # EPS
    "margin": "opendata/t187ap17_L",        # 營益分析
    "ratio": "exchangeReport/BWIBBU_d",     # 本益比、殖利率、淨值比
    "price": "exchangeReport/STOCK_DAY_ALL",  # 每日成交
}
SHEETS = ["ci", "basi", "bd", "fh", "ins", "mim"]   # 資產負債表，依行業分六張
MIN_PEERS = 8        # 同產業少於這個家數，改跟全體上市公司比
LOSS_CAP = 40        # 虧損公司的獲利分數上限
# 營收起伏大、單月年增率參考性低的產業：成長只看累計營收，並往 50 分拉近一半
LUMPY = {"建材營造", "金融保險業"}
BUILDER = "建材營造"
SPIKE = 100          # 建設股累計營收年增達這個百分比，視為集中交屋入帳
TW = timezone(timedelta(hours=8))
OFFLINE = sys.argv[1] if len(sys.argv) > 1 else None


def get(path):
    if OFFLINE:
        with open(os.path.join(OFFLINE, path.split("/")[-1] + ".json"), encoding="utf-8") as f:
            return json.load(f)
    err = None
    for n in range(4):
        try:
            req = urllib.request.Request(BASE + path, headers={
                "User-Agent": "Mozilla/5.0 (stock score page)", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                rows = json.loads(r.read().decode("utf-8-sig"))
            if not isinstance(rows, list):
                raise ValueError("回傳格式不是清單")
            return rows
        except Exception as e:
            err = e
            print(f"  {path} 第 {n + 1} 次失敗：{e}")
            time.sleep(5 * (n + 1))
    raise RuntimeError(f"{path} 抓取失敗：{err}")


def num(v):
    """文字轉數字；空白、-、N/A 都視為沒有資料。"""
    s = str(v if v is not None else "").replace(",", "").replace("%", "").strip()
    try:
        x = float(s)
        return x if x == x and abs(x) != float("inf") else None
    except ValueError:
        return None


def pick(row, *names):
    """先找完全相同的欄位，再找開頭相同的欄位。"""
    for n in names:
        if n in row:
            return row[n]
    for n in names:
        for k in row:
            if k.startswith(n):
                return row[k]
    return None


def index(rows, key="公司代號"):
    return {str(r.get(key, "")).strip(): r for r in rows if str(r.get(key, "")).strip()}


def roc(s):
    """民國日期 1151221、115/12/21，或西元 20261221，統一成 2026-12-21。"""
    d = re.sub(r"\D", "", str(s or ""))
    if len(d) == 7:
        return f"{int(d[:3]) + 1911}-{d[3:5]}-{d[5:]}"
    return f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 else ""


def pct(values, x):
    """x 在 values 裡的百分位（0～100），同分取中間。"""
    lo, hi = bisect_left(values, x), bisect_right(values, x)
    if len(values) < 2:
        return 50.0
    return 100 * (lo + (hi - lo - 1) / 2) / (len(values) - 1)


# 分項：(指標, 分項內比重, 越高越好?)
PARTS = {
    "profit": [("roe", .5, 1), ("gm", .25, 1), ("om", .25, 1)],
    "growth": [("ytd", .6, 1), ("yoy", .4, 1)],
    "value": [("pe", .5, 0), ("pb", .5, 0)],
    "safety": [("debt", 1, 0)],
    "yield": [("dy", 1, 1)],
}


def build(raw, sheets, punish, notice, today):
    info, rev, eps, mar = (index(raw[k]) for k in ("info", "rev", "eps", "margin"))
    ratio, price = index(raw["ratio"], "Code"), index(raw["price"], "Code")
    out = []
    for code, c in info.items():
        r, e, m, b = rev.get(code, {}), eps.get(code, {}), mar.get(code, {}), sheets.get(code, {})
        v, p = ratio.get(code, {}), price.get(code, {})
        q = num(e.get("季別"))
        ep = num(pick(e, "基本每股盈餘"))
        nav = num(pick(b, "每股參考淨值"))
        same = (e.get("年度"), e.get("季別")) == (b.get("年度"), b.get("季別"))
        ta, tl = num(pick(b, "資產總額", "資產總計")), num(pick(b, "負債總額", "負債總計"))
        close, chg = num(p.get("ClosingPrice")), num(p.get("Change"))
        pe, pb = num(v.get("PEratio")), num(v.get("PBratio"))
        x = {
            "c": code, "n": str(c.get("公司簡稱") or c.get("公司名稱") or "").strip(),
            "f": str(c.get("公司名稱") or "").strip(),
            "i": str(r.get("產業別") or e.get("產業別") or "未分類").strip(),
            "close": close,
            "chg": round(100 * chg / (close - chg), 2) if close and chg is not None and close - chg > 0 else None,
            "eps": ep, "fq": f"{e.get('年度')}Q{e.get('季別')}" if e else None,
            "rm": r.get("資料年月"),
            # 財報是當年度累計數，乘上 4/季別 換算成全年
            "roe": 100 * ep * 4 / q / nav if None not in (ep, q, nav) and q and nav > 0 and same else None,
            "gm": num(pick(m, "毛利率")), "om": num(pick(m, "營業利益率")),
            "yoy": num(pick(r, "營業收入-去年同月增減")), "ytd": num(pick(r, "累計營業收入-前期比較增減")),
            "pe": pe if pe and pe > 0 else None, "pb": pb if pb and pb > 0 else None,
            "debt": 100 * tl / ta if ta and tl is not None else None,
            # 有估價資料但殖利率空白：視為沒有配發現金股利，以 0 計
            "dy": num(v.get("DividendYield")) or (0.0 if pb and pb > 0 else None),
        }
        w = []
        if code in punish: w.append(["處置股票", punish[code]])
        if code in notice: w.append(["注意股票", "最近一個交易日被證交所公布為注意股"])
        if nav is not None and nav <= 0: w.append(["淨值為負", "負債已超過資產"])
        if ep is not None and ep < 0: w.append(["今年虧損", f"累計每股虧損 {abs(ep):.2f} 元"])
        if x["ytd"] is not None and x["ytd"] <= -30: w.append(["營收大減", f"累計營收年減 {abs(x['ytd']):.0f}%"])
        x["w"] = w
        out.append(x)

    keys = [k for part in PARTS.values() for k, _, _ in part]
    allv, indv = {}, defaultdict(dict)
    groups = defaultdict(list)
    for x in out:
        groups[x["i"]].append(x)
    for k in keys:
        allv[k] = sorted(x[k] for x in out if x[k] is not None)
        for g, xs in groups.items():
            indv[g][k] = sorted(x[k] for x in xs if x[k] is not None)
    for x in out:
        s, wide, adj = {}, False, []
        for part, items in PARTS.items():
            tot = wt = 0
            for k, w, up in items:
                if x[k] is None: continue
                if k == "yoy" and x["i"] in LUMPY and x["ytd"] is not None: continue
                pool = indv[x["i"]][k]
                if len(pool) < MIN_PEERS:
                    pool, wide = allv[k], True
                z = pct(pool, x[k])
                tot += w * (z if up else 100 - z); wt += w
            s[part] = round(tot / wt, 1) if wt else None
        if x["i"] in LUMPY and s["growth"] is not None:
            s["growth"] = round(50 + (s["growth"] - 50) / 2, 1)
            adj.append("這個產業的營收起伏大，成長分數只看累計營收，並往中間拉近一半。")
        if x["i"] == BUILDER and x["ytd"] is not None and x["ytd"] >= SPIKE:
            # 交屋年度的獲利衝高、本益比偏低，多半不能持續；只調降高於 50 的分數
            for part in ("profit", "value"):
                if s[part] is not None and s[part] > 50:
                    s[part] = round(50 + (s[part] - 50) / 2, 1)
            adj.append(f"累計營收年增 {x['ytd']:,.0f}%，可能是集中交屋入帳，獲利和估價高於 50 分的部分已減半。")
        x["adj"] = adj
        if x["eps"] is not None and x["eps"] < 0 and s["profit"] is not None:
            s["profit"] = min(s["profit"], LOSS_CAP)
        x["s"], x["wide"] = s, wide
        for k in keys:
            if x[k] is not None: x[k] = round(x[k], 2)
    dates = sorted(filter(None, (roc(r.get("Date")) for r in raw["price"])))
    return {"updated": today.strftime("%Y-%m-%d %H:%M"), "price_date": dates[-1] if dates else "",
            "stocks": sorted(out, key=lambda x: x["c"])}


def check(d, floor):
    """資料不完整就停手，保留昨天的檔案，不拿殘缺資料蓋掉。"""
    st = d["stocks"]
    paid = sum((x["dy"] or 0) > 0 for x in st) / len(st)
    print(f"  有配息 {paid:.0%}")
    if paid < .5: raise SystemExit("有殖利率的公司太少，可能是欄位改名，停止更新")
    if len(st) < floor: raise SystemExit(f"只有 {len(st)} 家公司，資料不完整，停止更新")
    for k, need in {"roe": .8, "ytd": .8, "pb": .8, "debt": .8, "dy": .8, "gm": .6, "close": .8}.items():
        have = sum(x[k] is not None for x in st) / len(st)
        print(f"  {k:6} 有資料 {have:.0%}")
        if have < need: raise SystemExit(f"{k} 只有 {have:.0%} 有資料，可能是欄位改名，停止更新")


def main():
    today = datetime.now(TW)
    raw = {k: get(p) for k, p in CORE.items()}
    sheets = {}
    for t in SHEETS:
        sheets.update(index(get("opendata/t187ap07_L_" + t)))
    punish, now = {}, today.strftime("%Y-%m-%d")
    for r in get("announcement/punish"):
        se = re.findall(r"\d{3}/\d{2}/\d{2}", str(r.get("DispositionPeriod")))
        if len(se) == 2 and roc(se[0]) <= now <= roc(se[1]):
            punish[str(r.get("Code")).strip()] = f"處置期間 {se[0]}～{se[1]}"
    notice = {str(r.get("Code")).strip() for r in get("announcement/notice")} - {""}
    d = build(raw, sheets, punish, notice, today)
    check(d, 1 if OFFLINE else 900)
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    os.makedirs("history", exist_ok=True)    # 每天存一份，日後可以畫走勢
    with open(f"history/{d['price_date'] or now}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code", "close", "pe", "pb", "dy", *PARTS])
        for x in d["stocks"]:
            w.writerow([x["c"], x["close"], x["pe"], x["pb"], x["dy"], *x["s"].values()])
    print(f"完成：{len(d['stocks'])} 家，行情日期 {d['price_date']}")


if __name__ == "__main__":
    main()
