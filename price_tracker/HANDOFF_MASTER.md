# 專案總交接手冊（v2.8 零脈絡完整總交付版）

- **交付日期**：2026-11-28 (CST)
- **目前版本**：**v2.8**（全數 29 份正式檔＋`manifest.sha256`，端到端驗證與 SHA-256 100% 通過）
- **適用對象**：任何全新對話或開發者，僅憑本封包即可在零前情提要下完整理解、執行、驗證與接續開發。

---

## 1. 這個專案在做什麼？（Executive Overview）

本專案是一套**「筆電 #2 長期比價追蹤＋階段二 3C 先導卡編譯＋R1–R5 通用加權評分器」**的雙軌自動化系統（同時支援 **Windows 11 本地排程** 與 **Google Sheets 雲端 Apps Script**），用來解決台灣電商買筆電與跨品項比價時的四大痛點：

1. **避免被點數回饋誤導（嚴格實付淨價）**：強制排除 P 幣、mo 幣、蝦幣、紅利等非現金回饋，只以 `標價 − 結帳現折 − 實領折價券` 計算真實入手價。
2. **避免「同名不同機」與客製拆封機混入比價**：為每筆賣場建立複合指紋（`機型_料號_CPU_RAM_SSD_色域_通路[_CUSTOM]`），把客製拆封加裝機、停售下架頁（`STALE_LINK`）、連缺 3 次、未稅與異常標錯價（低於 NT$ 10,000 或高於 NT$ 120,000）全數擋在閘道外，不污染先導卡、歷史低價（ATL）與達標通知。
3. **每日自動追蹤歷史低價（ATL）與買點警示**：累計每日淨價帳本，計算歷史最低價、7／30 日滾動低點與距 ATL 價差，並透過 3 天冷卻防洗版機制派發達標／新低／停售警示。
4. **雙情境 R1–R5 通用加權評分器**：同一套前端評分引擎（權重自動正規化至嚴格總和 100）同時支援「**台加機票 R1–R5 比價**」與「**筆電 #2 候選機比價**」，每日執行後自動產出免手動匯入的零點擊儀表板（`pilot_dashboard_live.html`）與評分器（`scorer_live.html`）。

### 端到端資料流架構
```text
[Excel 編輯 laptops_template.csv / sample_laptops.json]
        │  (channel_csv_importer.py 嚴格剔除 P幣/mo幣/蝦幣/紅利)
        ▼
[local_price_fetcher.py] ──► PChome 24h API v2 + momo 三層 HTML 解析 / 離線 mock
        │
        ▼
[pipeline_orchestrator.py] ──► laptop_normalizer.py (複合指紋 + 白名單)
        │                  └──► pilot_card_compiler.py (嚴格閘道 + NT$10k–120k 防呆)
        ▼
[history_tracker.py] ──► price_history.jsonl → ATL / 7d / 30d / 距 ATL 價差
        │
        ▼
[alert_dispatcher.py] ──► alert_state.json (3 天冷卻防洗版) → Webhook / 摘要
        │
        ▼
[daily_run/latest/] ──► pilot_dashboard_live.html (零點擊儀表板＋警示中心)
                    └──► scorer_live.html (零點擊 R1–R5 評分器)
```

---

## 2. 不可違反的核心約束（Hard Constraints）

1. **候選機型白名單**：僅允許 `16IMH10`、`16AKP10`、`ThinkBook16G8`、`OmniBook3_16`（`sanitize_token` 必須保留底線 `_`）。
2. **淨價計算規則（嚴格排除 P 幣）**：`net_price = max(0, listPrice - instantDiscount - verifiedCoupon)`；`channel_csv_importer.py` 自動偵測並略過 `P幣回饋`／`mo幣`／`蝦幣`／`紅利` 欄位。
3. **先導卡、ATL 與目標價警示閘道**：客製拆封機（`CUSTOM_UPGRADE_EXCLUDED`）、停售頁（`STALE_LINK`）、異常價格（`PRICE_OUT_OF_SANE_RANGE`，NT$ 10,000–120,000，本地 Python 與雲端 GAS 同步生效）、連缺 3 次、未稅與非白名單嚴格阻擋。
4. **權重正規化總和規則**：`normalizeWeights` 採尾項吸收浮點誤差，總和必須嚴格等於 `100`。

---

## 3. 完整檔案地圖（共 29 份正式檔 ＋ `manifest.sha256`）

