"""守門程式：確認公開網頁真的有最新行情。落後就先重跑更新，還是不行才開 Issue 通知。
看的是網頁上的資料，不是執行紀錄，所以連「排程沒啟動」「發布失敗」都抓得到。
用法：python watch.py [test|drill]   （test 寄一則測試通知；drill 演練一次自動重跑）"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime

import score

SITE = "https://taipeibiz-si.github.io/stock-score/"
REPO = os.environ.get("GITHUB_REPOSITORY", "taipeibiz-si/stock-score")
OWNER = REPO.split("/")[0]
TITLE = "評分儀沒有更新到最新行情"


def live():
    for n in range(4):
        try:
            req = urllib.request.Request(f"{SITE}data.json?t={int(time.time())}", headers={"Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:
            print(f"  網頁資料第 {n + 1} 次讀取失敗：{e}")
            time.sleep(10 * (n + 1))
    return None


def official():
    """官方目前最新的行情日期（上市, 上櫃）；查不到回傳 None，不當成錯誤。"""
    def last(f):
        try:
            return max(filter(None, (score.roc(r.get("Date")) for r in f())), default=None)
        except Exception as e:
            print(f"  官方日期查詢失敗：{e}")
            return None
    return (last(lambda: score.get("exchangeReport/STOCK_DAY_ALL")),
            last(lambda: score.fetch(score.TPEX + "tpex_mainboard_quotes", 3, 10)))


def problems(d, listed, otc, now):
    if not d:
        return ["網頁資料讀不到"]
    out, today = [], now.strftime("%Y-%m-%d")
    if listed and d["price_date"] < listed:
        out.append(f"上市行情停在 {d['price_date']}，證交所已有 {listed}")
    if otc and d["otc_date"] < otc:
        out.append(f"上櫃行情停在 {d['otc_date']}，櫃買中心已有 {otc}")
    if not listed and d.get("due") and today > d["due"]:
        out.append(f"上市行情停在 {d['price_date']}，應該在 {d['due']} 更新")
    if len(d["stocks"]) < 1800:
        out.append(f"只剩 {len(d['stocks'])} 家公司")
    return out


def gh(*args, **fields):
    cmd = ["gh", "api", *args]
    for k, v in fields.items():
        cmd += ["-f" if not k.endswith("__") else "-F", f"{k.rstrip('_')}={v}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr or r.stdout)
    return json.loads(r.stdout) if r.stdout.strip() else None


def open_issue():
    for i in gh(f"repos/{REPO}/issues?state=open&per_page=100"):
        if i["title"] == TITLE and i["user"]["login"] == "github-actions[bot]":
            return i["number"]


def create(title, body):
    return gh(f"repos/{REPO}/issues", "-f", f"assignees[]={OWNER}", title=title, body=body)["number"]


def main():
    now = datetime.now(score.TW)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    if "test" in sys.argv:
        n = create("測試通知：收到代表通知功能正常", f"@{OWNER} 這是 {stamp} 的測試，不用處理，會自動關閉。\n\n"
                   "以後網頁沒有更新、而且自動重跑也失敗時，你會收到同樣形式的通知。")
        gh("-X", "PATCH", f"repos/{REPO}/issues/{n}", state="closed")
        print(f"已送出測試通知 #{n}")
        return
    bad = problems(live(), *(dates := official()), now)
    if "drill" in sys.argv:
        bad = bad or ["演練：假裝沒有更新"]
    print(f"官方日期 {dates}，問題：{bad or '沒有'}")
    if bad:
        print("先自動重跑更新")
        try:
            gh("-X", "POST", f"repos/{REPO}/actions/workflows/update.yml/dispatches", ref="main")
            for _ in range(30):          # 最多等 15 分鐘
                time.sleep(30)
                bad = problems(live(), *dates, now)
                if not bad:
                    print("重跑後恢復正常")
                    break
        except Exception as e:
            bad.append(f"自動重跑失敗：{e}")
    n = open_issue()
    if bad:
        text = f"{stamp} 檢查，自動重跑後仍然有問題：\n\n" + "\n".join(f"- {b}" for b in bad)
        text += (f"\n\n[看執行紀錄](https://github.com/{REPO}/actions)｜[看網頁]({SITE})\n\n"
                 "網頁還在，只是停在舊資料。把這則內容貼給 Claude 就能接著查。恢復後會自動關閉。")
        if n:
            gh(f"repos/{REPO}/issues/{n}/comments", body=text)
        else:
            n = create(TITLE, f"@{OWNER} " + text)
        print(f"已通知 #{n}")
        raise SystemExit(1)
    if n:
        gh(f"repos/{REPO}/issues/{n}/comments", body=f"{stamp} 檢查，已恢復正常。")
        gh("-X", "PATCH", f"repos/{REPO}/issues/{n}", state="closed")
        print(f"已恢復，關閉 #{n}")


if __name__ == "__main__":
    main()
