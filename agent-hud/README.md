# Agent HUD

Agent HUD 是一個本機執行的 AI Agent 戰情面板，同時顯示 Agent 任務狀態與 Windows 系統資源使用情況。介面以繁體中文呈現，並支援語音輸入任務指令。

## 功能

- 介面使用繁體中文；Copilot、Gemini、Muse 等服務名稱保留原名。
- HUD 介面文字可直接選取並複製。
- 以任務卡片顯示 Copilot、Antigravity、Gemini 和 Muse；同一代理可同時管理多個獨立任務。
- 可在「待機」、「執行中」、「等你確認」和「已完成」之間切換狀態，調整進度或重置 Agent。
- 可依狀態篩選任務、搜尋代理名稱或任務、手動新增／編輯／刪除任務並複製任務。
- 可拖曳任務卡片把手重新排序；支援滑鼠和手機觸控，順序保存在目前瀏覽器。
- 顯示 Agent 統計摘要和即時連線狀態；伺服器更新失敗時會顯示提示。
- 顯示 CPU、RAM、C: 磁碟活動時間、GPU 使用率，以及實體網路介面的傳送／接收速率。
- 透過 Server-Sent Events 即時推送 Agent 狀態和系統指標。
- 使用瀏覽器語音辨識輸入任務，支援粵語、國語和英文；辨識完成後會更新 Agent 任務，並嘗試複製指令到剪貼簿。
- 搜尋、任務編輯、任務對話回覆及聊天輸入欄均可使用旁邊的麥克風按鈕口述；文字會先填入欄位，確認後再搜尋或送出。任務對話的輸入框、麥克風和送出按鈕並列，以精簡輸入區高度。
- AI 聊天支援 Gemini、Muse 和獨立的 Copilot SDK 對話；可在 HUD 切換並延續本機歷史對話。

## 系統需求

- Windows
- Node.js 18 或更新版本
- Microsoft Edge 或 Google Chrome（語音辨識功能需要瀏覽器支援）
- Copilot SDK 聊天需要 Node.js 20.19+ 或 22.12+。

Copilot SDK 需要 npm 套件。首次使用前，請在專案資料夾執行一次 `npm install`；不使用 Copilot SDK 時，HUD 核心功能仍使用 Node.js 內建模組。

## 啟動

1. 首次使用時，在專案資料夾執行 `npm install`。
2. 在 Windows 檔案總管中雙擊 `start.bat`。
3. 批次檔會啟動 Node.js 伺服器，並優先以 Chrome App 模式開啟面板；找不到 Chrome 時改用 Edge。
4. 也可以在專案資料夾的終端機執行：

   ```powershell
   node server.js
   ```

   然後在瀏覽器開啟 <http://localhost:3456>。

伺服器只監聽 `127.0.0.1:3456`，供本機使用。`start.bat` 使用 `node --watch`，修改伺服器檔案時會自動重新啟動；手動啟動時則可直接執行 `node server.js`。

## 使用方式

- 點擊 Agent 狀態標籤可依序切換狀態。
- 使用 `-20%`、`+20%` 調整進度；進度達 100% 時會自動切換為「已完成」。
- 點擊「重置」可將 Agent 還原為待機狀態。
- 使用上方狀態篩選和搜尋欄快速找到 Agent；在卡片上點「編輯」修改任務，或點「複製」複製任務內容。
- 拖曳卡片右上方的把手即可調整任務排序；手機請按住把手並移到目標位置。
- 點擊「🎙️ 指令」開始語音輸入，再次點擊可停止。首次使用時，請允許瀏覽器存取麥克風。
- 在搜尋、任務編輯、任務對話回覆或聊天欄按麥克風，可將口述內容填入欄位；內容不會在辨識後自動送出。
- 點擊左上角的語音語言按鈕，可在粵語、國語和英文之間循環切換。
- 任務對話回覆可勾選「自動轉送到 VS Code 目前選取的 Copilot Chat 並按 Enter」；只會轉送到唯一開啟的 `agent-hud` VS Code 視窗。橋接使用 Windows PowerShell 內建的 UI Automation 尋找 Chat 頁籤與輸入欄，不需要 AutoHotkey，也不使用固定座標或 Ctrl+Alt+I；找不到目標時會停止並顯示錯誤。未勾選時仍使用原有 HUD 回覆佇列。
- 點擊「AI 聊天」可使用 Gemini、Muse 或 Copilot SDK；使用「歷史對話」清單切換 HUD 對話，並可建立新對話或刪除本機記錄。
- 全介面採瀏覽器標準字級與一致的控制項對齊；一般按鈕最少高度為桌面 48px、手機直向 54px／橫向 44px。頂部工具列按鈕為 40px／44px／40px，搜尋輸入框高 38px，麥克風依桌面、手機直向及橫向分別為 40px、48px、40px。
- 手機版支援直向單欄與橫向單欄寬卡片，針對 iPhone 7 Plus 調整觸控與版面；搜尋和麥克風位於工具列右上方。各尺寸使用 `100dvh` 適應可視高度，不顯示頁面或任務清單捲軸；任務清單和任務對話訊息均可手勢上下滑動，聊天空白處也可滑動訊息。

