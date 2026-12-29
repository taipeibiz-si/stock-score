"""台股體質評分儀：抓證交所、公開資訊觀測站、櫃買中心的公開資料，算出五個分項分數，寫成 data.json。
用法：python score.py [離線資料夾]   （有給資料夾就讀裡面的檔案，測試用）
只用 Python 內建套件，不需要安裝任何東西。"""
import csv, io, json, os, re, sys, time, urllib.request
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone

BASE = "https://openapi.twse.com.tw/v1/"
# 證交所官網的開放資料 CSV：收盤當天就有。OpenAPI 的同一份資料要到隔天清晨才更新，只當備援
WWW = "https://www.twse.com.tw/exchangeReport/"
MOPS = "https://mopsfin.twse.com.tw/opendata/"          # 上櫃財報與營收（CSV，欄位與上市相同）
TPEX = "https://www.tpex.org.tw/openapi/v1/"            # 上櫃行情、估價、處置與注意股
CORE = {
    "info": "opendata/t187ap03_L",          # 公司基本資料
    "rev": "opendata/t187ap05_L",           # 每月營收
    "eps": "opendata/t187ap14_L",           # EPS
    "margin": "opendata/t187ap17_L",        # 營益分析
    "ratio": "exchangeReport/BWIBBU_d",     # 本益比、殖利率、淨值比
    "price": "exchangeReport/STOCK_DAY_ALL",  # 每日成交
}
SHEETS = ["ci", "basi", "bd", "fh", "ins", "mim"]   # 資產負債表，依行業分六張
MIN_PEERS = 8        # 同產業少於這個家數，改跟全體上市櫃公司比
LOSS_CAP = 40        # 虧損公司的獲利分數上限
# 營收起伏大、單月年增率參考性低的產業：成長只看累計營收，並往 50 分拉近一半
# 金融業依官方資產負債表的格式再分組，不同業務不放在一起比
FIN = {"fh": "金融（銀行金控）", "basi": "金融（銀行金控）", "bd": "金融（證券期貨）",
       "ins": "金融（產險再保）", "ci": "金融（保險經紀）", "mim": "金融（其他）"}
BANK, SEC, INS = FIN["fh"], FIN["bd"], FIN["ins"]
FIN_GROUPS = set(FIN.values())
MIN_FIN = 4          # 金融分組的家數本來就少，下限放寬
LUMPY = {"建材營造"} | FIN_GROUPS
BUILDER = "建材營造"
SPIKE = 100          # 建設股累計營收年增達這個百分比，視為集中交屋入帳
SAME = {"金融業": "金融保險業"}     # 上市與上櫃叫法不同的產業，合併比較
TW = timezone(timedelta(hours=8))
OFFLINE = sys.argv[1] if __name__ == "__main__" and len(sys.argv) > 1 else None   # 被 watch.py 引用時不看參數


def fetch(url, tries=4, wait=5):
    err = None
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (stock score page)"})
            with urllib.request.urlopen(req, timeout=60) as r:
                text = r.read().decode("utf-8-sig")
            rows = list(csv.DictReader(io.StringIO(text))) if ".csv" in url or "open_data" in url else json.loads(text)
            if not isinstance(rows, list):
                raise ValueError("回傳格式不是清單")
            return rows
        except Exception as e:
            err = e
            print(f"  {url} 第 {n + 1} 次失敗：{e}")
            time.sleep(wait * (n + 1))
    raise RuntimeError(f"{url} 抓取失敗：{err}")


def get(path):
    if OFFLINE:
        with open(os.path.join(OFFLINE, path.split("/")[-1] + ".json"), encoding="utf-8") as f:
            return json.load(f)
    return fetch(BASE + path)


def listed_price():
    rows = fetch(WWW + "STOCK_DAY_ALL?response=open_data", 5, 10)
    return [{"Code": r["證券代號"].strip(), "Date": r["日期"], "ClosingPrice": r["收盤價"], "Change": r["漲跌價差"]} for r in rows]


def listed_ratio():
    rows = fetch(WWW + "BWIBBU_d?response=open_data", 5, 10)
    return [{"Code": r["證券代號"].strip(), "Date": r["日期"], "PEratio": r["本益比"], "PBratio": r["股價淨值比"],
             "DividendYield": r["殖利率(%)"]} for r in rows]


