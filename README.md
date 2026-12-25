# MyJarvis — Jarvis 全息指揮艙桌面系統

以 **MyJarvis** 架構開發的 Windows 桌面 AI 助理系統，整合 **LocModel 本機模型**、**網上模型 API / Chrome 橋接**、**廣東話即時語音聽寫與多引擎朗讀**、**MediaPipe 手勢操控＋虛擬背景**及 **Three.js 3D 全息神經球介面**。堅持私隱優先、本機儲存記憶與設定，並刻意**不接入 Gmail 與日曆**。

> 📱 **Android 夥伴端（選用）**：如需於手機遙控或獨立使用，可參閱 [android/README.md](android/README.md)。

---

## 核心功能一覽（Features）

### 1. 全息指揮艙介面（Holographic Command Deck）
- **頂欄佈局**：左側顯示系統名稱、即時狀態徽章、私隱模式與聯網搜尋開關；**正中間**顯示系統時間與日期；右側「效能模式」左邊為模型下拉選單，配合自檢、急停、設定及全螢幕切換。
- **視覺設計**：深空深藍底色配合全息青（Cyan）玻璃擬態切角面板，支援**待機（藍）／聆聽（綠）／思考（琥珀）／回答（青白）／錯誤（紅）**五種即時狀態光色與動畫切換。
- **3D 全息神經球**：以 Three.js 程序化生成多層藍色光環、經緯光絲網與動態粒子，支援**音頻響應脈動**（麥克風輸入及語音輸出）、分層滑桿（0–100%）、手勢／滑鼠拖動旋轉、爆炸分解與合體。
- **VRAM 效能守衛**：針對 RTX 3060 12GB VRAM 紅線設計「效能模式」開關，可一鍵關閉背景粒子、模糊特效與多餘動畫。
- **UI 自動熱更新**：前端建置完成後，透過 SSE `ui_updated` 事件於 **2 秒內**自動清除快取並刷新視窗，無需手動關閉再重開 App。

### 2. 本機與網上模型雙軌整合
- **LocModel 本機模型**：自動讀取 LocModel GGUF 模型清單並顯示名稱、檔案大小與狀態（已下載／未下載／運行中）；未下載模型先顯示大小與 SSD 目標路徑（嚴禁寫入 `D:` HDD）確認後再下載；切換模型自動卸載舊模型以釋放 VRAM，關閉 App 時自動釋放 GPU 記憶體。
- **雙層離線模型策略與本機 Tool-Calling**：
  - **日常語音／HUD 主力**：**Qwen3 4B（約 2.3 GB）** 搭配 `/no_think` 快速模式，可在 RTX 3060 12GB VRAM 內與 CosyVoice2 同時常駐。
  - **深度推理／多步規劃**：**Gemma 4 12B（約 7.8 GB）** 負責複雜程式碼、長文件分析與多步規劃。
  - **原生離線工具迴圈（`--jinja` + `--cache-reuse 256` + `ctx_size = 8192`）**：透過 Top-K 技能篩選器（每次只傳入最相關的 5–6 個離線技能）、平行工具執行（`asyncio.gather`）與 HTTP Keep-Alive 連線池，讓本機 Qwen3 與雲端 Gemini API 直接呼叫系統檢查、檔案檢索、Rust 3D（`ultron-3d`）、本機生圖（`local-image-create`）及 MapBible 技能（`mapbible-biome-kit`、`game-map-create`、`character-glb-create`、`glb-lod-bake`）。若雲端模型回覆「純文字無法生成」，系統會自動改用對應的本機離線技能補救；`approval_gated` 動作仍會先彈窗由你批核。
