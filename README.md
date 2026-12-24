# OpenJarvis — Jarvis 全息指揮艙桌面系統

以 **OpenUltron** 為基底開發的 Windows 桌面 AI 助理系統，整合 **LocModel 本機模型**、**網上模型 API / Chrome 橋接**、**廣東話語音聽寫與多引擎朗讀**、**MediaPipe 手勢操控**及 **Three.js 3D 全息神經球介面**。堅持私隱優先、本機儲存記憶與設定，並刻意**不接入 Gmail 與日曆**。

---

## 專案現況（Project Status）

### 1. 全息指揮艙介面（Holographic Command Deck）
- **視覺設計**：深空深藍底色配合全息青（Cyan）玻璃擬態切角面板，支援**待機（藍）／聆聽（綠）／思考（琥珀）／回答（青白）／錯誤（紅）**五種即時狀態光色與動畫切換。
- **3D 全息神經球**：以 Three.js 程序化生成多層藍色光環、經緯光絲網與動態粒子，支援**音頻響應脈動**（麥克風輸入及語音輸出）、手勢／滑鼠拖動旋轉、爆炸分解與合體。
- **VRAM 效能守衛**：針對 RTX 3060 12GB VRAM 紅線設計「效能模式」開關，可一鍵關閉背景粒子、模糊特效與多餘動畫，確保不與本機大模型搶佔記憶體。

### 2. 本機與網上模型雙軌整合
- **LocModel 本機模型**：自動讀取 LocModel 模型清單並顯示名稱、檔案大小與狀態（已下載／未下載／運行中）；未下載模型先顯示大小與 SSD 目標路徑（嚴禁寫入 `D:` HDD）確認後再下載；切換模型自動卸載舊模型以釋放 VRAM，關閉 App 時自動釋放 GPU 記憶體；自動記住上次選用的模型與設定。
- **網上模型省算力模式**：
  - **API Key 模式**：支援 Google Gemini（預設 `gemini-3.5-flash-lite`）、OpenRouter、xAI Grok、Meta Muse，金鑰僅加密／獨立存於本機 `~/.openjarvis/cloud-keys.env`。
  - **Chrome 桌面／分頁橋接（`jarvis-chrome-bridge`）**：無需 API Key 即可將 Chrome 已登入的 Gemini、Grok、Muse 桌面程式或分頁直連 Jarvis，節省本機算力。
  - **即時聯網搜尋**：內建可開關的網上搜尋能力，方便查詢即時天氣、新聞與外部資料。

### 3. 廣東話語音輸入與多引擎朗讀（STT & TTS）
- **廣東話聽寫（STT）**：採用本機 **SenseVoiceSmall ONNX**（原生支援廣東話 `yue`），支援 Push-to-Talk 與自訂麥克風裝置選擇。
- **多引擎粵語朗讀（TTS）**：可在設定頁自由切換 4 種引擎，並提供一鍵靜音開關與自然稱呼機制（僅首次打招呼稱呼用家名字）：
  1. **Windows 本機即時粵語（預設，最快・0 VRAM・全離線）**：支援 Microsoft `Danny`／`Tracy` 聲線。
  2. **Gemini 3.8 Flash-Lite TTS（次選・0 VRAM）**：自然香港廣東話人設語音。
  3. **Edge Neural 廣東話（免費・~0.5s）**：支援 `zh-HK-WanLungNeural`、`HiuMaanNeural`、`HiuGaaiNeural`。
  4. **CosyVoice2 本機 AI 粵語（RTX 3060 GPU・全離線）**。

### 4. 手勢操控與全息數據投影
- **分層檢視**：拖動「分解程度」滑桿（0–100%），可停在光環逐層展開的任意位置，再旋轉或放大檢視。拖回 0% 或按「合體復原」即可逆向收合。
- **3D 投影台**：拇指和食指捏合，單手拖動旋轉，雙手同時捏合再拉開放大、收近縮小（50%–300%）。張掌或握拳保持約 0.45 秒可分解或合體，快速張掌橫揮切換工作區。亦可用滑鼠拖動、滾輪或「−／＋」縮放；「重置」會合體、回到初始角度及 100% 比例，並恢復自轉。
- **MediaPipe Hands 連續串流＋未來空間虛擬背景**：支援捏合拖動旋轉、張開手掌爆炸分解、握拳合體、揮手切換工作區，並透過本機 `ImageSegmenter`（`selfie_segmenter_landscape.tflite`）移除室內背景雜物，只保留人物與手部於全息空間中以提升辨識準確度（可按鏡頭列「虛景」開關）。
- **全息數據投影**：回覆中的結構化數據（如各區氣溫、對比數據）會自動於中央全息區以科技化資訊圖表呈現，對話框則保持簡短文字與語音播報。