| 分類 | 檔名 | 版本／狀態 | 核心用途 |
| :--- | :--- | :---: | :--- |
| **本地一條龍管線** | `run_daily_local.py` | v2.8 (Active) | 每日主入口：直讀 CSV/JSON → 查價 → 編排 → ATL → 冷卻警示 → 產出零點擊 `pilot_dashboard_live.html` 與 `scorer_live.html` |
| 本地管線 | `local_price_fetcher.py` | v2.4 (Stable) | 本地即時查價（PChome 24h API v2 + momo + Shopee + CoolPC + 範例網址防呆）與離線 `--mock` |
| 本地管線 | `laptop_normalizer.py` | v2.1 (Stable) | 候選機白名單檢查、複合指紋產生、跨輪次 `diff` 價差與規格異動比對 |
| 本地管線 | `pilot_card_compiler.py` | v2.5 (Stable) | 先導卡嚴格閘道編譯器（含 `PRICE_OUT_OF_SANE_RANGE` 防呆）與靜態 HTML 輸出 |
| 本地管線 | `pipeline_orchestrator.py` | v2.1 (Stable) | 串接 `normalize → diff → compile_cards → dashboard_bundle.json / daily_report.md` |
| 本地管線 | `history_tracker.py` | v2.5 (Stable) | 累積 `price_history.jsonl`，計算 ATL、`min_7d`、`min_30d`、`gap_from_atl` 買點指標 |
| 本地管線 | `alert_dispatcher.py` | v2.5 (Stable) | 目標價／ATL／停售警示評估、`apply_cooldown` 3 天防洗版去重與 Webhook 派發 |
| **Windows 11 維運** | `laptops_template.csv` | v2.3 (Template) | 中文 Excel 賣場追蹤樣板（含 P 幣回饋欄位示範排除） |
| Windows 11 維運 | `channel_csv_importer.py` | v2.3 (Stable) | 中英文表頭 CSV 轉標準 JSON，嚴格剔除 P 幣／紅利回饋 |
| Windows 11 維運 | `run_daily.bat` | v2.4 (Stable) | Windows 一鍵雙擊腳本（支援 `--live` 參數），自動開啟零點擊儀表板 |
| Windows 11 維運 | `setup_windows_scheduler.ps1` | v2.4 (Stable) | PowerShell 一鍵安裝／移除／立即執行 Windows 每日排程（支援 `-Live`、`-WebhookUrl`） |
| **雲端 Google Sheets** | `PriceTracker_Setup.gs` | v2.0 (Stable) | 試算表選單、A–L 欄初始化、排程觸發器與匯出 JSON 對話框 |
| 雲端 Google Sheets | `PriceTracker_AutoFetch.gs` | Round 8 (Stable) | 雲端 PChome 24h API v2 + momo 三層解析 + 指數退避重試 |
| 雲端 Google Sheets | `PriceTracker_StaleCheck.gs` | v2.8 (Active) | 雲端停售／連缺狀態機＋與本地端對齊之 `PRICE_OUT_OF_SANE_RANGE` 防呆 |
| 雲端 Google Sheets | `PriceTracker_BatchRunner.gs` | Round 8 (Stable) | 雲端每日批次查價、`Execution_Log` 稽核記錄與停售 Email 通知 |
| **前端總入口** | `index.html` | v2.8 (Active) | 一頁白話總控台（今日一句話結論、3 檔日常流程、一鍵開啟儀表板／評分器／打包器） |
| **前端互動工具** | `scoring_engine.js` | v2.5 (Stable) | R1–R5 加權評分核心（`normalizeWeights`、`evaluateCandidates`、`extractLaptopImportRows`） |
| 前端互動工具 | `scorer_app.html` | v2.8 (Active) | 雙情境比價評分器（台加機票 / 筆電 #2），支援手動與零點擊 `window.__INITIAL_SCORER_BUNDLE__` 自動載入 |
| 前端互動工具 | `pilot_dashboard.html` | v2.5 (Stable) | 先導卡、Chart.js ATL 趨勢（含 7 日低點／距 ATL 價差）、警示中心與阻擋稽核儀表板 |
| 前端互動工具 | `preset_importer_snippet.html` | Frozen | 獨立權重 JSON 匯入元件片段 |
| 前端互動工具 | `handoff_packager.html` | v2.8 (Synced) | 瀏覽器端 Web Crypto 即時 SHA-256 驗證與一鍵下載打包器（內嵌其餘 28 份正式檔） |
| **設定與測試樣本** | `alert_rules.json` | v2.5 (Config) | 各白名單機型目標淨價與 `cooldown_days: 3` 設定 |
| 設定與測試樣本 | `sample_laptops.json` | Frozen | 4 筆基準測試樣本（2 放行、1 客製機阻擋、1 停售阻擋） |
| 設定與測試樣本 | `r1_r5_default_preset.json` | Frozen | 台加機票 R1–R5 預設權重（35/25/20/10/10） |
| **測試、驗收與封包** | `test_pipeline.py` | v2.8 (25/25 PASS) | Python 管線、PChome API、CSV、異常價、冷卻去重、滾動低點與零點擊 HTML 單元測試 |
| 測試與驗收 | `test_scoring.js` | v2.5 (8/8 PASS) | Node.js 權重正規化、同分決勝、bundle 匯入與 `scorer_app.html` 一致性測試 |
| 測試與驗收 | `run_e2e_verify.py` | v2.8 (Active) | 一鍵全鏈路端到端驗證（Step 0–5：語法、內嵌吻合、編排、Python、JS、GAS 模擬、SHA-256） |
| 測試與驗收 | `build_manifest.py` | v2.8 (Active) | `--sync-packager` 自動同步 `handoff_packager.html` 並重算 `manifest.sha256`；`--verify` 校驗 |
| 交接文件 | `HANDOFF_MASTER.md` | v2.8 (Active) | 本零脈絡總交接手冊 |