def newest(date):
    return max((roc(r.get("Date")) for r in date), default="")


def fresher(www, api, floor):
    """官網 CSV 正常而且不比 OpenAPI 舊就用它，否則用 OpenAPI。"""
    try:
        rows = www()
        if len(rows) >= floor and newest(rows) and newest(rows) >= newest(api):
            return rows
        print(f"  官網資料筆數或日期不對（{len(rows)} 筆、{newest(rows)}），改用 OpenAPI")
    except Exception as e:
        print(f"  官網資料無法使用（{e}），改用 OpenAPI")
    return api


def otc_market():
    """上櫃行情，轉成跟證交所相同的欄位。回傳（行情, 估價, 處置, 注意）。"""
    code = "SecuritiesCompanyCode"
    def t(name): return fetch(TPEX + name, 5, 10)
    price = [{"Code": r[code], "Date": r["Date"], "ClosingPrice": r["Close"], "Change": r["Change"]}
             for r in t("tpex_mainboard_quotes")]
    ratio = [{"Code": r[code], "PEratio": r["PriceEarningRatio"], "PBratio": r["PriceBookRatio"],
              "DividendYield": r["YieldRatio"]} for r in t("tpex_mainboard_peratio_analysis")]
    if len(price) < 700 or len(ratio) < 700:
        raise RuntimeError(f"上櫃資料不完整：行情 {len(price)} 筆、估價 {len(ratio)} 筆")
    punish = [{"Code": r[code], "DispositionPeriod": r["DispositionPeriod"]} for r in t("tpex_disposal_information")]
    warn = t("tpex_trading_warning_information")
    last = max((roc(r.get("Date")) for r in warn), default="")
    return price, ratio, punish, [{"Code": r[code]} for r in warn if roc(r.get("Date")) == last]


def otc_previous():
    """櫃買中心連不上時，沿用上一次的上櫃行情；處置與注意股不沿用，以免過期。"""
    with open("data.json", encoding="utf-8") as f:
        d = json.load(f)
    old = [x for x in d["stocks"] if x.get("m") == "上櫃"]
    if len(old) < 700:
        raise RuntimeError("沒有可以沿用的上櫃資料")
    price = [{"Code": x["c"], "Date": d["otc_date"].replace("-", ""), "ClosingPrice": x["close"],
              "Change": x["close"] - x["close"] / (1 + x["chg"] / 100) if x["close"] and x["chg"] is not None else None}
             for x in old]
    ratio = [{"Code": x["c"], "PEratio": x["pe"], "PBratio": x["pb"], "DividendYield": x["dy"]} for x in old]
    return price, ratio, [], []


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


def industry(name, short):
    name = str(name or "").strip()
    if not name:
        return "存託憑證" if str(short or "").strip().endswith("-DR") else "未分類"
    return SAME.get(name, name)


def growth(r, rate, base):
    """年增率；去年同期營收是 0 或負數時，百分比沒有意義，視為沒有資料。"""
    b = num(r.get(base))
    return num(pick(r, rate)) if b is not None and b > 0 else None


def punished(rows, now):
    """處置中或即將處置的股票；同一檔有多筆時取最晚結束的那筆，相連的期間合併。"""
    spans = defaultdict(list)
    for r in rows:
        se = [roc(x) for x in re.findall(r"\d{3}/\d{2}/\d{2}|\d{7}", str(r.get("DispositionPeriod")))]
        if len(se) == 2 and now <= se[1]:
            spans[str(r.get("Code")).strip()].append(se)
    return {c: f"處置期間 {min(a for a, _ in v)}～{max(b for _, b in v)}" for c, v in spans.items()}


def index(rows, key="公司代號"):
    return {str(r.get(key, "")).strip(): r for r in rows if str(r.get(key, "")).strip()}


def roc(s):
    """民國日期 1151221、115/12/21，或西元 20261221，統一成 2026-12-21。"""
    d = re.sub(r"\D", "", str(s or ""))
    if len(d) == 7:
        return f"{int(d[:3]) + 1911}-{d[3:5]}-{d[5:]}"
    return f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 else ""


def pct(values, x):
    """x 在 values 裡的百分位。取名次的中點，家數少時不會給出 0 或 100 這種極端分數。"""
    return 100 * (bisect_left(values, x) + bisect_right(values, x)) / 2 / len(values)