- **API Key 網上模型**：支援 Google Gemini（預設 `gemini-3.5-flash-lite`）、OpenRouter、xAI Grok、Meta Muse；只要於 `cloud-keys.env` 設有對應 Key 即自動顯示於頂部模型選單，無需手動重複設定。
- **Chrome 桌面／分頁橋接（`jarvis-chrome-bridge`）**：免 API Key 將 Chrome 已登入的 Gemini、Grok、Muse 桌面程式或分頁直連 Jarvis，節省本機算力。
- **SSE 串流回覆與後備詢問**：支援 `/api/jarvis/chat/stream` 串流輸出；若目前模型失敗，會顯示真實錯誤與可用後備模型選擇列，絕不靜默偷換模型。
- **智慧自動路由與聯網搜尋**：依問題複雜度與私隱模式自動選擇「快速模型」或「強模型」（純本機模式強制鎖定本機）；內建可開關的即時聯網搜尋及 hide.me / Proton VPN 輔助面板。

### 3. 廣東話語音輸入、喚醒詞與多引擎朗讀（STT & TTS）
- **廣東話聽寫（STT）與 KWS 喚醒詞**：採用本機 **SenseVoiceSmall ONNX**（原生支援廣東話 `yue`）配合 **Sherpa-ONNX KWS 輕量喚醒詞預篩選**（英文 Jarvis 快速命中；關閉嚴格模式後由 SenseVoiceSmall 離線比對中文別名），支援「Jarvis」、「啟動」、「我想問」、「開咪」及「開麥」喚醒、Push-to-Talk 及自訂麥克風裝置。
- **即時廣東話字幕**：
  - **待機監聽階段**：即時顯示 `監聽：...`，方便確認麥克風有否聽到喚醒詞或指令。
  - **啟動收音階段**：開始收音時立即清空舊字幕，並每 `0.7 秒` 逐步更新辨識中的廣東話字句（無閃爍）。
- **語音取消與雜音過濾**：錄音時說「冇事啦」、「關閉」、「停止」、「取消」等獨立短語，會取消並丟棄這段錄音，不會送給 AI。較長指令如「停止播放音樂」不會被當成取消；若只辨識出「嗯」或重複「嗯」，會忽略這段語音，不會送給 AI。AI 回覆生成中可按輸入框紅色方塊停止。
- **多引擎粵語朗讀（TTS）**：支援逐句串流預載順序播放、一鍵靜音、語音打斷（Barge-in）及連續對話模式，並採用自然稱呼機制（僅首次打招呼稱呼用家名字）：
  1. **Windows 本機即時粵語（預設，最快・0 VRAM・全離線）**：支援 Microsoft `Danny`／`Tracy` 聲線。
  2. **Gemini 3.8 Flash-Lite TTS（次選・0 VRAM）**：自然香港廣東話人設語音。
  3. **Edge Neural 廣東話（免費・~0.5s）**：支援 `zh-HK-WanLungNeural`、`HiuMaanNeural`、`HiuGaaiNeural`。
  4. **CosyVoice2 本機 AI 粵語（RTX 3060 GPU・全離線）**。

### 4. 手勢操控與全息數據投影
- **MediaPipe Hands 連續串流＋未來空間虛擬背景**：支援單手捏合旋轉、雙手捏合縮放（50%–300%）、張掌（約 0.45 秒）爆炸分解、握拳合體、快速張掌橫揮切換工作區；並透過本機 `ImageSegmenter`（`selfie_segmenter_landscape.tflite`）移除室內背景雜物，只保留人物與手部（可於鏡頭列開關「虛景」）。
- **全息數據、圖像與 3D `.glb` 投影**：回覆中的結構化數據（如各區氣溫、對比數據）會自動於中央全息區呈現；透過本機技能生成的圖片（`.png`）與 3D 資產（`.glb`，支援 Three.js 互動旋轉與線框模式）亦會透過 `/api/jarvis/media/file` 即時投影至全息面板，對話框並即時顯示 `tool_start` / `tool_done` 執行進度。
- **技能呼叫中心頂部分類**：支援 **全部 / 3D / Image / Video / Docs / System / Dev** 分類標籤與安全等級篩選。

