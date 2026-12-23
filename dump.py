import urllib.request,json,re,hashlib
def g(u):
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0 (stock score page)"}),timeout=60)
        b=r.read();return r.headers.get("Last-Modified"),r.headers.get("Content-Type"),b.decode("utf-8-sig","replace")
    except Exception as e:return None,None,"ERR "+repr(e)
O="https://openapi.twse.com.tw/v1/exchangeReport/"
for u in [O+"STOCK_DAY_ALL",O+"BWIBBU_ALL",O+"BWIBBU_d",O+"STOCK_DAY_AVG_ALL",O+"FMTQIK",
 "https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data",
 "https://www.twse.com.tw/exchangeReport/BWIBBU_ALL?response=open_data",
 "https://www.twse.com.tw/exchangeReport/BWIBBU_d?response=open_data",
 "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY_ALL?response=json",
 "https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?response=json&selectType=ALL",
 "https://www.twse.com.tw/robots.txt"]:
    lm,ct,t=g(u)
    i=t.find("2330");print("#U",u,"|",lm,ct,len(t),"|",t[:330].replace("\n","⏎"),"| 2330:",t[max(0,i-40):i+170].replace("\n","⏎") if i>=0 else None)