## Gemini 和 Muse 聊天連線

HUD 支援兩種連線方式：

### 使用已登入的 Chrome 網頁（不需要 API 金鑰）

1. 在 Chrome 開啟並登入 Gemini 或 Muse，切換至要繼續的聊天。
2. 開啟 `chrome://extensions`，啟用「開發人員模式」，選擇「載入未封裝項目」，並選取專案中的 `chrome-extension` 資料夾。
3. 以 Chrome 開啟 Agent HUD；點擊「AI 聊天」，選擇「Chrome 網頁」，按「重新整理分頁」，再選取對應的聊天分頁。
4. 點「新對話」後送出的訊息會發到所選的既有網頁聊天；HUD 會顯示從 HUD 送出的訊息與新回覆。HUD 的「新對話」只建立 HUD 本機記錄，不會在供應商網站開新聊天。要切換到另一個網頁聊天，先在 Chrome 開啟該聊天，再於 HUD 建立新對話並選取它；要真正開始全新對話，先在供應商網站建立新聊天。

擴充功能只在 Agent HUD、`gemini.google.com` 和 `muse.ai` 執行，不要求 cookies 權限；它會讀取所選聊天頁面上顯示的內容，以便取得回覆。HUD 的歷史記錄保存在目前瀏覽器本機，刪除 HUD 記錄不會刪除服務供應商保留的網頁聊天。

### 使用供應商 API

若 API 在你的地區與帳戶可用，可建立金鑰：