---

## 4. 版本演進與驗收紀錄

| 版本 | 核心里程碑 | 驗證結果 |
| :--- | :--- | :--- |
| v2.3 | Windows 11 一鍵排程、`channel_csv_importer.py` 中文 CSV 排除 P 幣 | Python 14/14、JS 7/7、GAS PASS、SHA-256 29/29 |
| v2.4 | 本地 PChome 24h API v2 查價、CSV 直讀、零點擊 `pilot_dashboard_live.html`＋警示中心、`--sync-packager` | Python 16/16、JS 7/7、GAS PASS、SHA-256 29/29 |
| v2.5 | 警示 3 天冷卻防洗版、異常淨價防呆（NT$10k–120k）、7/30 日滾動低點與距 ATL 價差、`scorer_app.html` 匯入 bundle | Python 19/19、JS 8/8、GAS PASS、SHA-256 29/29 |
| **v2.8** | **雲端 GAS 異常淨價防呆對齊、零點擊 `scorer_live.html` 自動產出、完整零脈絡總交接手冊** | **Python 25/25、JS 8/8、GAS PASS（含異常價斷言）、SHA-256 29/29** |

---

## 5. 一鍵執行、維運與驗收指令（One-Line Commands）

- **全鏈路端到端驗收**：`python run_e2e_verify.py`
- **僅跑 Python 測試（25 項）**：`python test_pipeline.py`
- **僅跑 JS 評分引擎測試（8 項）**：`node test_scoring.js`
- **上線前環境與網址健檢**：`python run_daily_local.py --doctor -i laptops_template.csv`
- **離線每日試跑（直讀中文 CSV）**：`python run_daily_local.py -i laptops_template.csv --work-dir daily_run`
- **連網即時查價（PChome 24h API v2 + momo）**：`python run_daily_local.py -i laptops_template.csv --work-dir daily_run --live`
- **Windows 11 一鍵雙擊**：編輯 `laptops_template.csv` 後雙擊 `run_daily.bat`（直接開啟一頁總控台 `daily_run\latest\index_live.html`，內含儀表板與評分器捷徑；評分器在 `daily_run\latest\scorer_live.html`）
- **安裝 Windows 每日 09:00 背景排程**：`.\setup_windows_scheduler.ps1 -Install -Hour 9 -Live`（可加 `-WebhookUrl https://...`）
- **修改程式碼後重封打包器與 SHA-256**：`python build_manifest.py --sync-packager && python run_e2e_verify.py`

---

## 6. 已知邊界與建議 v2.8 下一步方向

1. **真實賣場網址替換**：`laptops_template.csv` 與 `sample_laptops.json` 內目前為範例網址（`EXAMPLE-*`），正式上線前請填入實際追蹤中的 PChome 24h / momo 商品連結。
2. **其他通路解析器擴充**：目前即時查價已原生支援 PChome 24h API v2 與 momo 三層 HTML；若需自動抓取 Shopee 或原價屋（CoolPC）動態價，可於 v2.8 擴充專屬解析器或接上本地 Windows 11 已安裝的 Playwright fallback。
3. **LINE Notify / Discord / Telegram 格式化配接器**：`alert_dispatcher.py` 目前以標準 JSON `{ text, payload }` 送出 Webhook，若要直接對接 Discord (`content`) 或 Telegram Bot API，可在 v2.8 新增 `--webhook-format` 選項。
