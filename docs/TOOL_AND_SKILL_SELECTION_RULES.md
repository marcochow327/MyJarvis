# MyJarvis 工具與 Skill 選型規則及「唔好做」清單

> 基準環境：Windows 11 · 64GB RAM · RTX 3060 12GB VRAM · Xeon E5-2673 v3 · SATA SSD + HDD（所有模型一律放 `E:\AI-Models` SSD，**嚴禁寫入 `D:` HDD**）。

---

## 一、 三條硬否決紅線（Fail-Fast Veto）

凡候選工具、模型或 Skill 觸犯以下任何一條，**直接淘汰，唔再評分**：
1. **硬體紅線**：在 RTX 3060 12GB VRAM + 64GB RAM 上無法透過量化／CPU Offload 於合理時間內運行（例如需 24GB+ VRAM 或單鏡數小時），或目標路徑指向 `D:` HDD。
2. **資產衝突紅線**：要求推翻已鎖定成果（婚禮影片鎖定段、MapBible 58 張肖像、正交正北地圖、已下載模型）。
3. **黑盒／來源不明紅線**：未公開原始碼、無明確授權、或未經安全審計的第三方 Skill（**只借方法論，絕不盲裝**）。

---

## 二、 五維加權評分準則（滿分 100）

| 維度 | 權重 | 評分準則 |
|---|---|---|
| **硬體與效能適配** | 30% | 0 VRAM = 100；≤6GB = 90；≤10GB = 75；≤12GB = 60；>12GB = 否決 |
| **授權與商業風險** | 20% | MIT / Apache 2.0 / BSD = 100；社群／研究條款 = 65；商業按次 API = 40；未知 = 0 |
| **現有資產相容度** | 20% | 是否無縫接軌現有工作流且不破壞已交付資產 |
| **維護狀態與生態** | 15% | 官方活躍度、文件完整度、Windows 原生支援 |
| **單一職責與可逆性** | 15% | 是否輕量、易於 15 分鐘小測試、可無痛移除 |

---

## 三、 重疊組最終決策（已核實）

- **桌面操作與測試（組 3）**：保留 **MyJarvis（OpenJarvis/OpenUltron）** ＋ **Playwright（`microsoft/playwright`，Apache 2.0，Chromium-only）**；借鏡 **NOCA** 批准／完成證明與 **`agent-desktop`**（Apache 2.0）的 `@ref` + `STALE_REF` 機制強化 `uia_tools.py`；淘汰 **Freefall**。
- **3D／遊戲資產（組 4）**：僅以 **`Hunyuan3D-2mini`**（6–12GB VRAM，留意 Tencent Community License 不含 EU/UK/南韓）作 MapBible 靜態道具試點；**Google GNM**（`google/gnm`，Apache 2.0）留作 MyJarvis 遠期人頭 Avatar；**`nb3-pixel-scene-craft`** 只借 greybox 鎖版面方法；淘汰 **Myriakin**。
- **遊戲特效／介面（組 5）**：統一保留 **`patch-gg/pixelfx`**（MIT，244 特效）＋打擊感 Juice、Tab Bar 微動效、Foil 閃卡與導演表方法；淘汰重疊且來源不明的 **OpenFX 108**。
- **影片與圖像（組 6）**：本機主力 **Wan 2.2 5B（ComfyUI）** ＋ **Z-Image** ＋ **ReActor**（小學童臉永不換）；**Qwen-Image 2.1 GGUF**（Qwen Research License）作本機圖像候選；**Kling** 僅作大動作難鏡按鏡後備；淘汰 **Wan2.2 A14B**、**LTX 2.5**、**FaceFusion** 及 **3 個未公開拍片 Skill**。

---

## 四、 Z-Image 路徑核實備忘

- 已於 `E:\AI-Models\image\z-image-turbo\z-image-turbo-Q8_0.gguf`、`E:\AI-Models\image\qwen-image-2.1\qwen_image_2.1-Q4_K.gguf` 與 `E:\AI-Models\image\wan2.2-ti2v-5b\Wan2.2-TI2V-5B-Q8_0.gguf` 核實檔案存在（**無需重下**）。
- `C:\Users\Marco\AppData\Local\LocModelData\settings.json` 目前 `"images_dir": ""`，LocModel 顯示缺檔屬設定路徑未指向 `E:\AI-Models\image` 所致。

---

## 五、 永久「唔好做」清單（Do-Not-Do）

1. **Wan2.2 A14B**（3060 單鏡 ~8.2 小時）
2. **LTX 2.5**（需 ~24GB VRAM）
3. **Hunyuan3D-2.1 完整管線**（需 ~29GB VRAM；只考慮 `2mini`）
4. **Freefall**、**Myriakin**、**FaceFusion**、**OpenFX（108 像素特效）**
5. **3 個未公開拍片 Skill**及任何未經審計的第三方 Skill
6. **NVIDIA NOCA 本體**（WSL2 + Docker 過重，只借方法）
7. **`nb3-pixel-scene-craft` 等距重做**（與 MapBible 正交正北地圖衝突）
8. **嚴禁寫入 `D:` HDD**；**婚禮影片小學童臉永不換、鎖定段永不重做**；**MapBible 無耶穌肖像絕不擅自生成**。