def core_share(e):
    """本業（營業利益）占稅前淨利的比例。稅前沒有賺錢或缺資料時回傳 None。"""
    op, other = num(e.get("營業利益")), num(e.get("營業外收入及支出"))
    if op is None or other is None or op + other <= 0:
        return None
    return op / (op + other)


def kept(share):
    """獲利可以採計的比例：業外獲利最多採計到跟本業一樣多，本業虧損就不採計。"""
    return 1.0 if share is None else max(0.0, min(1.0, 2 * share))


def pe_doubt(close, pe, ep, q):
    """官方本益比含去年第四季。從股價和本益比回推那一季的 EPS，如果至少是今年平均單季的 2 倍，
    就回傳用今年 EPS 換算的本益比，供網頁提醒；不影響分數。
    只看第三季財報：全年財報出來後，近四季就不含去年了。每股不到 0.3 元的差距可能只是小數誤差，不提醒。"""
    if q != 3 or None in (close, pe, ep) or close <= 0 or pe <= 0 or ep <= 0:
        return None
    last = close / pe - ep
    return close / (ep / 3 * 4) if last > .3 and last >= 2 * ep / 3 else None


def half(v):
    return round(50 + (v - 50) / 2, 1)


def refresh(e, b, r, inc):
    """證券期貨業：用財報之後的月營收，把每股盈餘和淨值推估到最新月份。
    推估 = 財報淨利 + 之後的營收 - 之後的費用（按前幾季平均）。無法可靠推估時回傳 None。"""
    q, year = num(e.get("季別")), num(e.get("年度"))
    ym = str(r.get("資料年月") or "")
    eps, nav, ni = num(pick(e, "基本每股盈餘")), num(pick(b, "每股參考淨值")), num(e.get("稅後淨利"))
    ni = num(inc.get("淨利（損）歸屬於母公司業主")) or ni
    income, cost = num(inc.get("收益")), num(inc.get("支出及費用"))
    cur, prev = num(r.get("營業收入-當月營收")), num(r.get("營業收入-上月營收"))
    cum = num(r.get("累計營業收入-當月累計營收"))
    if len(ym) != 5 or None in (q, year, eps, nav, ni, income, cost, cur, prev, cum) or not eps or not income:
        return None
    if (e.get("年度"), e.get("季別")) != (inc.get("年度"), inc.get("季別")):
        return None
    month, after = int(ym[3:]), int(ym[3:]) - int(q) * 3
    if int(ym[:3]) != year or after < 0 or after > 3:
        return None
    # 扣回季後營收，必須跟財報的收益對得起來，才代表兩邊口徑相同
    back = {0: cum, 1: cum - cur, 2: cum - cur - prev}.get(after)
    if back is not None and abs(back / income - 1) > .03:
        return None
    later = cum - income
    shares = ni / eps
    delta = (later - cost / (q * 3) * after) / shares if after else 0
    if nav + delta <= 0:
        return None
    return {"eps": round(eps + delta, 2), "nav": round(nav + delta, 2), "month": month,
            "later": round(later / 1e5, 1), "after": after}


# 分項：(指標, 分項內比重, 越高越好?)
PARTS = {
    "profit": [("roe", .5, 1), ("gm", .25, 1), ("om", .25, 1)],
    "growth": [("ytd", .6, 1), ("yoy", .4, 1)],
    "value": [("pe", .5, 0), ("pb", .5, 0)],
    "safety": [("debt", 1, 0)],
    "yield": [("dy", 1, 1)],
}
# 金融業的毛利率沒有意義，改用各自適合的指標
SPECIAL = {
    BANK: {"profit": [("roe", .6, 1), ("roa", .4, 1)]},
    SEC: {"profit": [("roe", 1, 1)], "value": [("pbx", 1, 0)]},   # 本益比會被評價損益扭曲，不計分
    INS: {"profit": [("roe", 1, 1)]},
}


def used(x, k):
    """計分採用的數字：有調整過的就用調整後的。
    同業的比較基準仍用官方數字，這樣只有被標記的公司會降分，其他公司不受影響。"""
    return x.get(k + "_s", x[k])