### 5. 系統遙測與安全權限
- **即時系統監控（`agent-hud` 整合）**：左欄即時顯示 CPU、RAM、GPU 與 VRAM（超過 90% 自動轉琥珀／紅色警告）及各 Agent 任務狀態。
- **安全執行邊界**：白名單動作（開啟指定程式／資料夾、切換工作區、控制 3D 檢視）直接執行並記錄；非白名單動作透過 OpenUltron Pilot 彈窗確認後方可執行。設定頁內建本機資料夾讀寫權限管理。

---

## 啟動與自我診斷（Quick Start & Diagnostics）

- **啟動桌面程式**：雙擊專案根目錄的 `JarvisDesktop.exe`（無黑窗，支援右鍵「釘選到工作列」／Pin to taskbar）或使用桌面捷徑 `Jarvis Desktop.lnk`；終端機偵錯可使用 `Start_Jarvis_Desktop.bat`。
- **逐項自我診斷（`--check`）**：
  ```powershell
  .\.venv\Scripts\python.exe -m ultron.jarvis_desktop --check
  ```
- **前端建置（輸出至 `src/ultron/server/static/` 並自動更新 `JarvisDesktop.exe`）**：
  ```powershell
  cd frontend
  npm run build
  ```
- **設定與狀態檔案位置**：
  - 預設設定範本：`configs/jarvis_desktop.toml`
  - 使用者覆寫設定：`~/.openjarvis/jarvis_desktop.toml`
  - 偏好與狀態紀錄：`~/.openjarvis/jarvis_desktop_state.json`
  - 雲端 API 金鑰：`~/.openjarvis/cloud-keys.env`（僅存本機，嚴禁提交至 Git）

---

## 優化與後續功能路線圖（Optimization & Roadmap）

