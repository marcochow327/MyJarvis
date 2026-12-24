# OpenJarvis — Jarvis 全息指揮艙桌面系統

<img src="assets/ultron-banner.png" alt="Open Ultron: the glowing red neural orb next to the word ULTRON" width="820">

# Talk to your PC or your phone. It answers. Then it does the work.

### One free, open-source assistant for Windows and Android. Ask it anything out loud, or switch on **Pilot** and it uses the mouse or the touchscreen for you.

> 🎉 **New: Ultron is on your phone.** Ultron for Android 1.0.6 is out as a test version. **[Download the APK and see what's new](https://github.com/codeWithNitish01/OpenUltron/releases/tag/android-v1.0.6-test)**

| 💻 **On your PC** | 📱 **On your phone** |
| :---: | :---: |
| <img src="assets/pilot-demo.gif" alt="Pilot on Windows: an AI cursor clicks Calculator's buttons by itself and gets 42, then 56" width="400"> | <img src="assets/android-pilot.webp" alt="Pilot on Android, two real runs on a demo page: it scrolls and likes two posts, and it writes a comment and asks before posting it" width="330"> |
| *"Pilot mode. Add 12 and 30."* Then: *"Now multiply 7 by 8."*<br>An AI cursor clicks it all. Nobody touches the mouse. | *"Scroll down to Sam's post and like it."*<br>It scrolls and taps by itself.<br>Before it posts a comment, it asks **Yes or No**. |

**$0. Windows 10/11 and Android. No subscription, no account with us.**

[![Stars](https://img.shields.io/github/stars/codeWithNitish01/OpenUltron?style=social)](https://github.com/codeWithNitish01/OpenUltron/stargazers)
[![License](https://img.shields.io/badge/license-Apache%202.0-green)](LICENSE)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6)](#on-your-pc-windows)
[![Android](https://img.shields.io/badge/Android-test%20version%201.0.6-3DDC84)](#on-your-phone-android)
[![Price](https://img.shields.io/badge/price-%240-brightgreen)](#is-it-really-free)

**[⚡ Get it](#get-it)** · [What you can say](#what-you-can-say) · [All features](#everything-it-does) · [PC + phone together](#pc-and-phone-together) · [vs. Skydive](#pilot-vs-openai-skydive) · [Privacy](#privacy)

</div>

---

## 核心功能一覽（Features）

| 💻 **PC (Windows 10/11)** | 📱 **Phone (Android)** |
|---|---|
| 1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node.js 22.22+](https://nodejs.org) | 1. Download [`Ultron-1.0.6-test-arm64.apk`](https://github.com/codeWithNitish01/OpenUltron/releases/tag/android-v1.0.6-test) on your phone |
| 2. Clone the repo and [install it](#on-your-pc-windows) | 2. Open it and allow the install |
| 3. Double-click **`Start Ultron.cmd`** | 3. Pick how it thinks: your PC, a free AI key, or Google Gemma on the phone itself |
| 4. Say **"Ultron, what's the weather?"** | 4. Tap the orb and ask **"What's the weather in Pune?"** |

### 2. 本機與網上模型雙軌整合
- **LocModel 本機模型**：自動讀取 LocModel GGUF 模型清單並顯示名稱、檔案大小與狀態（已下載／未下載／運行中）；未下載模型先顯示大小與 SSD 目標路徑（嚴禁寫入 `D:` HDD）確認後再下載；切換模型自動卸載舊模型以釋放 VRAM，關閉 App 時自動釋放 GPU 記憶體。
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
- **全息數據投影**：回覆中的結構化數據（如各區氣溫、對比數據）會自動於中央全息區以科技化資訊圖表呈現，對話框則保持簡短文字與語音播報。

### 5. 桌面操控、記憶、排程與系統安全
- **三段式私隱護欄**：支援「純本機（Strict）／雲端脫敏（Redact Secrets）／標準（Standard）」一鍵切換，送出雲端前自動遮罩 API Key、密碼與 Token，並保留本機雲端呼叫紀錄。
- **安全執行邊界與操作還原**：白名單動作直接執行並記錄；非白名單動作透過 OpenUltron Pilot 彈窗確認後才執行；支援「多步驟預覽 → 單次批核 → 一鍵還原（Plan → Approve → Undo）」、本機資料夾讀寫權限管理及 Windows UI Automation 精準操控。
- **跨對話記憶與排程**：本機 SQLite 儲存長期記憶；基於 `croniter` 支援排程每日廣東話簡報及資料夾新檔案監控。
- **API 防護、DPAPI 與效能遙測**：
  - 本機 API 受 `Origin` ＋ `X-Jarvis-Token` CSRF 防護，雲端 API Key 以 **Windows DPAPI** 加密儲存，狀態檔採用線程鎖與原子寫入。
  - 支援 30 / 90 / 180 天資料保留政策與一鍵清除記憶／雲端紀錄／操作日誌。
  - 整合 `agent-hud`（CPU、RAM、GPU、VRAM 百分比長條及 Agent 狀態）、效能遙測圖表（STT / TTFT / LLM / TTS 延遲與 VRAM 峰值）及 Windows 系統匣常駐程式 `JarvisTray.exe`。

---

## 啟動、診斷與手動重建（Quick Start & Manual Rebuild）

| 💻 **To your PC** | 📱 **To your phone** |
|---|---|
| 🌦️ *"Ultron, what's the weather, and when's my first meeting?"* | 🌦️ *"Will it rain tomorrow?"* |
| ⏰ *"Ultron, remind me to call Mom at 7."* | ⏰ *"Remind me in 20 minutes to check the oven."* |
| 👀 *"Ultron, what's on my screen?"* | 📷 Point the camera at a menu and tap **Translate** |
| 📧 *"Ultron, any new mail from my boss?"* | 🅿️ *"Remember that I park on level 3."* Later: *"Where did I park?"* |
| 🎵 *"Ultron, pause the music."* | 🔦 *"Turn on the flashlight."* *"Volume 40."* *"Next song."* |
| 🖱️ *"Pilot mode. Open YouTube and play lo-fi music."* | 🎯 Tap the crosshair: *"Open Clock and set an alarm for 7."* |
| ✍️ *"Pilot mode. Post on X: I just taught my PC to listen to me."* It waits for your **"yes"** before it posts. | ✍️ *"Write Lovely photo under Asha's post."* It waits for your **Yes** before it posts. |

<sub>The two recordings at the top are real runs: Calculator on Windows, and a demo page on an Android emulator. The other Pilot lines are examples of what you can ask. How far Pilot gets depends on the app and on the AI model you use.</sub>

---

## Everything it does

| | 💻 **PC** | 📱 **Phone** |
|---|:---:|:---:|
| Ask by voice, get a spoken answer | ✅ | ✅ |
| Type instead of talking | ✅ | ✅ |
| **Pilot**: clicks or taps, scrolls and types in your apps | ✅ | ✅ Android 11+ |
| Asks before it posts, sends, buys or deletes | ✅ | ✅ |
| Weather, news and web search | ✅ | ✅ |
| Reminders | ✅ | ✅ in your clock app |
| Alarms and timers | ✅ as reminders | ✅ |
| Remembers what you tell it | ✅ | ✅ |
| Music, volume, open an app | ✅ | ✅ |
| Camera: ask about what you show it | ✅ | ✅ front, back or both |
| Works offline | ✅ with Ollama | ✅ with Google Gemma |
| Free AI keys, or your own paid one | ✅ | ✅ |
| Orb and humanoid looks, 7 colours | ✅ | ✅ |
| Wake word "Ultron", hands-free | ✅ | Tap to talk for now |
| Voice ID: answers only your voice | ✅ | |
| Calendar and Gmail | ✅ | Through your linked PC |

### 💻 On the PC

- **Hands-free.** The "Ultron" wake word and speech-to-text run offline. Answers come back in a deep, metallic voice.
- **Voice ID.** It learns your voice on your PC and ignores the ones it doesn't recognise, like the TV or a friend shouting "Ultron".
- **Pilot.** It drives Windows apps and websites with its own red cursor, and reuses the windows and tabs you already have open. Press **Esc twice** or move the mouse to stop it.
- **Instant commands.** Time, volume, media, brightness, lock and opening apps take about 0.1 s, with no AI call.
- **Your day.** Reminders, a morning brief, Google Calendar, and Gmail that reads and drafts but never sends.
- **Vision mode.** Show your webcam a meal or a product and ask about it. Hold up an open palm to make Ultron stop talking.
- **"What's on my screen?"** A model on your own PC looks and explains. The screenshot stays there.
- **PC care.** System status, app usage, start-up apps, closing apps and clearing temporary files.
- **Browser, files and clipboard.** It opens web pages, reads them, clicks and types in them, opens your files, and reads your clipboard when you ask.
- **Telegram.** Send a text or a voice note from anywhere and get a voice reply.
- **Languages.** English, Hindi and Brazilian Portuguese.
- **The looks.** A floating orb on your desktop and a full-screen HUD. Prefer a face? Say *"humanoid mode"*.

<div align="center">
<img src="assets/ultron-looks.png" alt="The Ultron HUD on the PC: the red neural orb on the left, the humanoid Sentinel hologram on the right" width="820">
</div>

### 📱 On the phone

- **Instant commands.** Alarms, timers, reminders, flashlight, volume, battery, music, calls, opening apps and settings pages. They need no AI key, and all but playing a new song work without internet.
- **Pilot.** It reads the buttons on the screen, then taps, scrolls and types for you. A **STOP** button stays on top. It refuses banking, payment and password apps, and never types into password boxes.
- **Camera.** Translate a menu, ask what something is, or count calories, with the back camera, the front one, or both at once.
- **Weather, news and web search**, with no PC needed.
- **Memory.** *"Remember that I park on level 3."* It stays on the phone. Passwords, codes and card numbers are never kept.
- **Three ways to think.** Your PC's brain, free keys from OpenRouter, NVIDIA or Google, or Google's Gemma on the phone itself (2.5 GB, once), which is private and works in airplane mode.
- **No surprise bills.** Claude and OpenAI keys work too, but only after you switch one on and accept the cost warning.
- **Keys stay safe.** They're encrypted with the Android Keystore and left out of backups.

<div align="center">
<img src="assets/android-screens.webp" alt="Ultron on Android: the humanoid look, a French menu translated by the camera, a remembered parking spot on a real Pixel 10, the free and paid AI keys, and linking to a PC" width="820">
</div>

<sub>**This is a test version.** It has run on real Xiaomi, Honor, Samsung, Motorola and Pixel phones. Pilot and the newest fixes still need more of them: [tell us how it goes on yours](https://github.com/codeWithNitish01/OpenUltron/issues/150). There's no Play Store or iPhone version yet.</sub>

---

## PC and phone together

Scan a QR code once, and the phone uses your PC's AI, its tools and its voice, with one shared chat history. Ask about your calendar from the kitchen, and the PC looks it up. When the PC is off, the phone carries on by itself and adds its chats to the history later.

The link runs over [Tailscale](https://tailscale.com), so only your own devices can reach your PC. [How to link them](android/README.md#link-your-pc-once).

---

## Pilot vs. OpenAI Skydive

| | OpenAI Skydive | **Open Ultron** |
|---|---|---|
| Price | Paid ChatGPT Pro or Business Premium plan | **Free** |
| Runs on | macOS and Windows | **Windows 10/11 and Android** |
| Region limits | Pro: not yet in the EEA, UK or Switzerland | **None from us** |
| Open source | No | **Yes, Apache 2.0** |
| Works without internet | Not stated | **The voice assistant does** (local model). Pilot needs a model to plan clicks. |
| How it sees your screen | Live video of your whole desktop | Button and field names as text, plus one picture of a window only when an icon has no name |
| Asks before risky actions | Yes | Yes |
| Stop it | Esc twice, or take the mouse | Esc twice, or move the mouse |
| Ignores other voices | Not stated | **Yes** |

<sub>Skydive details from [OpenAI's announcement](https://openai.com/index/meet-skydive/), checked December 17, 2026. We haven't raced them, so we don't claim Pilot is faster. Open Ultron is not affiliated with OpenAI.</sub>

---

## Quick start

### On your PC (Windows)

You need **Windows 10/11**, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Node.js 22.22+](https://nodejs.org) and a microphone.

```bash
git clone https://github.com/codeWithNitish01/OpenUltron.git
cd OpenUltron
uv sync --extra desktop --extra voice --extra ultron-desktop --extra browser
cd frontend && npx -y npm@11.19.0 install && cd ..
```

Grab a free key at **[build.nvidia.com](https://build.nvidia.com)** (starts with `nvapi-`) and set up the free model router in [steps 3 and 4](#3-free-nvidia-nemotron-api-key). Then double-click **`Start Ultron.cmd`** and try:

> **"Ultron, what's the weather?"** … then **"Ultron, pilot mode. Open Calculator and add 12 and 30."**

Pilot looks at up to 8 screens per request. For a long job it stops and asks; say *"keep going"* and it carries on.

### On your phone (Android)

1. On the phone, download `Ultron-1.0.6-test-arm64.apk` from the [release page](https://github.com/codeWithNitish01/OpenUltron/releases/tag/android-v1.0.6-test), open it and allow the install. It's a test version, so Android will warn you that it isn't from the Play Store.
2. Choose how Ultron should think: **Link my PC**, **AI key** (free from OpenRouter, NVIDIA or Google), or **On this phone** (Gemma, best with 6 GB of memory or more). You can add the others later.
3. Tap the orb and talk, or type. The camera button is on the left.
4. For Pilot, tap the crosshair and allow **Ultron Pilot** in Android's Accessibility settings. It switches itself off after 5 quiet minutes and when the phone locks.

The timers, alarms, flashlight and volume work before you add any key. More in [android/README.md](android/README.md).

---

## Privacy

**On the PC**

- Everything listens on `127.0.0.1` only. Telemetry from upstream is switched off.
- Your wake word, speech-to-text and voiceprint stay on your PC. Only the text of your request goes to the AI model you chose, and the voice assistant can run fully local.
- API keys, one-time codes and card numbers are scrubbed before anything reaches a cloud model.
- "What's on my screen" uses a **local** vision model; those screenshots never leave your PC.
- Vision mode sends one webcam frame per question to a free cloud vision model. It's never saved.
- When you ask about your mail, calendar or the web, that text goes to the model you chose, like any request.
- Pilot's driver is a free cloud model by default; you can point `ULTRON_PILOT_MODEL` at another one. Pilot sends the AI the **names** of the buttons on screen. Only to click an icon with no name does it send one picture of that one window to a free cloud vision model, never while a password field is showing, and Ultron doesn't log the picture. That model provider's own policy applies.

**On the phone**

- What you ask goes only to the AI you chose. With Gemma it stays on the phone.
- Web searches go to DuckDuckGo or Wikipedia, news to Google News, and your city to Open-Meteo. No key or account is sent with them.
- Speech-to-text uses your phone's own speech service.
- Pilot sends the words on the screen to your AI. Card numbers and one-time codes are hidden first.
- On its free plan, Google may use what you send to improve its products.

Full write-up: [SECURITY-ASSESSMENT.md](SECURITY-ASSESSMENT.md). Found a vulnerability? Please open a private security advisory instead of a public issue.

---

<details>
<summary><b>📖 Full setup guide</b> (local models, free API keys, model router, keys file, running on macOS/Linux)</summary>

## How it fits together

```
 you ──voice──▶ orb / HUD ──▶ Ultron server (127.0.0.1:8000)
                                   │
                                   ├──▶ OmniRoute (127.0.0.1:20128) ──▶ NVIDIA Nemotron (free)
                                   │                                 └─▶ OpenRouter :free models
                                   └──▶ Ollama (127.0.0.1:11434) ── local fallback + vision
```

## Requirements

| | |
|---|---|
| OS | Windows 10/11 for the desktop orb, Pilot and most PC control (opening apps by name also works on macOS). The server, CLI and HUD also run on macOS/Linux. |
| Python | 3.11 – 3.13 |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Python package manager |
| [Node.js](https://nodejs.org) 22.22+ | HUD frontend + OmniRoute |
| [Ollama](https://ollama.com/download) | Local models (optional but recommended) |
| [Rust](https://rustup.rs) | Only for the native extension (`--group desktop-native`) |
| A microphone | For voice |

## 1. Install

> For a non-interactive / agent-driven setup checklist, see [`docs/getting-started/voice-assistant.md`](docs/getting-started/voice-assistant.md).

```bash
git clone https://github.com/codeWithNitish01/OpenUltron.git
cd OpenUltron
uv sync --extra desktop --extra voice --extra ultron-desktop --extra browser --group desktop-native
cd frontend && npx -y npm@11.19.0 install && cd ..
```

Drop `--group desktop-native` if you do not have Rust installed; everything still works, a little slower.

## 2. Local LLM (Ollama)

1. Install Ollama from [ollama.com/download](https://ollama.com/download) and start it.
2. Pull the default fallback model (≈2 GB, runs on 4 GB VRAM or CPU):

   ```bash
   ollama pull qwen3.5:2b
   ```

3. Check it answers:

   ```bash
   ollama run qwen3.5:2b "Say hi in five words"
   ```

Want a different local model? Pull it and set `OMNIROUTE_LOCAL_FALLBACK=<model>` (step 5). The same model is used for "what's on my screen" unless you set `ULTRON_VISION_MODEL`.

**Fully offline?** Skip steps 3–4. Ultron answers from Ollama whenever OmniRoute is unreachable. Expect slower replies (≈2–3 s to first word on a mid-range GPU vs. under 1 s on the cloud).

## 3. Free NVIDIA Nemotron API key

NVIDIA hosts Nemotron models for free (rate-limited) on its developer API.

1. Go to **[build.nvidia.com](https://build.nvidia.com)** and sign in or create a free NVIDIA Developer account.
2. Search for **Nemotron** and open a model page.
3. Click **Get API Key** (sometimes shown as *Generate API Key*) and copy the key. It starts with `nvapi-`.
4. Keep it somewhere safe. You will paste it into OmniRoute in the next step, and optionally into `cloud-keys.env`.

**Optional second provider: OpenRouter.** Sign in at [openrouter.ai](https://openrouter.ai), open **Keys** → **Create Key** (starts with `sk-or-`). Models whose name ends in `:free` cost nothing. Having two providers means one being rate-limited does not stop Ultron.

> Free tiers change. If a model disappears, pick another free one in OmniRoute; no code changes needed.

## 4. OmniRoute (free model router)

OmniRoute is a local OpenAI-compatible gateway. Ultron sends every chat to it, and it tries your free models in order, falling back automatically.

1. Install and start it:

   ```bash
   npm install -g omniroute
   omniroute --no-open
   ```

   On Windows, set `OMNIROUTE_SERVER_HOST=127.0.0.1` first so it only listens locally (the desktop app does this for you).

2. Open the dashboard at **http://127.0.0.1:20128**.
3. Under providers, add **NVIDIA** with your `nvapi-…` key, and **OpenRouter** with your `sk-or-…` key if you have one.
4. Create a **combo** named exactly **`ultron-free`** and add models in this order:
   1. an NVIDIA Nemotron model (fast "lightning"/"nano" variants first, bigger ones second)
   2. one or two OpenRouter `:free` models
5. Keep client API-key auth **off** for local use. Ultron calls OmniRoute from the same machine without a key.

> **Keep OmniRoute's storage key stable.** OmniRoute encrypts saved provider keys. Put a fixed `STORAGE_ENCRYPTION_KEY` in `~/.omniroute/.env` (any long random string, e.g. `openssl rand -hex 32`). Without it, your saved keys become unreadable after a restart.

Using a different combo name? Set `OMNIROUTE_MODELS=<name>`. Pilot uses a free NVIDIA model through OmniRoute by default; set `ULTRON_PILOT_MODEL` to pick another.

### Or skip OmniRoute: use Gemini, OpenAI, Claude, GLM or any other AI directly

Put two lines in your keys file (step 5) and Ultron talks to that provider itself:

```ini
ULTRON_PROVIDER=gemini
GEMINI_API_KEY=your-key
```

| `ULTRON_PROVIDER` | Key name | Default model |
|---|---|---|
| `gemini` | `GEMINI_API_KEY` ([Google AI Studio](https://aistudio.google.com/apikey)) | `gemini-3.8-flash` |
| `openai` | `OPENAI_API_KEY` | `gpt-6-luna` |
| `claude` | `ANTHROPIC_API_KEY` | `claude-haiku-5-5` |
| `glm` | `ZAI_API_KEY` ([Z.ai](https://z.ai)) | `glm-5.3-flash` |
| `deepseek` | `DEEPSEEK_API_KEY` | `deepseek-chat` |
| `openrouter` | `OPENROUTER_API_KEY` | `nvidia/nemotron-3.5-lightning:free` |
| `nvidia` | `NVIDIA_API_KEY` | `nvidia/nemotron-3.5-lightning-30b-a3b` |
| `custom` | `ULTRON_API_KEY`, plus `ULTRON_API_BASE=https://…/v1` | set `ULTRON_BRAIN_MODEL` |

`custom` covers any other OpenAI-compatible service (Groq, Mistral, Together, LM Studio and so on). `ULTRON_BRAIN_MODEL=<model>` picks another model from your provider. If the provider fails, Ultron falls back to your local Ollama model. One provider at a time: for automatic failover between several, use OmniRoute.

## 5. Your keys file

Create `~/.openjarvis/cloud-keys.env` (on Windows: `C:\Users\<you>\.openjarvis\cloud-keys.env`). The desktop app loads it at start and never logs the values. It lives outside the repo, so it can never be committed.

```ini
# Required for the cloud brain (also stored in OmniRoute)
NVIDIA_API_KEY=nvapi-xxxxxxxx
OPENROUTER_API_KEY=sk-or-xxxxxxxx

# Optional: your name. Swapped in on THIS PC only, never sent to a cloud model.
ULTRON_CREATOR=YourName

# Optional: Telegram bot (get a token from @BotFather)
TELEGRAM_BOT_TOKEN=

# Optional: Gmail read + draft (use a Google "App password", not your real password)
GMAIL_ADDRESS=
GMAIL_APP_PASSWORD=

# Optional: Google Calendar secret iCal URL (Calendar settings → "Secret address in iCal format")
GOOGLE_CALENDAR_ICS=

# Optional tuning
ULTRON_HOME_CITY=
OMNIROUTE_LOCAL_FALLBACK=qwen3.5:2b

# Optional: talk to the orb in another language (example: Brazilian Portuguese)
ULTRON_STT_LANGUAGE=pt
ULTRON_REPLY_LANGUAGE=Brazilian Portuguese
ULTRON_VOICE=pt-BR-AntonioNeural
ULTRON_DESKTOP_STT=small
```

`ULTRON_STT_LANGUAGE` is the Whisper language code the orb listens for (default `en`). Use a multilingual Whisper model with it (`small` or `base`, not the default `base.en`). `ULTRON_REPLY_LANGUAGE` makes the orb always answer in that language, and `ULTRON_VOICE` picks a matching Edge neural voice. In the HUD, pick **Settings → Language you speak → Português (Brasil)**.

Then set the model in `~/.openjarvis/config.toml`:

```toml
[intelligence]
default_model = "ultron-free"
```

## 6. Run it

**Windows (desktop app with the orb):**

```powershell
.venv\Scripts\pythonw.exe -m ultron.ultron_desktop --open
```

or double-click **`Start Ultron.cmd`**. This starts OmniRoute and the Ultron server hidden, shows the tray icon and floating orb, and opens the HUD. Right-click the orb or tray icon for options (mute mic, private offline voice, quit).

**Any OS (server + HUD in the browser):**

```bash
uv run ultron gui
```

Then open **http://localhost:5173/ultron**.

**Talk to it:** say **"Ultron"**, then your question. Or click the core in the HUD. Say **"pilot mode"** (or press **PILOT** in the HUD) to let it drive.

> Only one listener runs at a time. While the HUD's mic is on, the floating orb pauses itself so you are not answered twice. Turn the HUD mic off (or close it) and the orb resumes within ~8 seconds.

## More about the voice assistant

- **Voice ID.** On first start Ultron asks you to read three short sentences and learns your voice. The voiceprint is a small file in `~/.openjarvis`, made by a local model, and never leaves your PC. Say "learn my voice" to redo it, or "forget my voice" to turn it off (both are also in Settings → Your voice).
- **The neural orb.** The HUD's core is a live WebGL2 dust cloud: it ripples as you talk, folds tighter the harder Ultron thinks, spins two rings while a tool runs and pulses as it speaks. Open `/ultron?orbdemo` to tour every state; Settings → Core switches back to the classic sphere.
- **Two looks.** Say *"Ultron, humanoid mode"* (or *"back to the orb"*), or pick it in Settings → Look. Your choice is remembered.
- **Safety.** Approval gates on side effects, an action log, CSRF + DNS-rebinding protection. Your name is swapped in on your PC after the reply comes back, never sent to the model.
- **The whole OpenJarvis framework.** Agents, skills, presets, memory backends, evals and the learning loop are all still here via the `ultron` CLI:

  ```bash
  uv run ultron                     # chat in the terminal
  uv run ultron init --preset deep-research --force
  uv run ultron ask "Summarize this repo"
  uv run ultron doctor              # check your setup
```
  ```
- **手動完整重建（前端 UI 改動 + 重新編譯 `.exe`）**：
  ```powershell
  cd C:\Users\Marco\Documents\GitHub\OpenJarvis\frontend
  npm run build
  ```
  > 自動執行 `tsc -b && vite build --bypass-lock && npm run build:exe`，自動停止並重啟運行中的 `JarvisTray.exe`，更新 `JarvisDesktop.exe` 與桌面捷徑 `Jarvis Desktop.lnk`；已開啟的 App 視窗會於 2 秒內自動熱更新。
- **只重新編譯 `.exe`（僅改動啟動器／系統匣／圖示）**：
  ```powershell
  cd C:\Users\Marco\Documents\GitHub\OpenJarvis
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1
  ```
- **自動化測試與打包**：
  ```powershell
  cd C:\Users\Marco\Documents\GitHub\OpenJarvis

  # 執行 Python unittest 與前端 Vitest
  .\scripts\run_tests.ps1

  # 打包可攜版 dist\OpenJarvis-Portable.zip（如已裝 Inno Setup 則產生安裝檔）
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
- **後端改動提示**：若只修改 Python 後端（`src/ultron/...`），無需執行 `npm run build`，關閉並重開 `JarvisDesktop.exe` 即可生效。

---

## 目錄結構

| 路徑 | 用途 |
|---|---|
| `JarvisDesktop.exe` | Windows 原生桌面啟動檔（無黑窗，可釘選至工作列） |
| `scripts/launcher/JarvisDesktop.cs` | `JarvisDesktop.exe` 啟動器 C# 原始碼 |
| `scripts/launcher/JarvisTray.cs` | Windows 系統匣常駐程式原始碼（編譯為 `JarvisTray.exe`） |
| `scripts/build_exe.ps1` | 建置後自動檢查靜態資源並編譯 `.exe` 的 PowerShell 腳本 |
| `scripts/run_tests.ps1` | 一鍵執行 Python 與前端自動化測試 |
| `scripts/installer/` | Inno Setup（`OpenJarvis.iss`）與可攜版打包腳本 |
| `Start_Jarvis_Desktop.bat` | 終端機備用啟動腳本（適合執行 `--check`） |
| `configs/jarvis_desktop.toml` | Jarvis 桌面設定範本（路徑、模型、語音、手勢、白名單） |
| `src/ultron/jarvis_desktop/` | Jarvis 桌面後端模組（模型、STT/TTS、KWS、安全防護、DPAPI、遙測、路由） |
| `src/ultron/` | OpenUltron 核心引擎、Agent、記憶、排程、Pilot 與 FastAPI 伺服器 |
| `frontend/` | React + TypeScript + Three.js 全息指揮艙前端原始碼 |
| `jarvis-chrome-bridge/` | Chrome 擴充功能（免 API Key 橋接 Gemini / Grok / Muse） |
| `agent-hud/` | 系統資源與 Agent 狀態檔案（`agent-status.json`） |
| `rust/` | 原生 Rust 擴充模組（`openjarvis_rust`） |
| `tests/` | Python 單元測試與整合測試套件 |
| `.github/workflows/jarvis-ci.yml` | GitHub Actions CI 自動化測試與建置工作流 |