- Gemini：[Google AI Studio API keys](https://aistudio.google.com/apikey)
- Muse：[Meta Model API](https://dev.meta.ai/docs)

將金鑰設為 Windows 使用者環境變數（不要貼到網頁或提交到原始碼）：Gemini 使用 `GEMINI_API_KEY`，Muse 使用 `MODEL_API_KEY`。設定後重新啟動 Agent HUD。API 使用量及任何費用依各供應商帳戶方案和配額而定。

### 使用 Copilot SDK

1. 在 HUD「AI 聊天」的聊天服務選擇「Copilot（SDK）」。
2. 如果尚未登入，先安裝 [GitHub CLI](https://cli.github.com/)（Windows 可執行 `winget install --id GitHub.cli`），再於終端機執行 `gh auth login`，使用同一個 GitHub 帳戶完成登入。Copilot SDK 不會共用 GitHub Copilot CLI 的 `copilot login` 狀態。
3. 點「新對話」並傳送訊息。SDK 會使用 GitHub CLI 的登入狀態；不需要在 HUD 輸入 API key。未登入時，HUD 會顯示登入提示。
3. SDK 對話會保存為獨立工作階段，並可透過 HUD 歷史對話繼續；它不會讀取或寫入 VS Code 現有的聊天記錄，也不會執行工作區工具。

此功能使用 Copilot 帳戶方案的用量與限制。聊天訊息會傳送至 GitHub Copilot。刪除 HUD 歷史項目只會刪除瀏覽器中的本機記錄，不會刪除 SDK 在本機 Copilot 資料目錄保存的工作階段。

## Agent 狀態資料

Agent 與任務資料儲存在專案根目錄的 `agent-status.json`。伺服器會在檔案不存在時建立預設資料；舊版單一任務格式會在讀取時轉為預設任務。手動編輯並儲存後，頁面也會即時收到更新。

每個 Agent 可包含多個任務，每個任務以唯一 `id` 區分：

```json
{
  "id": "copilot",
  "name": "Copilot",
  "tasks": [
    {
      "id": "chat-session-uuid",
      "task": "整理專案文件",
      "status": "working",
      "progress": 20,
      "updatedAt": "",
      "summary": "已完成文件結構整理，下一步驗證連結。",
      "messages": [
        { "id": "message-uuid", "role": "user", "text": "整理專案文件" },
        { "id": "reply-uuid", "role": "assistant", "text": "已完成文件整理。" }
      ],
      "pendingReplies": []
    }
  ]
}
```

`status` 可使用 `idle`、`working`、`waiting` 或 `done`。`progress` 為 0 至 100 的數值。不同 chat/session 應使用不同任務 ID，並在同一 session 的每次回報中重複使用該 ID。

Copilot 回報的使用者訊息、助理回覆與結論會保存在 `agent-status.json`。助理訊息可附上最多 8 個、每個最多 200 字元的 `choices`；HUD 會把它們顯示為按鈕，點擊後直接將所選文字送入該 session 的回覆佇列。HUD 的回覆會出現在對話中，並留在該 session 的待處理佇列，直到 Copilot 回合讀取並確認。HUD 顯示的是可分享的摘要和選項，不包含私有思考過程。

## HTTP API

伺服器提供以下端點：

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/` | 傳回 HUD 網頁 |
| `GET` | `/events` | 建立 Server-Sent Events 連線，接收 `agents` 和 `metrics` 事件 |
| `GET` | `/api/status` | 取得目前 Agent 狀態 JSON |
| `POST` | `/api/status` | 新增或更新指定 Agent 的任務狀態、任務文字或進度 |
| `DELETE` | `/api/status` | 刪除指定 Agent 的任務 |
| `GET` | `/api/replies?id=copilot&taskId=...` | 取得指定 session 尚未確認的 HUD 回覆 |
| `POST` | `/api/replies` | 將 HUD 回覆加入對話並排入 session 佇列 |
| `DELETE` | `/api/replies` | 確認已處理指定回覆 |
| `GET` | `/api/chat/config` | 查詢 Gemini 和 Muse API 金鑰設定，以及 Copilot SDK 是否安裝／符合 Node.js 版本（不回傳金鑰） |
| `POST` | `/api/chat` | 傳送 Gemini、Muse API 或 Copilot SDK 聊天訊息 |

`POST /api/status` 接受 JSON；以 `id` 指定 Agent、`taskId` 指定獨立任務。相同 session 的狀態更新需重複使用同一個 `taskId`：

```json
{
  "id": "copilot",
  "taskId": "chat-session-uuid",
  "status": "working",
  "task": "整理專案文件",
  "progress": 20
}
```

第一次使用新的 `taskId` 時必須提供 `task`；後續回報可只更新狀態或進度。若省略 `taskId`，會更新舊版相容用的 `default` 任務。伺服器會將進度限制在 0 至 100，並更新 `updatedAt`。`DELETE` 請求使用相同 JSON 格式，但只需提供 `id` 與 `taskId`。

回報對話時，可在同一個狀態 JSON 中加入 `summary` 與新訊息 `messages`；每則訊息使用唯一 `id`、`role`（`user` 或 `assistant`）和 `text`。助理訊息可選擇加入字串陣列 `choices`，HUD 會顯示可點擊的回覆按鈕。HUD 回覆請以 `{ "id": "copilot", "taskId": "...", "text": "..." }` 傳送至 `POST /api/replies`；選項按鈕會額外帶上 `choiceMessageId`，由伺服器確認該選項仍有效。若加入 `"forwardToVscode": true`，訊息會經 Windows PowerShell UI Automation 送到唯一開啟的 `agent-hud` VS Code 視窗目前選取的 Copilot Chat 並按 Enter，不會再加入一般 HUD 回覆佇列。未加入或設為 `false` 時維持原有佇列行為。Copilot session 在下一回合以 `GET /api/replies` 讀取後，使用 `DELETE /api/replies` 確認已處理。

對話鏡像儲存在本機 `agent-status.json`，不是從 Copilot 取得的舊聊天記錄；只會顯示 session 回報的訊息。

聊天請求格式如下；`conversationId` 可省略，用來延續同一服務的對話。Copilot SDK 使用它的 session ID：

```json
{
  "provider": "gemini",
  "prompt": "Hello",
  "conversationId": "previous-response-id"
}
```

## 系統指標備註

- CPU 和 RAM 由 Node.js 定期取樣，約每 2 秒更新一次。
- C: 磁碟活動時間使用 Windows 效能計數器查詢，約每 5 秒更新一次。
- 網路速率彙總啟用中的實體網路介面，以傳送／接收位元組計數差值換算，約每 2 秒更新一次。
- GPU 優先使用 `nvidia-smi`；無法使用時改以 Windows GPU 3D Engine 計數器查詢。實際可用性依顯示卡、驅動程式和 Windows 效能計數器而異。
- GPU 使用率或溫度可能因硬體與查詢方式而無法取得。

## 專案檔案

| 檔案 | 用途 |
| --- | --- |
| `server.js` | HTTP API、即時事件、系統指標取樣與檔案監看 |
| `index.html` | HUD 介面、Agent 操作、語音辨識、聊天歷史與即時更新 |
| `agent-status.json` | Agent 初始狀態及持久化資料 |
| `chrome-extension/` | 受限權限的 Chrome 擴充功能，橋接 HUD 與 Gemini/Muse 網頁聊天 |
| `automation/hud-to-vscode.ps1` | Windows PowerShell UI Automation 腳本，將 HUD 任務回覆送到 VS Code Copilot Chat |
| `start.bat` | 啟動伺服器並優先以 Chrome App 模式開啟面板 |