def build(raw, sheets, punish, notice, today, otc=frozenset(), income=None):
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
        ind = industry(r.get("產業別") or e.get("產業別"), c.get("公司簡稱"))
        if ind == "金融保險業":
            ind = FIN.get(b.get("_type"), ind)
        est = refresh(e, b, r, (income or {}).get(code, {})) if ind == SEC else None
        close, chg = num(p.get("ClosingPrice")), num(p.get("Change"))
        pe, pb = num(v.get("PEratio")), num(v.get("PBratio"))
        x = {
            "c": code, "n": str(c.get("公司簡稱") or c.get("公司名稱") or "").strip(),
            "m": "上櫃" if code in otc else "上市",
            "f": str(c.get("公司名稱") or "").strip(),
            "i": ind,
            "close": close,
            "sh": num(pick(c, "已發行普通股數或TDR原股發行股數", "已發行普通股數")),   # 夜景城市算市值用，不影響分數
            "chg": round(100 * chg / (close - chg), 2) if close and chg is not None and close - chg > 0 else None,
            "eps": ep, "fq": f"{e.get('年度')}Q{e.get('季別')}" if e else None,
            "rm": r.get("資料年月"),
            # 財報是當年度累計數，乘上 4/季別 換算成全年
            "roe": 100 * ep * 4 / q / nav if None not in (ep, q, nav) and q and nav > 0 and same else None,
            "gm": num(pick(m, "毛利率")), "om": num(pick(m, "營業利益率")),
            "yoy": growth(r, "營業收入-去年同月增減", "營業收入-去年當月營收"),
            "ytd": growth(r, "累計營業收入-前期比較增減", "累計營業收入-去年累計營收"),
            "pe": pe if pe and pe > 0 else None, "pb": pb if pb and pb > 0 else None,
            "debt": 100 * tl / ta if ta and tl is not None else None,
            # 有估價資料但殖利率空白：視為沒有配發現金股利，以 0 計
            "roa": None, "pbx": pb if pb and pb > 0 else None,
            "dy": num(v.get("DividendYield")) or (0.0 if pb and pb > 0 else None),
        }
        if ind in FIN_GROUPS and ind != FIN["ci"]:
            x["gm"] = x["om"] = None
        if ind == BANK and ta and q and num(e.get("稅後淨利")) is not None:
            x["roa"] = 100 * num(e.get("稅後淨利")) * 4 / q / ta
        # 業外獲利超過本業的部分不計分，避免把股票評價利益、處分利益當成本業賺的錢
        # 稅後虧損的公司已有虧損規則，不在這裡處理（負的 ROE 縮小會變成加分）
        share = core_share(e) if b.get("_type") in ("ci", "mim") and (ep or 0) > 0 else None
        k = kept(share)
        if k < 1:
            x["core"] = 100 * share
            if x["roe"] is not None: x["roe_s"] = x["roe"] * k
            if x["pe"]: x["pe_s"] = min(x["pe"] / k, 9999.0) if k else 9999.0
        if ind != SEC:      # 證券業的本益比不計分，不用提醒
            doubt = pe_doubt(close, pe, ep, q)
            if doubt: x["pe_y"] = doubt
        if est:
            x["est"] = est
            x["roe"] = 100 * est["eps"] * 12 / est["month"] / est["nav"]
            if close: x["pbx"] = close / est["nav"]
        w = []
        if code in punish: w.append(["處置股票", punish[code]])
        if code in notice: w.append(["注意股票", "最近一次公布的注意股名單"])
        if nav is not None and nav <= 0: w.append(["淨值為負", "負債已超過資產"])
        if ep is not None and ep < 0: w.append(["今年虧損", f"累計每股虧損 {abs(ep):.2f} 元"])
        if x["ytd"] is not None and x["ytd"] <= -30: w.append(["營收大減", f"累計營收年減 {abs(x['ytd']):.0f}%"])
        if x.get("core") is not None:
            w.append(["獲利多來自業外", "今年本業虧損，靠業外才有獲利" if x["core"] <= 0 else f"今年稅前獲利只有 {x['core']:.0f}% 來自本業"])
        x["w"] = w
        out.append(x)

    keys = [k for part in PARTS.values() for k, _, _ in part] + ["roa", "pbx"]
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
        fin = x["i"] in FIN_GROUPS
        for part, items in {**PARTS, **SPECIAL.get(x["i"], {})}.items():
            tot = wt = 0
            for k, w, up in items:
                if x[k] is None: continue
                if k == "yoy" and x["i"] in LUMPY and x["ytd"] is not None: continue
                pool = indv[x["i"]][k]
                if len(pool) < (MIN_FIN if fin else MIN_PEERS):
                    pool, wide = allv[k], True
                z = pct(pool, used(x, k))
                tot += w * (z if up else 100 - z); wt += w
            s[part] = round(tot / wt, 1) if wt else None
        if x["i"] in LUMPY and s["growth"] is not None:
            s["growth"] = half(s["growth"])
            adj.append("這個產業的營收起伏大，成長分數只看累計營收，並往中間拉近一半。")
        if x["i"] == BUILDER and x["ytd"] is not None and x["ytd"] >= SPIKE:
            # 交屋年度的獲利衝高、本益比偏低，多半不能持續；只調降高於 50 的分數
            for part in ("profit", "value"):
                if s[part] is not None and s[part] > 50:
                    s[part] = half(s[part])
            adj.append(f"累計營收年增 {x['ytd']:,.0f}%，可能是集中交屋入帳，獲利和估價高於 50 分的部分已減半。")
        if fin and s["safety"] is not None and x["i"] != FIN["ci"]:
            s["safety"] = half(s["safety"])
            adj.append("金融業負債高是業務性質，負債比參考性低，財務安全分數往中間拉近一半。"
                       + ("銀行應另看資本適足率，這裡沒有這項資料。" if x["i"] == BANK else ""))
        if x["i"] == SEC:
            if x.get("est"):
                t = x["est"]
                if t["after"]:
                    adj.append(f"第三季".replace("三", "一二三四"[int(x["fq"][-1]) - 1]) + f"財報後的營收為 {t['later']:,.1f} 億元，"
                               f"推估今年累計每股盈餘由 {x['eps']:.2f} 元變為 {t['eps']:.2f} 元。獲利和淨值比以推估值計分，非公司公布數字。")
            elif s["profit"] is not None:
                s["profit"] = half(s["profit"])
                adj.append("目前無法用月營收更新財報之後的損益，獲利分數往中間拉近一半。")
            adj.append("券商獲利含持股評價損益，本益比容易失真，不列入計分。")
        if x["i"] == INS:
            adj.append("產險獲利含投資損益，財報之後的變動還沒反映在分數裡。")
        if x.get("core") is not None:
            adj.append("計分時，業外獲利最多採計到跟本業一樣多，ROE 和本益比都依此調整。官方資料分不出業外是一次性的，還是轉投資公司每年都有的獲利；以轉投資為主的公司可能被低估。")
        if x.get("pe_y"):
            times = "超過 100" if x["pe_y"] > 100 else f"約 {x['pe_y']:,.0f}"
            adj.append(f"本益比可能失真：去年第四季獲利明顯高於今年平均，可能含一次性收入、旺季或股數變動。"
                       f"用今年獲利換算{times} 倍。這只是提醒，不影響分數。")
        x["adj"] = adj
        now_eps = x["est"]["eps"] if x.get("est") else x["eps"]
        if now_eps is not None and now_eps < 0:
            x["loss"] = 1        # 網頁用這個標記把總分上限設為 40
        if now_eps is not None and now_eps < 0 and s["profit"] is not None:
            s["profit"] = min(s["profit"], LOSS_CAP)
        x["s"], x["wide"] = s, wide
        for k in keys:
            if x[k] is not None: x[k] = round(x[k], 2)
        for k in ("core", "roe_s", "pe_s", "pe_y"):
            if k in x: x[k] = round(x[k], 2)
    def last(keep): return max(filter(None, (roc(r.get("Date")) for r in raw["price"] if keep(r))), default="")
    return {"updated": today.strftime("%Y-%m-%d %H:%M"), "price_date": last(lambda r: r["Code"] not in otc and not r.get("_otc")),
            "otc_date": last(lambda r: r["Code"] in otc),
            "stocks": sorted(out, key=lambda x: x["c"])}