### 5. 桌面操控、記憶、排程與系統安全
- **三段式私隱護欄**：支援「純本機（Strict）／雲端脫敏（Redact Secrets）／標準（Standard）」一鍵切換，送出雲端前自動遮罩 API Key、密碼與 Token，並保留本機雲端呼叫紀錄。
- **安全執行邊界與操作還原**：白名單動作直接執行並記錄；非白名單動作透過 MyJarvis Pilot 彈窗確認後才執行；支援「多步驟預覽 → 單次批核 → 一鍵還原（Plan → Approve → Undo）」、本機資料夾讀寫權限管理及 Windows UI Automation 精準操控。
- **跨對話記憶與排程**：本機 SQLite 儲存長期記憶；基於 `croniter` 支援排程每日廣東話簡報及資料夾新檔案監控。
- **API 防護、DPAPI 與效能遙測**：
  - 本機 API 受 `Origin` ＋ `X-Jarvis-Token` CSRF 防護，雲端 API Key 以 **Windows DPAPI** 加密儲存，狀態檔採用線程鎖與原子寫入。
  - 支援 30 / 90 / 180 天資料保留政策與一鍵清除記憶／雲端紀錄／操作日誌。
  - 整合系統資源遙測（CPU、RAM、GPU、VRAM 百分比長條及 Agent 狀態）、效能遙測圖表（STT / TTFT / LLM / TTS 延遲與 VRAM 峰值）及 Windows 系統匣常駐程式 `MyJarvisTray.exe`。

---

## 啟動、診斷與手動重建（Quick Start & Manual Rebuild）

- **啟動桌面程式**：雙擊專案根目錄 `MyJarvis.exe`（無黑窗，支援右鍵「釘選到工作列」／Pin to taskbar）或桌面捷徑 `MyJarvis.lnk`（系統匣會自動啟動 `MyJarvisTray.exe`）；終端機偵錯可使用 `Start_MyJarvis.bat`。
- **系統自我診斷（`--check`）**：
  ```powershell
  .\.venv\Scripts\python.exe -m myjarvis.jarvis_desktop --check
  ```
- **手動完整重建（前端 UI 改動 + 重新編譯 `.exe`）**：
  ```powershell
  cd C:\Users\Marco\Documents\GitHub\MyJarvis\frontend
  npm run build
  ```
  > 自動執行 `tsc -b && vite build --bypass-lock && npm run build:exe`，自動停止並重啟運行中的 `MyJarvisTray.exe`，更新 `MyJarvis.exe` 與桌面捷徑 `MyJarvis.lnk`；已開啟的 App 視窗會於 2 秒內自動熱更新。
- **只重新編譯 `.exe`（僅改動啟動器／系統匣／圖示）**：
  ```powershell
  cd C:\Users\Marco\Documents\GitHub\MyJarvis
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1
  ```
- **自動化測試與打包**：
  ```powershell
  cd C:\Users\Marco\Documents\GitHub\MyJarvis

  # 執行 Python unittest 與前端 Vitest
  .\scripts\run_tests.ps1

  # 打包可攜版 dist\MyJarvis-Portable.zip（如已裝 Inno Setup 則產生安裝檔）
  .\scripts\installer\build_installer.ps1
  ```
- **設定與狀態檔案位置**：
  - 預設設定範本：`configs/jarvis_desktop.toml`
  - 使用者覆寫設定：`~/.openjarvis/jarvis_desktop.toml`
  - 偏好與狀態紀錄：`~/.openjarvis/jarvis_desktop_state.json`
  - 雲端 API 金鑰：`~/.openjarvis/cloud-keys.env`（DPAPI 加密，僅存本機，嚴禁提交至 Git）
  - 本機 Session Token：`~/.openjarvis/session.token`

---

## 常用操作速查（Usage Guide）