結合 [jarvis.institute](https://jarvis.institute/#product) 的桌面助理設計理念與本專案現有 `src/ultron` 底層模組，以下為後續升級規劃（繼續維持**不接 Gmail 與日曆**原則）：

### 第一級：高優先（安全護欄、即時操控與語音流暢度）
- [x] **三段式私隱護欄＋機密自動脫敏**：支援「純本機（Strict）／雲端脫敏（Redact Secrets）／標準（Standard）」一鍵切換，送出雲端前自動遮罩 API Key、密碼與 Token，並保留本機雲端呼叫紀錄。
- [x] **全域喚出熱鍵與一鍵緊急急停**：任何視窗下按全域熱鍵即時喚出／按住講嘢（`Ctrl+Alt+J`），並設緊急停止熱鍵（`Ctrl+Alt+Shift+J`）與頂欄紅色「急停」掣一鍵煞停所有操作。
- [x] **多步驟預覽 → 單次批核 → 一鍵還原（Outcomes: Plan → Approve → Undo）**：批次檔案整理先列完整步驟清單供一次批核，每步寫入操作日誌，支援一鍵反向還原。
- [x] **本機喚醒詞「Jarvis」、語音打斷（Barge-in）與連續對話模式**：基於本機 SenseVoiceSmall（0 VRAM）離線偵測「Jarvis」，支援語音打斷播報及連續免提對話模式。

### 第二級：效率升級（善用底層 `src/ultron` 現成模組）
- [x] **跨對話長期記憶與可視化管理**：本機 SQLite 儲存記憶，支援「記住／忘記／你記得我啲咩」指令及設定頁檢視與刪除。
- [x] **排程每日廣東話簡報與資料夾監控**：基於 `croniter` 排程定時執行（預設每日 `09:00` 簡報）及資料夾新檔案即時通知。
- [x] **Windows UI Automation 精準操控與免 LLM 快捷指令**：支援 `<50ms` 音量／媒體控制，以及「列出按鈕」＋ 確認點擊其他視窗控制項。
- [x] **智慧自動路由模型**：依問題複雜度與私隱設定自動在「快速模型」與「強模型」之間切換，純本機模式強制鎖定本機。

### 第三級：生態擴充與效能優化
- [ ] **MCP Server 外掛擴充介面**：接駁 `src/ultron/mcp/`，於設定頁直接掛載第三方 MCP 工具（如 Home Assistant、Obsidian、GitHub）。
- [ ] **手機遠端遙控**：透過 Tailscale 接駁 `src/ultron/phone_link.py`，實現手機端下達指令與取用檔案。
- [ ] **專案代碼工作區**：語音檢視 Git 變更、總結分支與撰寫 commit message。
- [ ] **前端 Bundle 分塊與長期 VRAM 監控**：優化 Vite build chunk 體積（消除 `>500 kB` 警告）並強化長時間運行的 VRAM 釋放檢查。

---

## 新功能使用方法

- **本機喚醒詞「Jarvis」**：基於 SenseVoiceSmall（0 VRAM、完全離線）偵測，可直接講「Jarvis」等響聲後講廣東話指令，或一口氣講「Jarvis，今日天氣點樣」直接執行；可於底部狀態列或 `設定 › 音訊與語音` 開關。
- **全域熱鍵**：`Ctrl+Alt+J` 切換語音收音；`Ctrl+Alt+Shift+J`（或頂欄紅色「急停」掣）立即停止語音、取消待確認操作及煞停 Pilot。
- **私隱三模式**：點擊頂欄「脫敏／純本機／標準」徽章或到 `設定 › 私隱與安全` 切換；`純本機` 會封鎖雲端模型與 Edge／Gemini TTS；`雲端脫敏` 會自動遮罩金鑰／密碼／Token。
- **多步驟整理與還原**：講「整理下載資料夾」（或指定資料夾路徑），先預覽所有搬動步驟並一次批核，完成後可在對話氣泡按「還原」一鍵復原。
- **長期記憶**：講「記住我鍾意簡短回答」、「忘記…」或「你記得我啲咩」，亦可於 `設定 › 長期記憶` 管理。
- **免 LLM 快捷指令 & UI Automation**：講「大聲啲」、「細聲啲」、「靜音」、「下一首」、「暫停音樂」即時執行；講「列出 記事本 嘅按鈕」後再講「撳第 3 個」（需確認）。
- **排程簡報與自動路由**：於 `設定 › 例行任務` 啟用每日簡報或新增資料夾監控；於 `設定 › 網上模型與省算力` 設定快速／強模型自動路由。
- **Proton VPN**：於 `設定 › 網上模型與省算力` 開啟已安裝的 Windows 用戶端，然後自行登入及連線；免費方案不能直接選擇國家。開啟程式不代表已連接 VPN，亦不保證 Gemini API 可用。
- **資源監控**：左側 CPU、RAM、GPU 與 VRAM 使用率以百分比長條顯示，目標每 0.2 秒更新；若 NVIDIA NVML 不可用，GPU 改用最多每兩秒查詢一次的 `nvidia-smi` 後備方式。
- **本機資料檔案**：雲端呼叫紀錄 `~/.openjarvis/cloud_calls.jsonl`、記憶資料庫 `~/.openjarvis/jarvis_memory.db`、操作日誌 `~/.openjarvis/journal/`。

---

## 精簡後目錄結構

| 路徑 | 用途 |
|---|---|
| `JarvisDesktop.exe` | Windows 原生桌面啟動檔（無黑窗，可釘選至工作列） |
| `scripts/launcher/JarvisDesktop.cs` | `JarvisDesktop.exe` 啟動器 C# 原始碼 |
| `scripts/build_exe.ps1` | 建置後自動檢查靜態資源並重新編譯 `JarvisDesktop.exe` |
| `Start_Jarvis_Desktop.bat` | 終端機備用啟動腳本（適合執行 `--check`） |
| `configs/jarvis_desktop.toml` | Jarvis 桌面設定範本（路徑、模型、語音、手勢、白名單） |
| `src/ultron/jarvis_desktop/` | Jarvis 桌面後端模組（模型管理、廣東話 STT/TTS、遙測、權限、路由） |
| `src/ultron/` | OpenUltron 核心引擎、Agent、記憶、排程、Pilot 與 FastAPI 伺服器 |
| `frontend/` | React + TypeScript + Three.js 全息指揮艙前端原始碼 |
| `jarvis-chrome-bridge/` | Chrome 擴充功能（免 API Key 橋接 Gemini / Grok / Muse） |
| `agent-hud/` | 系統資源與 Agent 狀態檔案（`agent-status.json`） |
| `rust/` | 原生 Rust 擴充模組（`openjarvis_rust`） |
| `scripts/install/` | 安裝腳本（`pyproject.toml` 打包相依） |
| `tests/` | 測試套件 |