def check(d, floor):
    """資料不完整就停手，保留昨天的檔案，不拿殘缺資料蓋掉。"""
    st = d["stocks"]
    paid = sum((x["dy"] or 0) > 0 for x in st) / len(st)
    print(f"  有配息 {paid:.0%}")
    if paid < .5: raise SystemExit("有殖利率的公司太少，可能是欄位改名，停止更新")
    n = sum(x["m"] == "上市" for x in st)
    print(f"  上市 {n} 家（{d['price_date']}）、上櫃 {len(st) - n} 家（{d['otc_date']}）")
    if n < floor or (floor > 1 and len(st) - n < 700): raise SystemExit("公司家數太少，資料不完整，停止更新")
    for k, need in {"roe": .8, "ytd": .8, "pb": .8, "debt": .8, "dy": .8, "gm": .6, "close": .8}.items():
        have = sum(x[k] is not None for x in st) / len(st)
        print(f"  {k:6} 有資料 {have:.0%}")
        if have < need: raise SystemExit(f"{k} 只有 {have:.0%} 有資料，可能是欄位改名，停止更新")


def closed_days(rows):
    """從證交所的開休市日曆挑出休市日；「開始交易日」「最後交易日」有開市，要排除。"""
    return {roc(r.get("Date")) for r in rows
            if not re.search("開始交易|最後交易", str(r.get("Name")))} - {""}


