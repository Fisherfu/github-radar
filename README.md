# GitHub Radar：每日 GitHub 工具雷達

每天抓 GitHub 今日熱門榜和最近 7 天新建的熱門項目，用本機 LLM 依你的方向挑出 5 個，
寫成一頁繁體中文日報。不需要 GitHub 帳號、API 金鑰或付費模型。

## 用法

```powershell
py -3.14 -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\github-radar check     # 檢查 GitHub 和 Ollama 連得上
.venv\Scripts\github-radar run       # 寫今天的日報到 reports\GitHub日報_YYYY-MM-DD.md
.venv\Scripts\github-radar run --no-llm   # 不用 LLM，改用關鍵字比對
```

每天自動跑（Windows 工作排程器，預設 07:00）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 -Time 07:00
# 移除：Unregister-ScheduledTask -TaskName "GitHub Radar" -Confirm:$false
```

電腦在 07:00 沒開的話，開機後會補跑一次。執行紀錄寫在 `logs\radar.log`。

## 寄信

設定和 StockAlert 相同。把 `.env.example` 複製成 `.env`，填入寄件的 Gmail 和它的應用程式密碼
（不是登入密碼，在 https://myaccount.google.com/apppasswords 建立，帳號要先開兩步驟驗證）。
`.env` 不會進 git。`SMTP_PORT` 是 465 走 SSL，其他走 STARTTLS。

```powershell
.venv\Scripts\github-radar mail        # 寄出最新一份日報
.venv\Scripts\github-radar run --mail  # 跑完直接寄
```

## 在 GitHub Actions 上每天跑

`.github/workflows/daily.yml` 每天 07:00（台灣時間）在 GitHub 的機器上跑，電腦不用開。
它在 Actions 裡啟動 Ollama 容器、下載同一個模型、產生日報、寄信，再把日報和去重紀錄 commit 回倉庫。
需要在倉庫的 Settings → Secrets and variables → Actions 加五個 secret，名稱和值都和 StockAlert 相同：
`SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`SMTP_PASS`、`MAIL_TO`。在 Actions 頁面按「Run workflow」可以手動跑一次。
GitHub 的排程可能延遲幾分鐘到半小時以上。Actions 機器只有 CPU，LLM 步驟會比你的電腦慢。

## 設定（config.toml）

- `interests`：你關心的方向，用白話寫。LLM 依這幾條打相關度。
- `keywords`：沒有 LLM 時用的關鍵字。
- `shortlist` / `picks`：每天細讀幾個、日報放幾個。
- `dedupe_days`：幾天內報過的項目不再重複。
- `[llm] model`：Ollama 模型，預設 `qwen3:4b-instruct`。

## 流程

1. **收集**：熱門榜（爬 github.com/trending）加上搜尋 API 的「N 天內新建、星數最多」，合併去重。
2. **過濾**：剔除封存的、成人或攻擊類關鍵字的、`dedupe_days` 內報過的。
3. **初排**：依「每天新增星數」排序，取前 `shortlist` 個。熱門榜項目用今日新增星數，新項目用總星數除以天數。
4. **細讀**：抓每個項目的 README 前 3000 字和授權、建立日、最後更新時間。
5. **判斷（LLM）**：每個項目一次呼叫，輸出 JSON：相關度 0 到 3、類別、它是什麼、對你有什麼用。
6. **體檢（規則）**：授權、多久沒更新、建立幾天、星數與 fork 比例（刷星跡象），都由公開資料計算。
7. **挑選**：相關度 ≥ 2 的依（相關度、星數成長）排序取前 `picks` 個，寫 Markdown 和一份 JSON 紀錄。

## 設計選擇

- **LLM 只寫判斷，不寫事實。** 「安不安全」那一行由規則計算。小模型會編，所以不讓它對授權或維護狀態下結論。
- **README 當不可信內容。** 提示詞把 README 包在分隔符裡，並要求忽略裡面的指令。LLM 沒有任何工具可呼叫，
  最壞的情況只是摘要寫錯，不會執行動作。
- **固定流程，不用自主迴圈。** 每天的步驟都一樣，讓 LLM 決定下一步沒有好處，只會增加不穩定和耗時。
  LLM 用在真正需要判斷的地方：相關度和白話摘要。
- **LLM 失敗就退回關鍵字比對。** Ollama 沒開或回傳的 JSON 壞了，日報照樣產生，並在「執行備註」寫明。
- **只用標準函式庫。** 執行不需要安裝任何套件，排程比較不會壞。
- **不登入也能跑。** 未登入的 API 額度是每小時 60 次（搜尋 10 次），一次執行大約用 15 到 25 次。
  要更高額度可設環境變數 `GITHUB_TOKEN`。

## 已知限制

- 熱門榜是爬網頁，GitHub 改版就會抓不到（會在備註寫明，新項目那一半仍可用）。
- `qwen3:4b-instruct` 打分偏粗，相關度 3 分常有並列，這時由星數成長決定順序。
- 刷星偵測只是一條簡單規則（星數 ≥ 1000 但 fork 少於 2%），會漏判也會誤判。
- 一次執行約 2 到 3 分鐘，大多花在 12 次 LLM 呼叫上。

## 測試

```powershell
.venv\Scripts\ruff check . ; .venv\Scripts\pytest -q
```

測試用假的 GitHub 和假的 LLM，不連網。

## 來源

流程參考「GitHub 尋寶獵人 AI Skill」（MIT，Gifsaint / 令狐AI複利實驗室）裡的每日尋寶雷達：
熱門榜加上近期新建項目、依方向挑 5 個、每個三句白話、排除報過的項目。程式碼重新寫過。
