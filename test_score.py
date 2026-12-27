"""計分規則的自動測試，每次更新前先跑；不通過就不更新網頁。"""
import score as s

# 百分位：取名次中點
assert s.pct([1, 2, 3, 4, 5], 5) == 90 and s.pct([1, 2, 3, 4, 5], 1) == 10 and s.pct([2, 2, 2], 2) == 50
assert s.half(100) == 75 and s.half(0) == 25 and s.half(50) == 50
assert s.roc("1151222") == s.roc("115/12/22") == s.roc("20261222") == "2026-12-22"
assert s.num("1,234.5") == 1234.5 and s.num("") is None and s.num("N/A") is None and s.num("-0.21 ") == -.21
assert s.industry("金融業", "") == "金融保險業" and s.industry("", "康師傅-DR") == "存託憑證"

# 券商推估：致和證 115 年第三季財報加 10、11 月營收
e = {"年度": "115", "季別": "3", "基本每股盈餘(元)": "9.95", "稅後淨利": "5019680"}
b = {"年度": "115", "季別": "3", "每股參考淨值": "25.72"}
i = {"年度": "115", "季別": "3", "收益": "5410830", "支出及費用": "373191"}
r = {"資料年月": "11511", "營業收入-當月營收": "-1999731", "營業收入-上月營收": "-1199795",
     "累計營業收入-當月累計營收": "2211304"}
t = s.refresh(e, b, r, i)
assert t["eps"] == 3.44 and t["month"] == 11 and t["after"] == 2 and abs(t["nav"] - 19.21) < .01, t
assert s.refresh(e, b, dict(r, 資料年月="11601"), i) is None, "跨年度不能推估"
assert s.refresh(e, b, r, dict(i, 收益="6000000")) is None, "營收跟財報對不上不能推估"
assert s.refresh(e, b, r, dict(i, 季別="2")) is None, "損益表季別不同不能推估"
same = dict(r, 資料年月="11509", **{"累計營業收入-當月累計營收": "5410830"})
assert s.refresh(e, b, same, i)["eps"] == 9.95, "沒有季後月份時維持原值"
for part in (*s.SPECIAL.values(), s.PARTS):
    for items in part.values():
        assert abs(sum(w for _, w, _ in items) - 1) < 1e-9
# 獲利品質：業外最多採計到跟本業一樣多
def q(op, other): return s.core_share({"營業利益": str(op), "營業外收入及支出": str(other)})
assert abs(q(57603, 739040) - .0723) < .0001 and abs(s.kept(q(57603, 739040)) - .1446) < .0001, "奇偶"
assert s.kept(q(263715, -1283)) == 1 and s.kept(q(50, 50)) == 1 and s.kept(q(100, 0)) == 1, "本業過半不調整"
assert s.kept(q(-10, 100)) == 0, "本業虧損、靠業外獲利"
assert q(-10, 5) is None and q("--", 5) is None and q(10, "") is None and s.kept(None) == 1, "稅前虧損或缺資料不調整"
assert s.kept(q(49, 51)) > .97, "剛過門檻時不能突然大扣分"
# 整條計分流程：業外過半的公司 ROE、本益比下修並標記；稅後虧損的不碰
def one(code, op, other, eps):
    fin = {"年度": "115", "季別": "3"}
    return ({"公司代號": code, "公司簡稱": code}, {"公司代號": code, "產業別": "光電業"},
            dict(fin, 公司代號=code, 營業利益=op, 營業外收入及支出=other, **{"基本每股盈餘(元)": eps}),
            {"Code": code, "PEratio": "10", "PBratio": "1", "DividendYield": "3"}, dict(fin, 每股參考淨值="40", _type="ci"))
cs = [one("A", "10", "90", "9"), one("B", "100", "0", "9"), one("C", "10", "90", "-1"), one("D", "-5", "50", "2")]
raw = {"info": [c[0] for c in cs], "rev": [c[1] for c in cs], "eps": [c[2] for c in cs], "ratio": [c[3] for c in cs], "margin": [], "price": []}
got = {x["c"]: x for x in s.build(raw, {c[0]["公司代號"]: c[4] for c in cs}, {}, set(), __import__("datetime").datetime(2026, 12, 23))["stocks"]}
assert got["A"]["roe"] == 30 and got["A"]["roe_s"] == 6 and got["A"]["pe_s"] == 50 and got["A"]["core"] == 10, got["A"]
assert got["A"]["s"]["profit"] < got["B"]["s"]["profit"] and got["A"]["s"]["value"] < got["B"]["s"]["value"]
assert "core" not in got["B"] and "core" not in got["C"], "本業為主、稅後虧損的都不標記"
assert got["D"]["roe_s"] == 0 and got["D"]["pe_s"] == 9999 and got["D"]["w"][0][0] == "獲利多來自業外"
# 本益比失真提醒：去年第四季獲利特別高才提醒，而且不影響分數
assert round(s.pe_doubt(75.2, 8.55, 3.74, 3), 1) == 15.1, "瑞耘：去年第四季賣舊廠"
assert s.pe_doubt(41.4, 13.35, 2.43, 3) is None, "眾福科：正常"
assert s.pe_doubt(75.2, 8.55, 3.74, 4) is None and s.pe_doubt(75.2, 8.55, 3.74, 2) is None, "只看第三季財報"
assert s.pe_doubt(10, 26, .1, 3) is None, "每股差距太小不提醒"
for bad in ((None, 8, 3, 3), (75, None, 3, 3), (75, 8, None, 3), (75, 8, -1, 3), (75, 0, 3, 3), (75, 8, 3, None)):
    assert s.pe_doubt(*bad) is None, bad