def next_open(day, closed):
    d = datetime.strptime(day, "%Y-%m-%d")
    while True:
        d += timedelta(days=1)
        s = d.strftime("%Y-%m-%d")
        if d.weekday() < 5 and s not in closed:
            return s


def calendar():
    """證交所每年 12 月就換成隔年的日曆，所以把看過的休市日累積存起來。"""
    try:
        with open("holidays.json", encoding="utf-8") as f:
            days = set(json.load(f))
    except FileNotFoundError:
        days = {"2026-12-25"}      # 行憲紀念日；開始使用時官方日曆已換成 2027 年
    try:
        days |= closed_days(get("holidaySchedule/holidaySchedule"))
    except Exception as e:
        print(f"  休市日曆抓取失敗，沿用已存的：{e}")
    with open("holidays.json", "w", encoding="utf-8") as f:
        json.dump(sorted(days), f, indent=0)
    return days


def unchanged(d):
    try:
        with open("data.json", encoding="utf-8") as f:
            old = json.load(f)
    except (FileNotFoundError, ValueError):
        return False
    new = json.loads(json.dumps(d))
    return {**old, "updated": ""} == {**new, "updated": ""}


def tag(rows, kind):
    return {k: dict(v, _type=kind) for k, v in index(rows).items()}


def main():
    today = datetime.now(TW)
    raw = {k: get(p) for k, p in CORE.items()}
    if not OFFLINE:
        raw["price"] = fresher(listed_price, raw["price"], 1000)
        raw["ratio"] = fresher(listed_ratio, raw["ratio"], 900)
        print(f"  上市股價 {newest(raw['price'])}、估價 {newest(raw['ratio'])}")
    sheets = {}
    for t in SHEETS:
        sheets.update(tag(get("opendata/t187ap07_L_" + t), t))
    income = {} if OFFLINE else index(get("opendata/t187ap06_L_bd"))
    plist, nlist, otc = get("announcement/punish"), get("announcement/notice"), set()
    if not OFFLINE:
        for key, name in {"info": "t187ap03_O", "rev": "t187ap05_O", "eps": "t187ap14_O", "margin": "t187ap17_O"}.items():
            rows = fetch(MOPS + name + ".csv")
            if key == "info": otc = set(index(rows))
            raw[key] = raw[key] + rows
        for t in SHEETS:
            sheets.update(tag(fetch(f"{MOPS}t187ap07_O_{t}.csv"), t))
        income.update(index(fetch(MOPS + "t187ap06_O_bd.csv")))
        try:
            price, ratio, p2, n2 = otc_market()
        except Exception as e:
            print(f"  櫃買中心無法使用（{e}），沿用上一次的上櫃行情")
            price, ratio, p2, n2 = otc_previous()
        raw["price"] = raw["price"] + [dict(r, _otc=1) for r in price]
        raw["ratio"] = raw["ratio"] + ratio
        plist, nlist = plist + p2, nlist + n2
    now = today.strftime("%Y-%m-%d")
    punish = punished(plist, now)
    notice = {str(r.get("Code")).strip() for r in nlist} - {""}
    d = build(raw, sheets, punish, notice, today, otc, income)
    check(d, 1 if OFFLINE else 900)
    if not OFFLINE and d["price_date"]:
        d["due"] = next_open(d["price_date"], calendar())   # 下一個應該有新行情的日子
    if not OFFLINE and unchanged(d):
        print("資料跟上一次完全相同，不重複存檔")
        return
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
