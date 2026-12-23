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
print("測試全部通過")