def pair(price, pe="8.55"):
    c = one("E", "100", "0", "3.74"); c[3]["PEratio"] = pe
    z = dict(raw, info=raw["info"] + [c[0]], rev=raw["rev"] + [c[1]], eps=raw["eps"] + [c[2]], ratio=raw["ratio"] + [c[3]],
             price=[{"Code": "E", "ClosingPrice": price, "Change": "0"}])
    sh = {**{k[0]["公司代號"]: k[4] for k in cs}, "E": c[4]}
    return {x["c"]: x for x in s.build(z, sh, {}, set(), __import__("datetime").datetime(2026, 12, 23))["stocks"]}
hi, lo = pair("75.2"), pair("33")
assert any("約 15 倍" in a for a in hi["E"]["adj"]) and not any("失真" in a for a in lo["E"]["adj"])
assert any("超過 100 倍" in a for a in pair("900")["E"]["adj"]), "倍數太誇張時只寫超過 100 倍"
assert all(hi[k]["s"] == lo[k]["s"] for k in hi), "提醒不能改變任何公司的分數"
# 去年營收為負或 0，年增率不採用
assert s.growth({"營業收入-去年同月增減(%)": "250", "營業收入-去年當月營收": "-100"}, "營業收入-去年同月增減", "營業收入-去年當月營收") is None
assert s.growth({"營業收入-去年同月增減(%)": "25", "營業收入-去年當月營收": "100"}, "營業收入-去年同月增減", "營業收入-去年當月營收") == 25
# 連續處置要合併，過期的不列，即將開始的要列
d = s.punished([{"Code": "1", "DispositionPeriod": "1151223~1151230"}, {"Code": "1", "DispositionPeriod": "115/12/18～115/12/24"},
                {"Code": "2", "DispositionPeriod": "1151216~1151222"}, {"Code": "3", "DispositionPeriod": "1151224~1151230"}], "2026-12-23")
assert d == {"1": "處置期間 2026-12-18～2026-12-30", "3": "處置期間 2026-12-24～2026-12-30"}, d
# 行情來源：官網比較新就用官網；筆數太少、比較舊或連不上就用 OpenAPI
api = [{"Date": "1151222"}] * 3
assert s.fresher(lambda: [{"Date": "1151223"}] * 3, api, 3)[0]["Date"] == "1151223"
assert s.fresher(lambda: [{"Date": "1151223"}] * 2, api, 3) is api and s.fresher(lambda: [{"Date": "1151221"}] * 3, api, 3) is api
assert s.fresher(lambda: 1 / 0, api, 3) is api

# 休市日曆：有開市的項目要排除，週末和連假要跳過
c = s.closed_days([{"Name": "中華民國開國紀念日", "Date": "1160101"}, {"Name": "國曆新年開始交易日", "Date": "1160104"},
                   {"Name": "農曆春節前最後交易日", "Date": "1160201"}, {"Name": "市場無交易，僅辦理結算交割作業", "Date": "1160202"}])
assert c == {"2027-01-01", "2027-02-02"}, c
assert s.next_open("2026-12-24", {"2026-12-25"}) == "2026-12-28" and s.next_open("2026-12-31", c) == "2027-01-04"
assert s.next_open("2026-12-22", c) == "2026-12-23"

# 守門程式帶參數執行時，不能誤入離線模式
import subprocess, sys
assert subprocess.run([sys.executable, "-c", "import sys; sys.argv = ['watch.py', 'check']; import watch; print(watch.score.OFFLINE)"],
                      capture_output=True, text=True).stdout.strip() == "None"

# 守門程式：該叫才叫
import watch as w
from datetime import datetime
ok = {"price_date": "2026-12-23", "otc_date": "2026-12-23", "due": "2026-12-24", "stocks": [{"c": "2330"}] * 2000}
now = datetime(2026, 12, 23, 20, 7, tzinfo=s.TW)
assert w.problems(ok, "2026-12-23", "2026-12-23", now) == []
assert w.problems(ok, None, None, now) == [], "查不到官方日期時，沒過期就不叫"
assert w.problems(ok, "2026-12-23", "2026-12-23", now.replace(day=25)) == [], "官方沒有新行情（休市）就不叫"
assert len(w.problems(ok, "2026-12-24", "2026-12-24", now.replace(day=24))) == 2, "上市上櫃都落後"
assert len(w.problems(dict(ok, otc_date="2026-12-22"), "2026-12-23", "2026-12-23", now)) == 1, "只有上櫃落後"
assert len(w.problems(ok, None, None, now.replace(day=25))) == 1, "官方連不上，但已經過期"
assert len(w.problems(dict(ok, stocks=[{"c": "2330"}] * 900), "2026-12-23", None, now)) == 1, "公司變少"
assert len(w.problems(None, "2026-12-23", None, now)) == 1, "網頁打不開"
# 主網頁和排行榜的模式權重必須相同
import re
def weights(p):
    with open(p, encoding="utf-8") as f: return re.search(r"^const MODES=.*$", f.read(), re.M)[0]
assert weights("index.html") == weights("ranking.html"), "兩個網頁的權重不一致"
print("測試全部通過")