- **本機喚醒詞「Jarvis」**：直接講「Jarvis」等響聲後講廣東話指令，或一口氣講「Jarvis，今日天氣點樣」直接執行；可於底部狀態列或 `設定 › 音訊與語音` 開關。
- **全域熱鍵**：`Ctrl+Alt+J` 切換語音收音；`Ctrl+Alt+Shift+J`（或頂欄紅色「急停」掣／系統匣選單）立即停止語音、取消待確認操作及煞停 Pilot。
- **免 LLM 快捷指令 & UI Automation**：講「大聲啲」、「細聲啲」、「靜音」、「下一首」、「暫停音樂」即時執行；講「列出 記事本 嘅按鈕」後再講「撳第 3 個」（需確認）。
- **長期記憶與整理還原**：講「記住我鍾意簡短回答」、「忘記…」或「你記得我啲咩」；講「整理下載資料夾」可預覽步驟、單次批核並支援「還原」。
- **VPN 面板**：於 `設定 › 網上模型與省算力` 開啟 hide.me 或 Proton VPN 用戶端並自行登入連線（開啟程式不代表已連上 VPN，亦不保證 Gemini API 可用）。
- **後端改動提示**：若只修改 Python 後端（`src/myjarvis/...`），無需執行 `npm run build`，關閉並重開 `MyJarvis.exe` 即可生效。

---

## 目錄結構

| 路徑 | 用途 |
|---|---|
| `MyJarvis.exe` | Windows 原生桌面啟動檔（無黑窗，可釘選至工作列） |
| `scripts/launcher/MyJarvis.cs` | `MyJarvis.exe` 啟動器 C# 原始碼 |
| `scripts/launcher/MyJarvisTray.cs` | Windows 系統匣常駐程式原始碼（編譯為 `MyJarvisTray.exe`） |
| `scripts/build_exe.ps1` | 建置後自動檢查靜態資源並編譯 `.exe` 的 PowerShell 腳本 |
| `scripts/run_tests.ps1` | 一鍵執行 Python 與前端自動化測試 |
| `scripts/installer/` | Inno Setup（`MyJarvis.iss`）與可攜版打包腳本 |
| `Start_MyJarvis.bat` | 終端機備用啟動腳本（適合執行 `--check`） |
| `configs/jarvis_desktop.toml` | Jarvis 桌面設定範本（路徑、模型、語音、手勢、白名單） |
| `src/myjarvis/jarvis_desktop/` | Jarvis 桌面後端模組（模型、STT/TTS、KWS、本機 Tool-Calling、Rust 3D／MapBible 技能、安全防護、遙測、路由） |
| `src/myjarvis/` | MyJarvis 核心引擎、Agent、記憶、技能、Pilot 與 FastAPI 伺服器 |
| `frontend/` | React + TypeScript + Three.js 全息指揮艙前端原始碼 |
| `jarvis-chrome-bridge/` | Chrome 擴充功能（免 API Key 橋接 Gemini / Grok / Muse） |
| `rust/crates/ultron-3d/` | 原生 Rust 3D 快速管線（`ultron-3d.exe`：GLB／角色／LOD／地圖生成） |
| `others/` | 封存未整合的上游參考模組與 Rust crates |

---

## 已完成升級路線（Phases 1–4）

- **Phase 1 — 全息視覺預覽**：`tool_start` / `tool_done` 即時進度、`/api/jarvis/media/file` 圖像投影，以及 `HoloVisualHUD` 內建 Three.js `.glb` 互動檢視器。
- **Phase 2 — 亞 2 秒極速回覆與穩定性**：確定性技能單輪直出（`fast_direct_reply = true`）、BM25 + 廣東話口語同義詞技能路由，以及 SQLite 連線自動清理。
- **Phase 3 — 多模態「睇我個芒」**：`local-screen-inspect` 技能與「睇我個芒／睇下我個螢幕」即時截圖觸發，離線可直連本機 `Qwen3VL-8B`、線上可走 Gemini Vision。
- **Phase 4 — 3D 場景組裝、分鏡鏈與閉環數據**：新增 `mapbible-scene-assemble`、`local-storyboard-chain`（多鏡本機生圖故事板），以及對話 👍/👎 回饋按鈕（自動脫敏寫入 `~/.openjarvis/datasets/feedback_candidates.jsonl`）。
| `tests/` | Python 單元測試與整合測試套件 |
| `.github/workflows/jarvis-ci.yml` | GitHub Actions CI 自動化測試與建置工作流 |
