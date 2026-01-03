這是什麼？

這是一個 股票回測工具，可以：

對一籃子股票自動跑回測

支援 樣本外（OOS） 與 Walk-Forward

不用寫策略程式碼（用文字規則）

每支股票輸出一個 HTML 報表

你需要準備什麼？

Windows

Python 3.11 / 3.12 / 3.13（不要用 3.14）

網路（下載股價）

一次跑起來（照做就好）
1️⃣ 建立虛擬環境（只做一次）

在專案根目錄執行：

py -3.13 -m venv .venv


如果沒有 3.13，可改成 py -3.12 或 py -3.11

2️⃣ 安裝套件
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

3️⃣ 執行回測
.\.venv\Scripts\python.exe main.py

4️⃣ 看結果

所有報表在：reports/

開啟：
👉 reports/index.html（總覽）
👉 點進去看單一股票報表

怎麼改回測股票？
方法一（最簡單）

在專案根目錄建立：

tickers.txt


內容例如：

2330.TW
2317.TW
AAPL
MSFT


一行一支股票。

方法二

直接改 src/config.py 裡的：

tickers = ["2330.TW", "AAPL"]

怎麼改策略？

打開 src/config.py，只需要改三個地方：

1️⃣ 因子定義
factor_lines = [
    "SMA_F = MA(Close, {MA_FAST})",
    "SMA_S = MA(Close, {MA_SLOW})",
    "RSI_X = RSI(Close, {RSI_N})",
]

2️⃣ 進出場條件
entry_expr = "(Close > SMA_S) AND CROSSUP(Close, SMA_F)"
exit_expr  = "CROSSDOWN(Close, SMA_F)"


支援：

AND / OR / NOT

> < >= <=

CROSSUP(a, b) / CROSSDOWN(a, b)

3️⃣ 參數數值
template_params = {
    "MA_FAST": 20,
    "MA_SLOW": 120,
    "RSI_N": 14,
}

Walk-Forward 要不要開？

在 src/config.py：

wf.enable = True   # 開
wf.enable = False  # 關


開啟後：

會自動選參

報表只顯示 OOS（驗證期）績效

常見錯誤怎麼辦？
❌ ModuleNotFoundError（缺套件）

代表你沒有用 .venv 裡的 python 跑。

請用這個跑：

.\.venv\Scripts\python.exe main.py

❌ 抓不到資料

檢查股票代號是否正確（台股要 .TW）

確認有網路

❌ Python 版本問題

不要用 3.14

建議 3.11 ~ 3.13

哪些檔案你平常會碰？

你只需要動這幾個：

tickers.txt        # 股票清單
src/config.py      # 策略 / 參數 / 回測設定
main.py            # 執行（通常不用改）

哪些結果一定會產生？

❗ 不論賺或賠，每支股票都會產生報表

❗ 不會自動幫你「過濾虧錢結果」

最短使用流程（懶人版）
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py


然後打開：

reports/index.html