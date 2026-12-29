# 台股體質評分儀

輸入上市或上櫃股票代號或名稱，顯示 0～100 分、五個分項、同產業排名和風險警示。

## 第一次架設

1. 在 GitHub 建立一個新的 Public repository，例如 `stock-score`，分支名稱用 `main`。
2. 到 Settings → Pages，把 Source 改成 **GitHub Actions**。
3. 把這個資料夾的檔案全部上傳，包含 `.github` 資料夾。
4. 到 Actions 看「更新評分」是否出現綠色勾勾。沒有自動開始的話，按 Run workflow。
5. 網址是 `https://你的帳號.github.io/stock-score/`。

## 檔案

- `score.py`：抓證交所、櫃買中心、公開資訊觀測站的資料並計分。要改計分方式，改裡面的 `PARTS`。
- `test_score.py`：計分規則的自動測試，沒通過就不會更新網頁。
- 獲利品質規則：業外獲利最多採計到跟本業一樣多（`score.py` 的 `core_share`、`kept`），金融業不適用。
- `watch.py`、`.github/workflows/watch.yml`：每天檢查網頁有沒有更新到最新行情。沒更新就自動重跑，還是不行才開 Issue 通知，恢復後自動關閉。
- `index.html`：查詢網頁。三種偏好的權重在 `MODES`。
- `ranking.html`：排行榜（由主網頁頁底連結另開）。
- `city.html`：台股夜景城市（3D）。讀同一份 `data.json`，市值是收盤價乘上已發行普通股數（`sh` 欄），跟著每天更新。
- `ai-server.html`：25 家 AI 伺服器台廠評分表，讀同一份 `data.json`，跟著每天更新。公司名單和供應關係出處寫在檔案裡（`PART`、`EV`），要手動改。
- `.github/workflows/update.yml`：週一到週五多個時段自動更新（GitHub 排程常會延遲，所以多排幾次）。
- `data.json`、`history/`：自動產生，`history` 每個交易日留一份紀錄。

抓到的資料不完整時程式會停止，網頁保留前一次的結果。
櫃買中心連不上時，上櫃行情沿用前一次的資料，頁尾會標出上櫃行情的日期。
