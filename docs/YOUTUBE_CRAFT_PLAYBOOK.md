# 幣圈報報｜YouTube 製片工藝黃金手冊（YouTube Craft Playbook）

> **維護原則（防退化核心）**：只做「整合與精煉」，絕不無腦堆砌。每輪研究 10 支新片後，僅保留能透過 `videoReview` 客觀驗證優於上一代的 2–3 項升級，並主動淘汰冗餘／衝突的舊規則。
> **Cycle 8 狀態（2026-12-22 午間場）**：`v2.8` 通過 `videoReview` Pass 2 **7.6 / 10** 驗收（Pass 1 為 6.5 / 10），已正式收編進 `video_engine_v2/` 選用函式庫。
> **最新基準版本**：`video_engine_v2` (v2.8 / Expectation Flip + Stablecoin Ebb Tide + 老莫慢速沉穩語速與電視 KPI 最終值鎖定 — 2026-12-22 午間進化版｜Cycle 8 `videoReview` Pass 2 **7.6 / 10** 驗收通過，超越 Cycle 7 的 7.5/10)
> **最新基準評分**：Cycle 8 `videoReview` **`7.6 / 10`** Pass 2 通過 `>= 7.0/10` 收編門檻並超越 Cycle 7 基準 `7.5 / 10`（Pass 1 為 6.5/10；Cycle 7 為 7.5/10；Cycle 5 為 4.5/10）｜歷史參考：Rounds 1–10 終極里程碑 `9.1 / 10`（63.8s / 21鏡 / 3.04s切 / -14.39 LUFS / 0黑幀）

---

## 最新整合版製片黃金法則（精煉固定版）

1. **0–5 秒極速鉤子（Clash-First Hook｜零老派彩條）**：鉤子優先用「觀眾直覺 vs 鏈上現實」的反差問句，以 3D 電影感開場＋反差數據或具象空間尺度衝擊（`v2_scale_metaphor`）在 5 秒內拋出核心矛盾（絕不先唸開場白、絕不放靜態封面、**嚴禁任何 SMPTE 彩條／TV 無訊號／紅白靜態雜訊過場**）。
2. **2.5–3.2 秒緊湊切鏡 & 程式碼強制唯一性**：全片維持 **2.5–3.2s/切** 緊湊節奏，禁用靜態 PPT 矩形框；所有數據圖表採用 **30fps 連續緩動插值（`easeOutCubic` / `easeOutQuart`）** 搭配緩推鏡與頂部章節進度條（`drawChapterRail`）。`pipeline.py` 於建置期強制攔截重複 B-roll／照片／VTuber 片段與同背景主播連播。
3. **虛實無縫混剪（4 媒材強制輪轉＋老莫數據台）**：以「3D 電影 B-roll → 調查證據板／權威語錄（`v2_evidence_board` / `v2_quote_impact`）→ 無框 30fps 動態圖表（`v2_macro_contagion` 全球流動性共振、`v2_leverage_decay` 波動率耗損雙曲線、`v2_orderflow_ledger` 散戶 vs 造市商帳本、`v2_expectation_flip` 直覺 vs 現實翻牌反轉卡、`v2_stablecoin_ebb_tide` 比特幣 × 穩定幣雙軌退潮圖、`v2_hidden_mechanism`、`v2_timeline_domino`、`v2_psychology_gauge`）→ 靜物鎖定穩定化 30fps AI 主播（`dual`＋`solo` 混切）＋實體邊框透視貼合老莫廣播台（`laomo_desk_v2`／`render_laomo_desk_v8`，電視圖形內凹於實體邊框、內陰影＋玻璃反光、指向手以前景遮罩保持在玻璃前方；電視 KPI 直接呈現最終值、不從 0 滾動；老莫口播 `rate -8%`＋句尾 `0.18s` 停頓，沉穩慢速）→ 數據重擊金句（`v2_kpi_slam`）」交替推進，零單調疲乏。**已淘汰**：稀疏的 `v2_dual_contradiction` 分割畫面、線性簡報感的 `v2_flow_chain`（由 `v2_orderflow_ledger` 取代）與畫面內冗餘雙副標（統一為 6px 頂部章節條＋單一左對齊大標，留白 ≥25%）。
4. **嚴格說話者綁定＋靜物鎖定穩定化 30fps AI VTuber（貓左狗右・零貼皮・零波紋・零靜物形變）**：採用 `speaker_vtuber.py` 與經 `vtuber_stabilizer.py` 靜物鎖定穩定化的 `assets/vtuber_speaker_bound_clips/stabilized/*_stab.mp4`（時間中位數錨定攝影棚／麥克風／桌面，動作中的臉與手保持原始清晰、零鬼影），建置期強制校驗 `shot.speaker == beat.speaker`；雙人鏡套用平滑亮度焦點（說話半邊 `+6%`／聽者 `-24%`）與微緩推鏡，僅說話者張嘴與手勢、聽者閉嘴自然反應，嚴禁 2D 嘴型補丁、紙片晃動與音波圖示。**已淘汰**：未穩定化的原始 VTuber 片段。
5. **雙軌字幕與 TTS 數字架構（`text_tracks.py`）**：螢幕字幕一律使用阿拉伯數字與標準符號（如 `$22.0T`、`$3.13億`、`-15.2%`、`11.5倍`、`2026年 $98,000`），口播 TTS 軌則自動展開為明確中文讀法（「點」「美元」「億」「萬」「百分之」），確保零漏單位、零誤讀小數。
6. **語音與視覺毫秒級咬合（WordBoundary ±33ms）＋ 相聲停頓與色彩紀律**：所有滾動數字落地、流向終端徽章、語錄 KPI 與 Slam／Whoosh／Rimshot 音效鎖定 Edge-TTS `WordBoundary` 關鍵字；冷面吐槽前預留 `0.12–0.15s` 呼吸停頓讓包袱落地；單鏡嚴格遵守 Vox × PolyMatter 雙語義色碼與低噪負空間留白。
7. **硬體級音畫交付標準**：1920×1080 @ 30fps、整合響度 `-14.0 ± 0.5 LUFS`、0 黑幀、手機可讀大字 ASS 字幕（`outro.mp3` 嚴格接在最後一句口播之後）。

---

## 已研究 YouTube 影片去重索引（共 90 支，另有腦哥專項 2 支新片，合計 92）

### Baseline（Rounds 1–10，2026-12-19，詳見 `/workspace/evolution_10x/evolution_log.md`）
- `iKsO0ZlK5GM` — 一起學投資 | Investors TW
- `20BEJouWBgY` — ColdFusion
- `9pJjtEeq-N4` — Whiteboard Crypto
- `K8AvTDdhdog` — 志祺七七
- `Oz9zw7-_vhM` — Johnny Harris
- `H5jPJQ5cVGU` — The Plain Bagel
- `3QpdU9LS540` — Bloomberg Originals
- `On-B0WGqOZ0` — Coin Bureau
- `w3EYKuFGJ5c` — James Jani
- `y_b2BL8tViw` — 科技浪 ft. 腦哥 Chill塊鏈

### Cycle 1（2026-12-20 早晨場，10 支）
- `Nj1tPVI7T1k` — 一起學投資 | Investors TW
- `wEk_EUFVfSc` — 腦哥 Chill塊鏈
- `aZHAWKSQXH4` — 志祺七七 ft. 邦妮區塊鏈
- `RYs_mEQ5ZX4` — Benjamin Cowen
- `2WvyOmQ1zzQ` — Coin Bureau
- `W15A7Lf0_fI` — ColdFusion
- `NLtnm_bRzPw` — Vox
- `x1_a20ZDBlU` — MagnatesMedia
- `8xzINLykprA` — Wendover Productions
- `d7SVsqg4Jzk` — PolyMatter

### Cycle 2（2026-12-20 午間場，10 支）
- `_YEWG7SBqC0` — 邦妮區塊鏈 Bonnie Blockchain
- `8rd4-uNkGhs` — 柴鼠兄弟 ZRBros
- `DyAJtcHJe-A` — 腦哥 Chill塊鏈
- `8TdPg5AFx4M` — Nick 美股咖啡館
- `dM8DAIAx124` — Bloomberg Originals
- `q5phNb97WNY` — Bloomberg Originals
- `JMObz0Dgq7M` — Johnny Harris
- `BgCgauWVTs0` — Finematics
- `SbUkmysgXFs` — How Money Works
- `1HmGLV46L60` — Economics Explained

### Cycle 3（2026-12-20 晚間場，10 支）
- `84TtdEOZFJw` — G MONEY（游庭皓）
- `ayGJmKcLBlo` — 清流君
- `Xd_qfASeEFE` — PanSci 泛科學
- `qsW4PnfQJ80` — 曾博恩 ft. 腦哥
- `bBC-nXj3Ng4` — 3Blue1Brown
- `AfmBdKoqq1o` — Coffeezilla
- `Y75duRIVflM` — Patrick Boyle
- `Tt_3e482Pn0` — The Plain Bagel ft. Ben Felix
- `g6UanVOv7lc` — The Economist
- `F3QpgXBtDeo` — Kurzgesagt – In a Nutshell


### Cycle 4（2026-12-21 早間場，10 支）
- `0u4NY-YtVII` — fern
- `5Wq0yv73NpY` — PolyMatter
- `inI0SC3Zj4A` — Patrick Boyle
- `qlKx8uc_ppU` — Vox
- `i2dYqbJi2-g` — Coin Bureau
- `LW25UfcDZrc` — 一起學投資 | Investors TW
- `ApR2m1-rrmA` — 志祺七七
- `ySFqJv-htIE` — 邦妮區塊鏈 Bonnie Blockchain
- `E64cTPnojWc` — 柴鼠兄弟 ZRBros
- `FoJp-pM0R5o` — Bloomberg Television

### Cycle 5（2026-12-21 午間場，10 支）
- `CzbBi0agLNg` — Coffeezilla
- `-Rr3o1S-SQk` — How Money Works
- `Qk6AuhfjvTk` — Economics Explained
- `E7x0GATHDac` — Finematics
- `E_VKZ6dzauo` — Johnny Harris
- `B5iIbdCpjCc` — 腦哥 Chill塊鏈
- `7FXOUkCMzDQ` — 游庭皓的財經皓角
- `czBAyrsIKAc` — 清流君
- `fx-TwzI5vhA` — 科技浪
- `NXMxWERiVak` — 邦妮區塊鏈 Bonnie Blockchain

### Cycle 6（2026-12-21 晚間場，10 支）
- `6YIsxfqqMiU` — 小Lin说
- `x-_WqBv8TFo` — 學吧（LearningPa）
- `01p0X2EdZGI` — 志祺七七
- `KYB0ZlFtgFo` — 柴鼠兄弟 ZRBros
- `uo9gjmDoyn8` — 90後創業家掃地僧
- `8t_7eTxETyg` — Coin Bureau
- `pjNnDQgAvOw` — ColdFusion
- `a4EcjsnM6ro` — fern
- `A5w-dEgIU1M` — Veritasium
- `ggUduBmvQ_4` — Wendover Productions

### Cycle 7（2026-12-22 早晨場，10 支）
- `p5bC9gIP3hQ` — 小Lin说
- `8BN8p5xDkzw` — 小Lin说
- `YTBmskPHk78` — G MONEY（游庭皓｜財經皓角）
- `7OfnoaLTwsM` — 清流君
- `l81O3bZblpU` — 陳修平的師父商學院 ft. 邦妮區塊鏈
- `6LkMI6uvqZY` — Bloomberg Originals
- `XXpqejgnaB0` — Johnny Harris
- `qbSL8VD4wNA` — How Money Works
- `04FRAsU0za0` — Coffeezilla
- `eDbge9-aqmc` — MagnatesMedia

### Cycle 8（2026-12-22 午間場，10 支）
- `OcKl98ZQbMQ` — 小Lin说
- `I6qldK1jHDE` — 腦哥 Chill塊鏈
- `a2vfElquo-s` — 邦妮區塊鏈 Bonnie Blockchain
- `BCY1YAd-Bvc` — 柴鼠兄弟 ZRBros
- `W8gJGuVwClc` — 一起學投資 | Investors TW
- `QmWyQ-BCD8E` — How Money Works
- `x30_deipx-w` — ColdFusion
- `Jz5L3X453Jw` — PolyMatter
- `gcejYnDV-jM` — Bloomberg Originals
- `3MYkncyNQbk` — Coin Bureau

---

## Cycle 1 — 2026-12-20 早晨場（08:16 UTC+8）

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 觀看數 / 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | 一起學投資 | Investors TW | 黃金瘋漲、比特幣裝死：『數位黃金』真的失效了？ | 5,595 / 12:17 | https://www.youtube.com/watch?v=Nj1tPVI7T1k | 開場 5 秒雙資產反差對撞 Hook（黃金狂飆 vs BTC 盤整） |
| 2 | 腦哥 Chill塊鏈 | 比特幣抗量子大進展！幣圈有機會觸底反彈嗎? | 幣圈週報 | 80,108 / 30:47 | https://www.youtube.com/watch?v=wEk_EUFVfSc | 技術催化劑→市場心理→操作節奏的漏斗式週報結構 |
| 3 | 志祺七七 | 比特幣成了美國戰略儲備！加密貨幣真的會變成新未來嗎？ ft. 邦妮區塊鏈 EP 270 | 455,329 / 27:45 | https://www.youtube.com/watch?v=aZHAWKSQXH4 | 雙人對話「追問升級」節奏（代表觀眾吐槽與層層拆解） |
| 4 | Benjamin Cowen | Bitcoin: The Calm Before The Storm? | 124,955 / 18:10 | https://www.youtube.com/watch?v=RYs_mEQ5ZX4 | 單一高信噪比週期圖表＋冷靜數據判讀 |
| 5 | Coin Bureau | Ethereum's Wall Street Takeover | 103,980 / 25:11 | https://www.youtube.com/watch?v=2WvyOmQ1zzQ | 華爾街→L2→ETH 結算層三段式連貫系統視圖 |
| 6 | ColdFusion | Where Did Bitcoin Come From? – The True Story | 2,902,605 / 23:25 | https://www.youtube.com/watch?v=W15A7Lf0_fI | 紀實時間軸進度指示＋3D 隱喻銜接，快切不迷航 |
| 7 | Vox | Why can’t prices just stay the same? | 2,514,941 / 07:31 | https://www.youtube.com/watch?v=NLtnm_bRzPw | 嚴格語義色碼（一概念一色）＋負空間降噪排版 |
| 8 | MagnatesMedia | J.P. Morgan: The Man Who Owned America | 4,380,442 / 18:54 | https://www.youtube.com/watch?v=x1_a20ZDBlU | 2.5D 視差深度＋連續緩推鏡＋重擊音效踩點 |
| 9 | Wendover Productions | Money’s Mostly Digital, So Why Is Moving It So Hard? | 3,786,575 / 20:18 | https://www.youtube.com/watch?v=8xzINLykprA | 金融管線動態光流（Flow-Rail）視覺化吞吐與瓶頸 |
| 10 | PolyMatter | China’s Fundamental Economic Problem | 1,503,140 / 14:55 | https://www.youtube.com/watch?v=d7SVsqg4Jzk | 極簡高反差動態字體＋低噪編輯質感，凸顯核心論點 |

### Cycle 1 小樣實測與 `videoReview` 客觀稽核結果
- **小樣路徑**：`/workspace/daily_evolution/20261220_08/evo_20261220_08.mp4`
- **硬體規格**：`1920×1080 @ 30fps`｜`37.09s`｜`10 鏡（平均 3.71s/切）`｜`-14.5 LUFS`｜`0 黑幀`
- **`videoReview` 評分**：`4.0 / 10`（抓出 `s04+s05` 同背景連播與彩條老派問題 → 已於 Cycle 2 徹底修正）。

---

## Cycle 2 — 2026-12-20 午間場（13:11 UTC+8）

> **研究工具說明**：本輪呼叫 TubeAlfred MCP 時回傳 `402 insufficient_credits`（帳戶剩餘 0 點），已改以公開網頁搜尋與 YouTube 頁面擷取（含 7 支完整逐字稿分析）完成 10 支全新影片深度研究。

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | 邦妮區塊鏈 Bonnie Blockchain | 「以太坊」全爭議超精彩分析！別當傻子了！元老級人物現身說法！ | 1:08:46 | https://www.youtube.com/watch?v=_YEWG7SBqC0 | 正反爭議直球對決框架：先講出市場最尖銳的空頭質疑，再用數據反拆 |
| 2 | 柴鼠兄弟 ZRBros | 5月聯電狂飆救了一票高股息🚀 00919連13季亮燈太強🔴 00403A一進榜破百萬再破記錄 [國民ETF人氣榜2026年6月號] | 21:39 | https://www.youtube.com/watch?v=8rd4-uNkGhs | 高識別章節路標＋紅綠語義色碼排行榜視覺層級 |
| 3 | 腦哥 Chill塊鏈 | 比特幣下跌的關鍵元凶竟然是他？｜幣圈週報 | 26:43 | https://www.youtube.com/watch?v=DyAJtcHJe-A | 「單一元凶懸疑揭曉」敘事鉤子＋突發總經時效張力 |
| 4 | Nick 美股咖啡館 | 我剛花了一百多萬買入四檔股票：熊市買股瘋了嗎？ | 19:02 | https://www.youtube.com/watch?v=8TdPg5AFx4M | 第一人稱真金白銀具體金額＋精確回調百分比（-15%）建立代入感 |
| 5 | Bloomberg Originals | From Bitcoin to DeFi (in 12 Short Years) | 24:13 | https://www.youtube.com/watch?v=dM8DAIAx124 | 12 年歷史高速壓縮時間軸（Milestone Scrub）＋ $3T 里程碑節點推進 |
| 6 | Bloomberg Originals | Dubai’s Billion-Dollar Crypto Underworld (Correct) | 16:58 | https://www.youtube.com/watch?v=q5phNb97WNY | 冷開場衝突金句 → 雙面反差裂解（表面光鮮 vs 鏈上／真實數據真相） |
| 7 | Johnny Harris | Gold Explained, Finally | 32:15 | https://www.youtube.com/watch?v=JMObz0Dgq7M | **實體空間尺度隱喻（Giant Cube）**＋打擊樂／Whoosh 音效踩點，讓抽象兆元數字一眼看懂 |
| 8 | Finematics | Ethereum LAYER 2 SCALING Explained (Rollups, Plasma, Channels, Sidechains) | 10:38 | https://www.youtube.com/watch?v=BgCgauWVTs0 | 極簡深底模組化架構圖＋流暢 30fps 資料節點演進，零多餘裝飾 |
| 9 | How Money Works | You Suck at Investing. | 11:57 | https://www.youtube.com/watch?v=SbUkmysgXFs | 第二人稱挑釁主張 → 2 秒微喜劇反差吐槽 → 立刻拋出百年歷史硬數據（S&P 500 10.4%） |
| 10 | Economics Explained | Hyperinflation is Already Here – You Just Haven't Realised It Yet | 19:27 | https://www.youtube.com/watch?v=1HmGLV46L60 | 歷史冷開場（1922 威瑪共和）直接對映當代總經現象的時代鏡像法 |

### 本輪整合進 `video_engine_v2` 的 3 項關鍵升級（修改檔案：`video_engine_v2/scenes_v2.html`）
1. **新增 `v2_scale_metaphor`（3D 等角空間尺度對比｜源自 Johnny Harris + How Money Works）**：以 30fps `easeOutQuart` 連續長高的兩座 3D 等角發光量體（如黃金 `$22.0T` vs BTC `$1.9T`）具象化抽象兆元市值落差，於 `sync_t` 觸發比例徽章重擊（`11.5x 市值落差`）與擴散震波環。
2. **新增 `v2_dual_contradiction`（斜向雙面反差裂解｜源自 Bloomberg Originals + 邦妮區塊鏈 + 柴鼠兄弟）**：以動態掃描金色斜線裂解畫面，左側呈現「表面敘事／市場恐慌（`-15.2%`）」、右側呈現「鏈上真相／機構掃貨（`+$3.13億`）」，30fps 平滑進度條與數字滾動後於中央重擊判決條。
3. **新增 `v2_timeline_scrub`（10 年演進高速時間軸＋背景色溫切換｜源自 Bloomberg Originals + Economics Explained + Finematics）＋ `drawChapterRail`**：以 30fps `easeOutCubic` 驅動發光游標橫掃 `2017 → 2021 → 2024 → 2026` 節點，每個節點依序彈出光柱與數據卡，背景同步由冷藍平滑升溫至金黃高潮，直接解決 Cycle 1 缺乏鏡頭中段巨幅動態轉場的痛點。

### 本輪主動淘汰／修正的過時與衝突規則
- **徹底淘汰（Golden Rule #1）**：移除「SMPTE 彩條／TV 無訊號／紅白靜態測試條節奏重置」— 頻道主明確判定過時不好笑，`vtuber_clip_library.py` 與本手冊全面禁用。
- **徹底淘汰（Golden Rule #4）**：移除「靜態 PNG 貼 2D 嘴型補丁、紙片人上下左右晃動、音波／音量條圖示」— 全面升級為 `assets/vtuber_v3_clips/` 30fps AI 流暢雙人動畫片段（嚴格貓左狗右、軀幹定錨）。
- **徹底淘汰（節奏紀律）**：禁止連續兩鏡使用同背景 `v2_studio_banter`（Cycle 1 `s04+s05` 痛點）— 本輪 10 鏡完全交替「3D B-roll ↔ 動態空間／反差／時間軸圖表 ↔ 30fps AI 主播（3 種不同情緒片段 `roast_laugh` / `shocked_react` / `outro_wave`）」。

### Cycle 2 小樣實測與硬體 QA 結果
- **小樣路徑**：`/workspace/daily_evolution/20261220_13/evo_20261220_13.mp4`（`26.61 MB`）
- **聯絡表**：`/workspace/daily_evolution/20261220_13/contact_sheet.jpg`
- **硬體規格**：`1920×1080 @ 30fps`（`1,326 frames`）｜`44.20s`｜`10 鏡（平均 4.42s/切，0 同背景連播）`｜`-14.3 LUFS`（True Peak `-4.2 dBFS`，LRA `3.9 LU`）｜`0 黑幀`｜`vtuber_v3_clips` 全程啟用
- **`videoReview` 驗收狀態**：待 `videoReview` 驗收（驗收通過後再 commit/push `scenes_v2.html` 進 `feat/vtuber-30fps-engine-v2`）

- **小樣實測與 `videoReview` 誠實稽核（`/workspace/daily_evolution/20261220_13/evo_20261220_13.mp4`）**：
  - 規格：`41.13s` / `11 鏡`（平均 `3.74s/切`）/ `1920×1080 @ 30fps` / `-14.3 LUFS` / `0 黑幀`。
  - **Pass 1 → Pass 2 修正驗證**：Pass 1 抓出 `$22.0T` TTS 誤讀英文「T」、`v2_kpi_slam` 數字跳格、字幕 `0年` 錯字與主播聲道錯配（評分 `4.0/10`）；修正 `text_tracks.py`（支援 `T/兆` 並修復 `_parse_cn_int` 裸量詞 bug，52/52 單測全過）、`scenes_v2.html`（`v2_kpi_slam` 30fps 連續緩動）與 VTuber 說話者對應後，Pass 2 確認 **TTS、阿拉伯數字字幕、30fps 圖表與數字緩動全數過關**，誠實評分升至 **`5.5 / 10`**。
  - **未完全達標處（列入晚間場 Cycle 3 頭號攻堅）**：`videoReview` 指出既有 `vtuber_v3_clips` 片段表情切換仍偏像靜態姿勢切換、動態流暢度不足，且平均切鏡 `3.74s` 略慢於 `2.5–3.5s` 目標。
  - **GitHub 收編決策**：僅保留已通過 52 項單測與 `videoReview` 驗證的確定性升級（`text_tracks.py` 兆元/量詞修正、`scenes_v2.html` 新增 3 組 30fps 場景與 `v2_kpi_slam` 平滑插值）於本地工作區待晚間場突破 VTuber 流暢度後一併正式 commit/push。

---

## Cycle 3 — 2026-12-20 晚間場（20:10 UTC+8）

> **研究工具說明**：本輪首次呼叫 TubeAlfred MCP 回傳 `402 insufficient_credits`（餘額 0 點），已立即切換為公開網頁搜尋與 YouTube 頁面擷取（含 9 支完整開場逐字稿與真實片長驗證）完成 10 支全新未重複影片深度研究。

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | G MONEY（游庭皓） | 【財經皓角】第312集 AI流動性危急 只有華許能解？｜游庭皓｜GMoney | 16:12 | https://www.youtube.com/watch?v=84TtdEOZFJw | 開場直指「量縮雙面僵局」＋硬總經數字階梯（利率 4.25% / PCE 3.8% / 點陣圖票委），冷靜拆解流動性（極適合老莫與主線宏觀分析） |
| 2 | 清流君 | ETF資產配置年賺27%，再平衡與動態相關性｜效率前緣：同時提高報酬和降低風險 | 18:15 | https://www.youtube.com/watch?v=ayGJmKcLBlo | 反直覺「同時拉高報酬＋降低風險」效率前緣曲線視覺化，用數學幾何說服觀眾 |
| 3 | PanSci 泛科學 | Web 3.0 是什麼？ 下一代網路基礎架構如何去中心化？ | 12:26 | https://www.youtube.com/watch?v=Xd_qfASeEFE | 借力大眾品牌（FIFA / Nike / Adidas）降門檻＋Web1→Web2→Web3 三欄架構演化對比 |
| 4 | 曾博恩 ft. 腦哥 | 【#博音】EP224 | 未來你買的可能不是股票，而是區塊鏈上的股票 ft. 腦哥 | 46:54 | https://www.youtube.com/watch?v=qsW4PnfQJ80 | 雙人對談「時空反差冷開場」＋生活化具象提問（股票全上鏈／買特斯拉），完美對應以太喵×比特汪吐槽追問節奏 |
| 5 | 3Blue1Brown | But how does bitcoin actually work? | 25:15 | https://www.youtube.com/watch?v=bBC-nXj3Ng4 | 深黑高對比畫布＋連續 30/60fps 幾何緩動曲線與光點推進，零雜訊視覺數學敘事天花板 |
| 6 | Coffeezilla | I Accidentally Interviewed SBF And He Hated It | 26:30 | https://www.youtube.com/watch?v=AfmBdKoqq1o | 調查新聞式「衝突高光前置 Hook」＋證據截圖局部聚焦高亮標註（Focus Callout） |
| 7 | Patrick Boyle | What Happens If AI Breaks the Math Behind Bitcoin? | 37:16 | https://www.youtube.com/watch?v=Y75duRIVflM | 歷史微寓言冷開場（1790 倫敦鎖匠）→ 切回現代「BTC 三天暴跌 30%」冷面英式反諷＋紀實照片疊字 |
| 8 | The Plain Bagel ft. Ben Felix | Ben Felix Talks Investing in Crypto, Revolutionary Tech, and Academic Research | 1:01:04 | https://www.youtube.com/watch?v=Tt_3e482Pn0 | 逆共識金句冷開場先顛覆預期，再以雙人學者型問答引出實證數據 |
| 9 | The Economist | Why this crypto crash is different | 8:16 | https://www.youtube.com/watch?v=g6UanVOv7lc | 8 分鐘電影級新聞短片：開場 10 秒拋出 13 倍體量巨變（$3,000億→$4兆），實景空鏡＋編輯部焦點數據卡以 2.5–3.2s 緊湊快切 |
| 10 | Kurzgesagt – In a Nutshell | How The Stock Exchange Works (For Dummies) | 3:34 | https://www.youtube.com/watch?v=F3QpgXBtDeo | 超高密度 3.5 分鐘視覺隱喻教學：用 $60 兆流動資金池與雙色對比每 2.5–3 秒推進一個概念 |

### 本輪整合進 `video_engine_v2` 的 3 項關鍵升級
1. **說話者綁定 30fps AI VTuber 引擎＋唯一性／防連播守衛（`video_engine_v2/speaker_vtuber.py` + `video_engine_v2/pipeline.py`）**：
   - 新增 `render_speaker_vtuber_shot()` 並將 `assets/vtuber_speaker_bound_clips/`（16 支 1080p30 solo/dual 原生 AI 片段）正式接入 `pipeline.py`（`kind: "speaker_vtuber"`），建置期強制校驗 `shot.speaker == beat.speaker`，雙人鏡套用平滑亮度焦點（說話方 `+6%`／聽者 `-24%`）與 30fps 緩推鏡，徹底攻克 Cycle 2 VTuber 動作生硬痛點。
   - `pipeline.py` 新增 `used_media_paths` 唯一性守衛與 `prev_studio_key` 防同背景連播守衛，任何重複 B-roll／照片／VTuber 片段在渲染前直接報錯攔截。
2. **新增 `v2_editorial_callout` 實景紀錄片焦點標註鏡（`video_engine_v2/scenes_v2.html` + `video_engine_v2/render_html_v2.mjs`｜源自 The Economist + Coffeezilla + Patrick Boyle）**：
   - 支援預載真實市場／地標攝影照片，30fps Ken Burns 緩推＋暗調編輯漸層＋WordBoundary 同步脈衝聚光圈、動態引導線與 30fps 連續滾動阿拉伯數字 KPI 卡，讓實景照片升級為經濟學人級別視覺新聞鏡。
3. **新增 `v2_frontier_curve` 30fps 連續緩動效率前緣雙曲線圖（`video_engine_v2/scenes_v2.html`｜源自 3Blue1Brown + 清流君 + Kurzgesagt）**：
   - 深黑數學座標網格＋兩條 30fps `easeOutQuart` 發光貝茲曲線與前導光球＋WordBoundary 同步最佳點躍升徽章，強化財經／配置數據的視覺說服力。

### 本輪主動淘汰／合併的冗餘做法
- **淘汰**：`video_engine_v2` 棚內鏡不再依賴舊版 `vtuber_v3_clips` 通用雙人循環（Cycle 2 實測動作偏靜態姿勢切換）→ 全面改採 `speaker_vtuber.py` + `assets/vtuber_speaker_bound_clips/`（solo × dual 混切＋嚴格說話者亮度焦點）。
- **合併**：將原本靠人工事後檢查的「B-roll／照片去重」與「防同背景主播連播」合併為 `pipeline.py` 建置期硬性斷言，零人為疏漏。

### Cycle 3 小樣實測與硬體 QA 結果
- **小樣路徑**：`/workspace/daily_evolution/20261220_20/evo_20261220_20.mp4`（`24.89 MB`）
- **聯絡表**：`/workspace/daily_evolution/20261220_20/contact_sheet.jpg`（16 格視覺全數複檢通過）
- **硬體規格**：`1920×1080 @ 30fps`（`1,192 frames`）｜**`39.76s`**｜**`14 鏡（平均 2.84s/切，完美達標 2.5–3.2s/切）`**｜**`-13.85 LUFS`**（True Peak `-2.96 dBFS`，LRA `2.70 LU`）｜**`0 黑幀`**｜**`10 支外部媒體素材 100% 唯一零重複`**（3 支 3D B-roll + 3 張真實紀實攝影 + 4 支 speaker-bound 30fps AI VTuber 片段）
- **`videoReview` 評分**：**`7.0 / 10`**（較 Cycle 2 的 5.5/10 提升 +1.5 分，Pass 1 一次過關；VTuber 30fps 流暢度與說話者綁定、`v2_editorial_callout`、`v2_frontier_curve`、2.84s/切 節奏、雙軌字幕與 TTS 單位讀法全數達標，無重大瑕疵）→ 已通過驗證的 `video_engine_v2` 升級（含 Cycle 2）正式 commit/push 至 `feat/vtuber-30fps-engine-v2`

---

## 腦哥式共鳴論述法（Human-Resonant Argumentation）— 2026-12-21 專項研究

> **研究緣起**：頻道主指出 AI 論述「都很理性直接，內容都對，但難以引起人類共鳴」——一件事按理由、證據、現況 1 分鐘就能講完，但好的論述者會用各方想法展開成 10 分鐘，兩者給人的共鳴完全不同；並指定研究 **腦哥 Chill塊鏈**（@brainbrocrypto）最新影片。
> **研究工具說明**：TubeAlfred MCP 回傳 `402 insufficient_credits`（餘額 0 點），改用 YouTube 公開頁面取得頻道影片清單、上架時間與章節；因影片**沒有任何字幕軌**，下載公開音訊後以本機 faster-whisper 轉寫。轉寫有同音錯字與局部漏段（最新一集約 18:06–21:36 的 S&P 報告段漏失），以下引用保留轉寫原樣，時間碼以轉寫段落為準（±數秒）。

### 研究樣本
| # | 影片 | 上架（台北） | 片長 | URL |
|---|---|---|---|---|
| 最新 | 以太坊 3.0 大升級！？ V 神罕見高調喊話 \| 幣圈週報 | 2026-12-20 18:45 | 27:12 | https://www.youtube.com/watch?v=pSg8nFbr2BI |
| 前一集 | 比特幣抗量子大進展！幣圈有機會觸底反彈嗎? \| 幣圈週報 | 2026-12-13 18:45 | 30:47 | https://www.youtube.com/watch?v=wEk_EUFVfSc |
| 前兩集 | 這次不一樣？比特幣走向歸零之路！？\| 幣圈週報 | 2026-12-06 18:54 | 42:11 | https://www.youtube.com/watch?v=SBK8pbAvmwU |

### 一、1 分鐘理性版 vs. 腦哥的完整展開
**最新一集若由 AI 用 1 分鐘講完，大概是：**「幣圈連跌 9 週、恐懼貪婪指數 11（極度恐慌），但出現多項利多：新山寨 ETF 在熊市仍淨流入（SOL 約 6 億、XRP 5.8 億、HYPE 2.7 億美元）、SEC 表明特定去中心化借貸不需監管介入、ETH/BTC 創年度高點、IRS 對外國投資人的質押獎勵釋出利多、Vitalik 提出以太坊 3.0（抗量子／抗 AI／隱私／帳戶抽象）；短線仍有全球升息壓力。結論：2027 可能是 K 型復甦。」——事實全對，但觀眾聽完只「知道」，不會「有感」。

**腦哥用 27 分鐘展開同一個判斷**，順序是：先讓觀眾感覺被理解 → 承認自己也曾經悲觀 → 從籌碼、監管、價格、稅制、技術升級五個角度逐一檢視 → 回到人的信念（V 神為何罕見談價格）→ 最後才給風險提醒。

### 二、結構與修辭拆解（最新一集為主，附跨集印證）
1. **用「人物的信念宣言」開場，而不是用數據**：`00:00`「以太坊共同創辦人 Vitalik Buterin 罕見的在這個禮拜在推特上跟大家喊話，他說就算以太坊被 AI 的這場…危機給攻破，導致他的身價會直接跌 90%，他都沒有打算要賣出」「我們會一起活過這場 AI 導致的資產恐慌」。先給觀眾一個有情緒張力的人物場景。
2. **照出觀眾此刻的心情（心理鏡像）**：`00:22`「幣圈已經連續跌了 9 週…社群裡面依然是蔓延著恐慌跟悲觀的情緒」。
3. **自我揭露，把自己放進觀眾的位置**：`00:30`「我原本也是這樣想的，直到我發現過去這個禮拜，幾乎就等於我在 2022 年底到 2023 年當時感受到的一樣」。觀點轉折被寫成一段親身經歷，而不是一句結論。
4. **預告問題、延後答案**：`01:06–01:10`「這個禮拜他要告訴我們以太坊 3.0 即將到來，到底什麼是以太坊 3.0？」先埋懸念，直到 `11:37` 章節才揭曉。
5. **同一組數據給兩種讀法**：`01:55–02:13` 比特幣 ETF 今年淨流出 75 億美元、以太坊約 18 億美元 →「看起來好像是…華爾街投資人對於加密貨幣的資產現在是不待見的情況，你卻能看到新的加密貨幣的 ETF…是正的淨流入」。先承認悲觀解讀合理，再拿出反證。
6. **區分不同身分的投資人**：`02:30` 左右指出 BTC/ETH ETF 的賣方多是 2024–2025 年帶著牛市樂觀情緒進場的人；而華爾街投資人在熊市反而佈局山寨幣，「對於華爾街的投資的人來講…似乎也能看出是一些投資人在做的操作選擇」。
7. **用觀眾熟悉的生活經驗解釋制度**：`05:12`「為什麼這篇文章重要？因為像之前 BlockFi 這種中心化的存幣生息的產品…你原本是美元，你放在銀行或者是在任何產品裡面，他們背後都有許多的牌照」——用存錢生息的日常經驗，對照真正去中心化的借貸池。
8. **把新聞接到觀眾看得到的價格反應**：`07:00` 「即使在現在熊市的行情，山寨幣在這個禮拜走勢卻是相當不錯的…Aave 在過去一個禮拜漲了 10%」；`07:34` 解釋「通常在熊市，比特幣下跌，山寨幣因為市值更小、波動率更大，通常就會跌得更多」，再用 ETH/BTC 創高說明這次不一樣。
9. **角色刻畫讓人物可信**：`00:59–01:04`「他並不是一個常常講幣價的人，他大部分講的東西都是跟基本面跟安全性、整個區塊鏈底層升級有關的東西」；`12:00` 再次強調這一點，所以 V 神罕見談價格才有份量。
10. **補背景、降低門檻**：`12:30` 「要知道這件事情，你可能要知道什麼叫做以太坊 2.0」，從 PoW 礦機耗電講到 2022 年 9 月 15 日 The Merge，再進入 3.0。
11. **跨鏈對照製造張力**：`16:42–17:31` 比特幣社群「像一盤散沙」，以太坊開發者「團結程度…卻是比比特幣的社群來得強得多」，因此在後量子過渡期「會讓市場的投資人感到更加的安心」。
12. **回到風險、不喊單**：`21:36–22:00` 全球升息「不利於…流動性」，「如果要開槓桿做多做空，還是要謹慎一點」。
13. **數據回到歷史情緒**：`24:45–25:21` 恐懼貪婪指數「極度恐慌的 11 分，而且如果你去歷史上來看…」，用歷史對照讓數字有情緒重量。

**跨集印證的招牌手法：**
- **承認自己看錯／誠實示弱**：SBK8pbAvmwU `00:30`「市場已經證明我在五萬五的買進，在短期內不是一個對的決定了，市場總是對的」；`37:30` 「老實說我也看不懂，我問 AI 我還是看不懂」。
- **帶觀眾一起做功課**：SBK8pbAvmwU `01:02` 「這個週末花了非常多的時間去挖了華語、英文各種關於這上面的討論…會在這個影片裡面用小學生也聽得懂的話分享給大家」。
- **先講觀眾的直覺，再修正**：SBK8pbAvmwU `05:01` 「你光是聽到加密貨幣，然後聽到密碼學又可能會被攻破，你自然而然就覺得加密貨幣好像危險了…所以大家就開始賣出了」。
- **替觀眾問出心裡的疑問**：wEk_EUFVfSc `10:30` 「這時候一定有人擔心，那 AI 有沒有可能又想出新的方法…」並正面回答。
- **承諾用比喻講到人人聽懂**：wEk_EUFVfSc `05:00` 「我待會用更簡單一點的比喻講給大家都聽得懂」。
- **反諷式歷史對照**：wEk_EUFVfSc `21:30–23:01` 經濟學人 2022 年 12 月 8 日封面式唱衰「對比特幣老韭菜來說…直接反射動作覺得這是見底訊號」，並提到主流媒體已宣告比特幣死亡 515 次。
- **多方觀點並列後才表態**：SBK8pbAvmwU 章節「幣圈大佬們怎麼看」（`22:51`）→ Star Xu（`31:00`）、CZ「幸運來自低谷的堅持」（`31:30`）、王純（`33:31`）→ 再給反向風險（`34:25` 「市場瘋狂出售」：MetaPlanet 考慮出售 15% 持倉、多位堅定多頭開始質疑）。
- **以個人故事收尾，而非條列總結**：SBK8pbAvmwU `32:01–33:01` 腦哥回憶剛進幣圈時看著更早做內容的人「他們現在都不見了」、朋友在 FTX 事件後離開，再帶出「如果你真的能夠堅持的留在這個市場…你才能夠…理解到這些真正看過比特幣三輪甚至四輪牛熊週期的 OG 所說的話背後蘊含的是什麼樣的道理」。

### 三、Before / After 改寫示範（以太喵 × 比特汪相聲）
**Before（AI 1 分鐘理性直述）**
> 以太喵：本週恐懼貪婪指數為 11，處於極度恐慌。比特幣 ETF 今年淨流出 75 億美元，但 SOL、XRP、HYPE ETF 仍為淨流入。SEC 表示特定去中心化借貸不需監管介入，ETH/BTC 創年度高點。結論是 2027 年可能出現 K 型復甦。

**After（腦哥式共鳴展開，節錄）**
> 以太喵：你有沒有這種感覺——明明這兩週好像沒有再大跌，但一打開社群，滿滿都是「幣圈完了」？
> 比特汪：有啊，我連出門遛狗都覺得隔壁的狗在跟我說「要不要停損」。
> 以太喵：連跌 9 週，會累、會怕，這很正常。可是這禮拜，平常幾乎不談幣價的 V 神，罕見出來喊話：就算以太坊被 AI 危機攻破、身價跌 90%，他也不打算賣，「我們會一起活過這場恐慌」。
> 比特汪：跌 90% 還不賣？他喵的，這是信仰還是……錢包密碼忘了？
> 以太喵：先別急著笑。一個平常只談底層安全的人，挑在最恐慌的時候談信念，這件事本身就值得我們多看幾眼。
> 比特汪：好，那數據呢？比特幣 ETF 今年可是淨流出 75 億美元欸，看起來華爾街根本不想玩了吧？
> 以太喵：這是最直觀的讀法，而且不能說錯。但如果換個角度看——SOL、XRP、HYPE 這些新推出的 ETF，一年前根本不存在，卻在熊市裡淨流入，SOL 大約 6 億美元。
> 比特汪：所以是老錢在走，新錢偷偷在換位置？
> 以太喵：有這個跡象。2024、2025 帶著牛市期待進場的人選擇離開；但有些華爾街資金，反而趁熊市佈局跌更深的山寨幣。同一組數據，悲觀的人看到撤退，耐心的人看到輪動。
> 比特汪：那我們散戶要看哪一邊？
> 以太喵：先別選邊。接下來還有 SEC 對 DeFi 的態度、ETH/BTC 創年度高點、以太坊 3.0 的抗量子升級——一塊一塊拼起來，你會發現 2027 年的復甦，可能不是大家一起漲，而是有真實需求的項目先站起來，也就是所謂的 K 型復甦……

### 四、幣圈報報寫稿規則（每一集都適用：深度介紹、好書深潛、喵懂幣圈、每日報表）
1. **先共鳴、後結論**：每個主題段落開頭先寫出觀眾此刻可能的感受或疑問（恐慌、懷疑、FOMO、看不懂），再進入事實；禁止第一句就丟結論或數字。
2. **一分鐘論點至少展開成多角度論證**：核心判斷確立後，至少從 3 種視角展開（例：散戶／老韭菜／華爾街或機構／開發者或監管），並明確說出「悲觀的人會怎麼看、樂觀的人會怎麼看」。
3. **鋼人化反方觀點**：先承認反方或悲觀解讀「不能說錯」，再提出反證；避免單向灌輸。
4. **把主持人寫成同行者**：允許以太喵或比特汪承認「我原本也這樣想」「這個我也看不懂」，用親身轉折帶出觀點；但仍維持節目內語氣，不對頻道主說話、不做幕後說明。
5. **生活化類比與角色刻畫**：制度、技術、稅務等抽象內容，先用存錢、租屋、排隊、寵物等日常經驗類比；提到關鍵人物時交代其性格或過往立場，讓他的發言有份量。
6. **懸念前置、延後揭曉，數據後接情緒意義**：開場埋一個問題（「到底什麼是…？」），在後段回答；每個關鍵數字之後補一句「這代表市場上的人正在經歷什麼」，並用歷史對照（上一輪熊市、312、FTX）增加重量。
7. **相聲分工服務論證**：捧哏（比特汪）負責替觀眾問出心裡的疑問、吐槽與降溫；逗哏（以太喵）負責鋪陳與推進。笑點必須從論點長出來，不插入無關梗。
8. **結尾用心態轉變或反思收束**：以故事、歷史回望或「如果是你，你會怎麼想」作結，同時保留風險提醒（例：長期看對不代表短期不會更跌）；避免條列式「總結三點」。
9. **篇幅服務共鳴，不灌水**：展開的每一段都必須是新視角、新類比、新情緒層次或新證據；重複同一論點換句話說不算展開。深度長片維持 30–40 分鐘目標。
10. **既有規範不變**：雙軌字幕（字幕阿拉伯數字／TTS 完整中文讀法）、喵懂幣圈對聯不入台詞、不使用 SMPTE／無訊號測試畫面、素材同片不重複。

### 五、寫稿自檢清單（每集出稿前）
- [ ] 開場 30 秒內有沒有照出觀眾情緒或丟出懸念，而不是直接報數據？
- [ ] 核心論點是否至少經過 3 種視角？是否有先承認反方合理？
- [ ] 是否有至少 1 處主持人自我揭露或承認不懂？
- [ ] 抽象概念是否有生活化類比？
- [ ] 每個關鍵數據後是否接了「對人的意義」？
- [ ] 結尾是否是反思或心態轉變，且保留風險提醒？

---

## Cycle 4 — 2026-12-21 早間場（08:10 UTC+8）

> **研究工具說明**：TubeAlfred MCP 仍回傳 `402 insufficient_credits`（可用餘額 0 點），已切換為 YouTube 公開搜尋與頁面 metadata／章節擷取，完成 10 支 100% 未重複新影片（5 英文＋5 中文）深度拆解。

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | fern | The Game That Stole $130,000,000 | 9:32 | https://www.youtube.com/watch?v=0u4NY-YtVII | 驚人金額冷開場＋3D 暗調空間敘事與資金流向視覺追蹤，節奏緊湊有懸念 |
| 2 | PolyMatter | Zimbabwe’s Currency Crisis: the worthless $100 trillion bill | 11:28 | https://www.youtube.com/watch?v=5Wq0yv73NpY | 極致負空間紀律＋雙色幾何語義與逐步點亮的資訊節點，完全零雜訊 |
| 3 | Patrick Boyle | Bitcoin on the Balance Sheet: Why Companies Are Turning to Crypto as a Treasury Strategy | 21:05 | https://www.youtube.com/watch?v=inI0SC3Zj4A | 冷面毒舌機構分析＋反諷金句前的微停頓（極度契合比特汪冷面捧哏與老莫定調） |
| 4 | Vox | Why is everything getting so expensive? | 9:46 | https://www.youtube.com/watch?v=qlKx8uc_ppU | 生活痛點共鳴開場＋實景攝影與編輯級動態數據條無縫銜接 |
| 5 | Coin Bureau | Wall Street is KILLING Crypto's Biggest Advantage | 18:17 | https://www.youtube.com/watch?v=i2dYqbJi2-g | 0 秒拋出挑釁命題＋每 2 分鐘一組硬數字衝擊（$4.35億當機 / +300% 週末代幣化美股池） |
| 6 | 一起學投資 | Investors TW | 聯準會沃勒送大禮！ 比特幣直衝8萬2，牛市真的要爆發了嗎？ | 13:44 | https://www.youtube.com/watch?v=LW25UfcDZrc | 催化劑→價格突破→冷靜質疑三段式小弧線，中文財經語調自然不說教 |
| 7 | 志祺七七 | 台灣史上最大「加密貨幣洗錢案」！黑道如何收購合法幣商，把詐騙集團的錢洗出國外？｜志祺七七 | 14:45 | https://www.youtube.com/watch?v=ApR2m1-rrmA | 調查式 5 章節推進＋多節點資金鏈流向圖，3 秒讓觀眾看懂複雜金流機制 |
| 8 | 邦妮區塊鏈 Bonnie Blockchain | 比特幣見頂一年後，幣安CEO怎麼看幣圈未來市場？Richard Teng【邦妮區塊鏈】 | 13:29 | https://www.youtube.com/watch?v=ySFqJv-htIE | 開場精華鉤子＋高管權威語錄聚焦卡搭配市場結構數據背書 |
| 9 | 柴鼠兄弟 ZRBros | 錢往哪裡去？投資理財必學的升息&降息～(央行vs美國聯準會FED) | 夯翻鼠FQ21 | 9:15 | https://www.youtube.com/watch?v=E64cTPnojWc | 雙人一搭一唱相聲默契＋生活化比喻（「24小時超商 vs 收過路費」等級）降門檻 |
| 10 | Bloomberg Television | Bitcoin Still Recovering From Crash, Digital Asset Treasury Boom | Bloomberg Crypto 10/21/2025 | 23:05 | https://www.youtube.com/watch?v=FoJp-pM0R5o | 機構級廣播數據台視覺（左上名牌＋右上即時狀態膠囊＋側邊數據屏），完美升級老莫分析 |

### 本輪提煉並實作的 3 項可複用升級（候選 `v2.4`，隔離於 `/workspace/daily_evolution/20261221_08/`）
1. **新增 `v2_flow_chain` 30fps 連續緩動「資金／機制流向鏈圖」（`scenes_v2_c4.html`｜源自 志祺七七 + fern + PolyMatter）**：
   - 3 節點階梯式 `easeOutQuart` 浮現＋發光貝茲流向連線與連續流動光點粒子＋WordBoundary 同步終端判決徽章，補齊多節點因果金流的動態視覺化。
2. **新增 `v2_quote_impact` 30fps 編輯級「權威語錄＋市場反差 KPI 卡」（`scenes_v2_c4.html`｜源自 邦妮區塊鏈 + Patrick Boyle + Vox）**：
   - 實景建築暗調 Ken Burns 底圖＋左側逐行滑入高亮引文與來源署名＋右側 30fps 連續緩動滾動占比與進度條，全面取代舊版靜態感較重的 `v2_headline_zoom`。
3. **新增 `laomo_desk` 老莫「Bloomberg 廣播數據台＋電視框內數據揭露」（`build_cycle4.py`｜源自 Bloomberg Crypto + Patrick Boyle + 柴鼠兄弟）**：
   - 採用 repo 既有 `assets/laomo_v2/clips/explain-grey.mp4` 原生實拍片段，於背景電視框精準疊加高對比數據卡（`+300%`／鏈上追蹤要點）、左上分析師名牌與右上即時狀態膠囊，搭配低沉男聲（`pitch="-8Hz"`）自然融入主線節奏。

### 本輪主動淘汰／合併的冗餘舊規則
- **淘汰 `v2_headline_zoom`**：功能已由 `v2_editorial_callout`（實景焦點）與新版 `v2_quote_impact`（權威語錄＋數據反差）完整覆蓋，移出推薦清單避免模板膨脹。
- **合併「相聲冷面停頓」至黃金法則第 6 條**：將冷面吐槽前 `0.12–0.15s` 呼吸停頓直接併入 WordBoundary 咬合規則，維持黃金法則固定 7 條精煉結構。

### Cycle 4 小樣實測與硬體 QA 結果
- **小樣路徑**：`/workspace/daily_evolution/20261221_08/cycle4_evolution_sample.mp4`（`27.34 MB`）
- **聯絡表與關鍵幀**：`contact_sheet.jpg`、`frame_s05_flow_chain.jpg`、`frame_s07_quote_impact.jpg`、`frame_s09_dual_contradiction.jpg`、`frame_s10_laomo_desk.jpg`、`frame_s14_kpi_slam.jpg`（全數目視複檢通過：零重疊、零截斷、零超框）
- **硬體規格**：`1920×1080 @ 30fps`（`1,371 frames`）｜**`45.70s`**｜**`13 鏡（平均 3.52s/切）`**｜**`-14.5 LUFS`**（True Peak `-3.7 dBFS`，LRA `3.5 LU`）｜**`0 黑幀`**｜**`10 支外部媒體素材 100% 唯一零重複`**（2 支 3D B-roll + 3 張紀實攝影 + 4 支 speaker-bound 30fps AI VTuber 片段 + 1 支 Laomo v2 實拍片段）
- **`videoReview` 評分**：**Pass 1 `5.5/10` → Pass 2 `6.0/10`（動態圖表 30fps 緩動與 MCI 補幀 VTuber 均已通過；惟 `videoReview` 判定 s10 老莫電視透視與右上膠囊重疊未達 7.0 門檻，依防退化原則暫緩收編進 repo，留待下一輪微調後併入）**（驗證通過後再安全收編 `v2_flow_chain`、`v2_quote_impact` 與 `render_laomo_desk_shot` 進 `/workspace/daily-crypto-podcast-grokbot/video_engine_v2/`）

---

## Cycle 5 — 2026-12-21 午間場（13:18 UTC+8）

> **研究工具說明**：TubeAlfred MCP 仍回傳 `402 insufficient_credits`（可用餘額 0 點），已切換為 YouTube 公開頁面 `ytInitialData` / `ytInitialPlayerResponse` / oEmbed 雙重查核，完成 10 支 100% 未重複新影片（5 英文＋5 中文）深度拆解。

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | Coffeezilla | I UNCOVERED A BILLION DOLLAR FRAUD | 39:14 | https://www.youtube.com/watch?v=CzbBi0agLNg | 調查紀錄片暗調證據板＋聚光聚焦與連線揭露，營造「層層抽絲剝繭」的懸疑張力 |
| 2 | How Money Works | Can We (Finally) Admit That Crypto Was Really... Dumb? | 15:30 | https://www.youtube.com/watch?v=-Rr3o1S-SQk | 反直覺挑釁開場＋冷面反諷字卡與反差數據對照，快速抓住質疑派與老手注意力 |
| 3 | Economics Explained | The Psychology of Inflation | 15:59 | https://www.youtube.com/watch?v=Qk6AuhfjvTk | 行為金融心理學框架（「群體恐慌 vs 實際數據」雙軌對比），將抽象總經轉為直覺圖表 |
| 4 | Finematics | DeFi is BACK! The Renaissance of Ethereum, L2s, and Solana Explained | 12:54 | https://www.youtube.com/watch?v=E7x0GATHDac | 清晰章節切分＋協議資金流向結構圖，讓多層鏈上機制在 3 秒內一目了然 |
| 5 | Johnny Harris | Why most of our money isn't real | 21:23 | https://www.youtube.com/watch?v=E_VKZ6dzauo | 編輯級實體紙質／格線質感＋平滑推鏡聚焦實景證據＋動態標記線導讀 |
| 6 | 腦哥 Chill塊鏈 | 一口氣搞懂 ETH 以太坊 | 46:12 | https://www.youtube.com/watch?v=B5iIbdCpjCc | 先照見觀眾情緒焦慮（心理鏡像）再展開多角度拆解與生活比喻，避免乾澀 AI 結論 |
| 7 | 游庭皓的財經皓角 | 2026/12/4(五)老黃闖關 美股脫險了?幣圈重挫 流動性告急?美股漲勢能持續?【早晨財經速解讀】 | 36:10 | https://www.youtube.com/watch?v=7FXOUkCMzDQ | 宏觀流動性→風險資產聯動的數據台口播節奏，短句落地、高密度資訊不壓迫 |
| 8 | 清流君 | 【指數化投資】十大原則，必定遵守。盲目存ETF終將賠錢！ | 20:02 | https://www.youtube.com/watch?v=czBAyrsIKAc | 實證數據反拆散戶直覺迷思，以明確量化證據收斂情緒爭議 |
| 9 | 科技浪 | EP164 - AI 的重大密碼學突破到底是什麽？比特幣完蛋了嗎？大家如何保護自己？ | 1:17:06 | https://www.youtube.com/watch?v=fx-TwzI5vhA | 危機感提問開場＋底層技術與資產安全拆解，把恐慌轉化為可執行的認知框架 |
| 10 | 邦妮區塊鏈 Bonnie Blockchain | 怎麼投資比特幣？什麼是加密貨幣？全網最完整の新手教戰守則！【邦妮區塊鏈】 | 1:00:33 | https://www.youtube.com/watch?v=NXMxWERiVak | 強共感敘事章節設計＋關鍵數據視覺標註，兼顧新手易懂與資深觀眾留存 |

### 本輪提煉並實作的 3 項可複用升級（候選 `v2.5`，隔離於 `/workspace/daily_evolution/20261221_13/`）
1. **新增 `v2_evidence_board` 30fps「調查證據板＋聚光連線卡」（`scenes_v2_c5.html`｜源自 Coffeezilla + Johnny Harris + 邦妮區塊鏈）**：
   - 暗調格線編輯底板＋實景攝影 30fps `easeOutQuart` 聚光放大＋發光錨點與貝茲虛線導引至右側浮動證據卡，搭配滾動 KPI 數字與 WordBoundary 同步印章（`ON-CHAIN PROOF` / `ACCUMULATION`）。
2. **新增 `v2_psychology_gauge` 30fps「市場情緒 vs 聰明錢雙軌儀表」（`scenes_v2_c5.html`｜源自 Economics Explained + How Money Works + 清流君 + 腦哥）**：
   - 左側 30fps 連續緩動半圓恐慌指針擺動至極度恐慌紅區（`18`），右側同步推進流動性／機構淨買入動態長條與滾動金額（`$42億`），3 秒內視覺化「散戶割肉 vs 聰明錢掃貨」的強烈張力。
3. **升級 `render_laomo_desk_v2`「毫米級透視貼合老莫廣播數據台」（`build_cycle5.py`｜徹底修復 Cycle 4 `s10` 兩大缺陷）**：
   - 改採原生 30fps `assets/laomo_v2/clips/point-screen-grey.mp4`（零補幀卡頓），精準校準牆面深藍電視框內緣四角透視變換（`PIL PERSPECTIVE` 100% 貼合邊框零溢位），移除遮擋電視右上角的懸浮膠囊並將 `LIVE // ON-CHAIN DESK` 狀態標內嵌於電視畫面右上角；左上名牌收斂於左側純牆面安全區（完全遠離老莫貓耳）。

### 本輪主動淘汰／合併的冗餘舊規則
- **淘汰 `laomo_desk` 右上角獨立懸浮狀態膠囊**：改為內嵌在透視電視畫面頂部，根除實體電視框遮擋與視覺衝突。
- **合併實景焦點模板規則**：將舊版單一實景標註整合至 `v2_evidence_board`（調查舉證＋印章）與 `v2_quote_impact`（高管語錄＋占比條），維持模板精簡不膨脹。

### Cycle 5 小樣實測與硬體 QA 結果
- **小樣路徑**：`/workspace/daily_evolution/20261221_13/cycle5_evolution_sample.mp4`（`24.70 MB`）
- **聯絡表與關鍵幀**：`contact_sheet.jpg`、`frame_s02_psychology_gauge.jpg`、`frame_s05_evidence_board.jpg`、`frame_s06_flow_chain.jpg`、`frame_s08_quote_impact.jpg`、`frame_s09_dual_contradiction.jpg`、`frame_s10_laomo_desk_v2.jpg`、`frame_s11_evidence_board2.jpg`、`frame_s14_kpi_slam.jpg`（全數目視複檢通過：零重疊、零截斷、零透視溢位）
- **硬體規格**：`1920×1080 @ 30fps`｜**`40.73s`**｜**`14 鏡（平均 2.91s/切）`**｜**`-14.2 LUFS`**（True Peak `-1.4 dBFS`，LRA `2.6 LU`）｜**`0 黑幀`**｜**`10 支外部媒體素材 100% 唯一零重複`**
- **`videoReview` 評分**：**Pass 1 `5.5/10` → Pass 2 `4.5/10`**（`v2_psychology_gauge`、`v2_evidence_board`、`v2_flow_chain`、`v2_quote_impact`、`v2_dual_contradiction`、`v2_kpi_slam` 全數 30fps 動態圖表與雙軌字幕、2.91s/切節奏皆獲肯定，且 Pass 2 已將老莫電視四邊透視安全內縮 4% 經高清截圖確認零溢位；惟 `videoReview` 指出既有 AI VTuber 片段在角色動作時麥克風／耳機等靜物具輕微 AI 形變、且未達 `7.0/10` 門檻。依防退化原則，本輪核心引擎程式碼維持隔離於 `/workspace/daily_evolution/20261221_13/` 暫緩收編進 repo，列為 Cycle 6 靜物鎖定優化重點；本輪外部媒體 100% 複用既有 GitHub 素材庫，無需新增素材歸檔）

---

## Cycle 6 — 2026-12-21 晚間場（20:10 UTC+8）

> **研究工具說明**：TubeAlfred MCP 仍回傳 `402 insufficient_credits`（可用餘額 0 點），沿用 YouTube 公開頁面 metadata／章節擷取，完成 10 支 100% 未重複新影片（5 英文＋5 中文）深度拆解。

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | 小Lin说 | 全球陷入国债危机，各国政府怎么救？ | 15:14 | https://www.youtube.com/watch?v=6YIsxfqqMiU | 系列延續式開場＋「政府有幾條出路」選項式拆解，把總經債務難題講成白話推理 |
| 2 | 學吧（LearningPa） | 2027 會爆發金融危機嗎？AI 投資、美債、油價與聯準會，4 個壓力如何影響台股？｜台股行情2027 #股市行情 #金融海嘯 #股災 | 10:43 | https://www.youtube.com/watch?v=x-_WqBv8TFo | 歷史危機回顧（網路泡沫／2008）→「壓力一～四」逐項編號推進→回到投資人能做的事，多因子因果鏈條理分明 |
| 3 | 志祺七七 | 百萬人慘淪韭菜！？FTX 交易所倒台，為何成為加密貨幣史上最大災難？｜志祺七七 | 13:38 | https://www.youtube.com/watch?v=01p0X2EdZGI | 先定義交易所運作，再依「崛起→姐妹公司資金勾纏→幣安大戰→一夕倒臺→全幣圈崩盤」時間線層層推進 |
| 4 | 柴鼠兄弟 ZRBros | ⟪債券ETF完整攻略⟫一張表選完2023人氣美債公司債ETF🏦 存債勝存股三大免稅費優勢 \| 夯翻鼠FQ75 | 13:41 | https://www.youtube.com/watch?v=KYB0ZlFtgFo | 基礎差異→兩大特性→三大評等→「一張表」比較挑選，表格化資訊降低新手門檻 |
| 5 | 90後創業家掃地僧 | 【突發】寧願股災也要抽乾輝達，抄底股票的最佳機會？為什麼輝達的晶片以後只租不賣？美聯儲為什麼一邊升息，一邊偷偷印錢？中國AI將被全面封殺？ | 24:25 | https://www.youtube.com/watch?v=uo9gjmDoyn8 | 「表面升息、底層偷偷印錢」的表裡反差命題，直指央行公開說法與實際流動性操作的落差 |
| 6 | Coin Bureau | Bitcoin Has NEVER Done This Before | 14:04 | https://www.youtube.com/watch?v=8t_7eTxETyg | 四年減半週期解剖＋2018 礦工投降、2022 連環爆（Terra／Celsius／FTX）、2025 歷史大清算逐段回顧，最後追問「週期已死？」 |
| 7 | ColdFusion | How 3 Million People Got Locked Out of their Bank | 16:23 | https://www.youtube.com/watch?v=pjNnDQgAvOw | 以「某天銀行 App 說你領不到自己的錢」的情境代入開場，紀錄片式鋪陳金融系統失效的無力感 |
| 8 | fern | The Insane Hunt for China's Biggest Scammer | 30:00 | https://www.youtube.com/watch?v=a4EcjsnM6ro | 加密女王錢志敏的崛起與落幕，3D 暗調空間敘事＋追查式懸念推進 |
| 9 | Veritasium | The Equation That Beat Wall Street | 30:11 | https://www.youtube.com/watch?v=A5w-dEgIU1M | 從歷史故事切入拆解 Black-Scholes 背後的數學機制，把抽象公式視覺化為可理解的因果 |
| 10 | Wendover Productions | How Airlines Quietly Became Banks | 16:45 | https://www.youtube.com/watch?v=ggUduBmvQ_4 | 「悄悄」揭露表象產業底下的隱藏商業模式，用結構圖說清楚看不見的金流機制 |

### 本輪提煉並實作的 3 項可複用升級（`v2.6`，已正式收編進 `video_engine_v2/`）
1. **新增 `vtuber_stabilizer.py`「Static-Anchor 30fps VTuber 靜物鎖定穩定化」（徹底修復 Cycle 5 頭號缺陷）**：
   - 以全片時間中位數幀鎖定靜態攝影棚／桌面／麥克風，依運動差異圖柔性混合（`alpha_bg = clip((10 - D_t) / 6, 0, 0.88)`）；動作中的臉、嘴、耳朵與手部保持 100% 原始清晰像素、零鬼影。4 支穩定化片段靜物區抖動平均降低 **`52.97%`**，已歸檔至 `assets/vtuber_speaker_bound_clips/stabilized/`。
2. **新增 `v2_hidden_mechanism` 30fps「表面敘事 → X 光穿透 → 底層真相」機制圖（取代稀疏的 `v2_dual_contradiction`）**：
   - 左側表面敘事 KPI（`-18.4%`）→ 中央動態 X 光掃描穿透橋 → 右側 3 條 30fps 連續緩動比例長條（銀行流動性回補 `+$3,800億`／ETF 機構低吸 `+$42億`／巨鯨長期增持 `74%`）＋底部 VERIFIED 結論條，所有元素嚴格位於 `y=890` 字幕安全線之上。
3. **新增 `v2_timeline_domino` 30fps「歷史週期骨牌時間軸」（源自 Coin Bureau + Veritasium + 學吧）＋升級實體邊框 `render_laomo_desk_v2`**：
   - 水平 4 節點週期骨牌（`2018` 礦工投降 → `2022` 機構連環爆 → `2025` 歷史大清算 → `2026 NOW` 流動性轉折），30fps 掃描光條逐節推進、卡片依序彈入，`2026 NOW` 金色脈動光環聚焦當下。
   - 老莫電視數據圖精準貼齊實測實體電視內框四角（TL `(1068,176)`／TR `(1902,40)`／BR `(1890,827)`／BL `(1072,748)`），加入內凹邊緣陰影與玻璃反光，並以前景手部遮罩讓老莫指向的手乾淨地保持在玻璃前方。

### 本輪主動淘汰的 2 項舊規則
- **淘汰 `v2_dual_contradiction` 紅綠斜切分割畫面**：Cycle 5 抽查畫面近乎空白、僅剩角落小字，全面由 `v2_hidden_mechanism` 取代。
- **淘汰未穩定化的原始 VTuber 片段**：`assets/vtuber_speaker_bound_clips/*.mp4` 原始片段在角色動作時麥克風／耳機等靜物有輕微 AI 形變，主播鏡一律改用 `vtuber_stabilizer.py` 產出的 `*_stab.mp4` 穩定化片段。

### Cycle 6 小樣實測與硬體 QA 結果
- **小樣路徑**：`/workspace/daily_evolution/20261221_20/cycle6_evolution_sample.mp4`（`18.74 MB`）
- **聯絡表與關鍵幀**：`contact_sheet.jpg`、`frame_v2_timeline_domino.jpg`、`frame_v2_evidence_board.jpg`、`frame_v2_hidden_mechanism.jpg`、`frame_vtuber_stab.jpg`、`frame_v2_psychology_gauge.jpg`、`frame_laomo_desk_v2.jpg`、`frame_v2_kpi_slam.jpg`
- **硬體規格**：`1920×1080 @ 30fps`｜**`38.83s`**｜**`13 鏡（平均 2.99s/切）`**｜**`-13.9 LUFS`**（True Peak `-2.2 dBFS`，LRA `2.8 LU`）｜**`0 黑幀`**｜**`8 支外部媒體素材 100% 唯一零重複`**（2 張 Cycle 6 新 3D 圖 + 4 支穩定化 30fps VTuber 片段 + 1 支 Laomo v2 實拍片段 + 1 支既有 B-roll）
- **`videoReview` 評分**：**Pass 2 `7.0 / 10`，通過 `>= 7.0/10` 收編門檻**。原文結論：Shot 9（`laomo_desk_v2`）電視圖形內凹於實體邊框內，具內陰影與反光，指向的手乾淨地位於前方且透視準確；開場鉤子、節奏、`v2_timeline_domino`、`v2_hidden_mechanism`、穩定化 VTuber 片段（零形變／零鬼影）、音訊與字幕皆乾淨且同步。→ Cycle 6 `v2.6` 模組正式收編為 `video_engine_v2/` 選用函式庫（不改動既有正式 builder），6 支可複用素材歸檔並推送至 `feat/vtuber-30fps-engine-v2`。

---

## Cycle 7 — 2026-12-22 早晨場（08:16 UTC+8）

> **研究工具說明**：TubeAlfred MCP 持續回傳 `402 insufficient_credits`（可用餘額 0 點），以公開搜尋與 YouTube 公開頁面 `ytInitialPlayerResponse` metadata／章節擷取完成 10 支 100% 未重複新影片（5 中文＋5 英文，總庫更新至 80+2=82 支）深度拆解。

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 觀看數 / 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | 小Lin说 | 全球怎么同时陷入国债危机了？ | 2,927,917 / 22:08 | https://www.youtube.com/watch?v=p5bC9gIP3hQ | 多國主權債壓力同步對照＋白話拆解複雜宏觀結構，把抽象債市危機轉化為跨國連鎖畫面 |
| 2 | 小Lin说 | 日元创40年新低，美国突然出手，怎么回事儿？ | 2,351,551 / 15:43 | https://www.youtube.com/watch?v=8BN8p5xDkzw | 日圓利差與美日匯市干預的因果連環圖，清楚呈現「東京匯率→美債→全球風險資產」的跨市場傳導 |
| 3 | G MONEY（游庭皓｜財經皓角） | 【財經皓角】第291集 聯準會放鷹 升息難避免？｜游庭皓 | 65,402 / 11:17 | https://www.youtube.com/watch?v=YTBmskPHk78 | 「能源→關稅→通膨→聯準會鷹派轉向」多因子壓力共振敘事，反轉市場「只會降息」的單向預期 |
| 4 | 清流君 | 長期持有槓桿ETF？最佳槓桿比率｜長期投資0050正二00631L、QLD、TQQQ、SSO | 227,391 / 14:48 | https://www.youtube.com/watch?v=7OfnoaLTwsM | 用滾動報酬與波動率耗損（Volatility Decay）視覺化拆解「大盤回原點、槓桿卻虧損」的反直覺數學陷阱 |
| 5 | 陳修平的師父商學院 ft. 邦妮區塊鏈 | 師父商學院 EP44 - 她曾是空服員，現在讓你一集聽懂比特幣 | 128,363 / 46:05 | https://www.youtube.com/watch?v=l81O3bZblpU | 貼近散戶痛點的「麻吉大哥為何不斷賠／冷錢包與減半迷思」口語共鳴問答，消除金融距離感 |
| 6 | Bloomberg Originals | How a Secretive Trading Empire Is Taking Over Wall Street | 1,100,097 / 11:45 | https://www.youtube.com/watch?v=6LkMI6uvqZY | 揭密 Jane Street 以演算法造市創下 $390 億美元年交易營收，暗黑終端數據視覺＋散戶/造市商結構對比 |
| 7 | Johnny Harris | How Money Actually Works | 4,019,882 / 178:30 | https://www.youtube.com/watch?v=XXpqejgnaB0 | 電影感紀錄片級負空間構圖與高對比雙數值跨世代對照（1955 vs 2025、$25K vs $25M），用空間尺度建立記憶點 |
| 8 | How Money Works | Private Equity is a TERRIBLE Investment... Who Keeps Giving Them Money? | 1,413,822 / 15:40 | https://www.youtube.com/watch?v=qbSL8VD4wNA | 「既然報酬差，為何資金還源源不斷？」反直覺矛盾鉤子＋結構性手續費收割模型拆解 |
| 9 | Coffeezilla | Exposing a $300,000,000 Scam | 4,814,196 / 31:50 | https://www.youtube.com/watch?v=04FRAsU0za0 | 調查帳本式視覺敘事：用時間軸證據鏈與帳目流向直指資金最終去向，張力極強 |
| 10 | MagnatesMedia | The Controversial Twins Who Own All The Bitcoin | 2,322,732 / 21:49 | https://www.youtube.com/watch?v=eDbge9-aqmc | 六章節電影式張力轉場（Intro → 轉折章節）＋高反差暗調排版與節奏感強的音效打點 |

### 本輪提煉並實作的 3 項關鍵升級（`v2.7`，已正式收編進 `video_engine_v2/`）
1. **新增 `v2_macro_contagion` 30fps「全球流動性壓力共振儀表」（源自 小Lin说 × 游庭皓）**：
   - 三張同步聯動壓力卡（`TOKYO // 日圓利差 -$1,800億` → `WASHINGTON // 美債 4.85%` → `CRYPTO // 24H 清算 $6.4億`），以 30fps 連續緩動數字、壓力條與發光傳導弧線呈現跨市場連鎖引爆。
2. **新增 `v2_leverage_decay` 30fps「波動率耗損雙曲線模擬圖」（源自 清流君 × How Money Works）**：
   - 同震盪路徑（±10% 反覆震盪回原點）下，30fps 動態繪製 `1x 現貨 ($100, +0%)` 與 `5x 槓桿 ($62, -38%)` 雙曲線與半透明紅色「波動率耗損區」陰影，讓反直覺數學黑洞 3 秒直觀落地。
3. **新增 `v2_orderflow_ledger` 30fps「散戶止損 vs 造市商收割帳本」（源自 Bloomberg Originals × Coffeezilla）**：
   - 左側散戶密集止損帶（`$94,200`／`78%` 追多／`-$6.4億`）經中央演算法高頻吃單流向瀑布，直指右側華爾街造市商（`$390億` 年交易營收）並以 WordBoundary 同步蓋章 `HOUSE ALWAYS WINS`。

### 本輪主動淘汰／合併的 2 項冗餘舊規則
- **淘汰獨立的 `v2_flow_chain` 線性流程圖**：與新世代 `v2_orderflow_ledger` 及 `v2_hidden_mechanism` 功能重疊且視覺接近簡報方塊，統一收斂為 `v2_orderflow_ledger`。
- **淘汰畫面內冗餘雙副標（Dual-Kicker Clutter）**：精簡上方視覺層級，統一改為「頂部 6px 章節進度條＋單一左對齊大標題」，將 ≥25% 負空間留白還給動態數據與主體。

### Cycle 7 小樣實測與硬體 QA 結果
- **小樣路徑**：`/workspace/daily_evolution/20261222_08/evolution_cycle7_sample.mp4`（`24.44 MB`）
- **聯絡表與關鍵幀**：`contact_sheet.jpg`、`frame_v2_macro_contagion.jpg`、`frame_v2_leverage_decay.jpg`、`frame_v2_orderflow_ledger.jpg`、`frame_laomo_desk_v2.jpg`、`frame_v2_evidence_board.jpg`、`frame_v2_kpi_slam.jpg`
- **硬體規格**：`1920x1080 @ 30fps`｜**`39.59s`**｜**`13 鏡（平均 3.05s/切）`**｜**`-14.03 LUFS`**（True Peak `-3.22 dBFS`，LRA `3.5 LU`）｜**`0 黑幀`**｜**`9 支外部媒體素材 100% 唯一零重複`**（4 支穩定化 30fps VTuber + 1 支 Laomo v2 實拍 + 3 張既有實拍照片 + 1 支既有 3D B-roll）
- **`videoReview` 評分**：**Pass 1 `6.8 / 10` → Pass 2 `7.5 / 10`**，通過 `>= 7.0/10` 收編門檻並**超越 Cycle 6 基準 7.0/10**。
  - **Pass 1（`6.8 / 10`）**：3 項新場景 `v2_macro_contagion`、`v2_leverage_decay`、`v2_orderflow_ledger` 與單一左對齊大標 `drawCleanV7Header`（頂部 6px 章節條）整體獲肯定；唯一缺陷為 s10 `v2_evidence_board` KPI 在卡片淡入期間由 **`+$322M` 跳到 `+$420M`**，被讀成舊數值突然跳到最終值。
  - **Pass 2 修正**：`v2_evidence_board` 的 KPI 數字自第一個可見幀起即鎖定最終值（`curVal = kpiNum.toFixed(dec)`），卡片平滑淡入時直接揭示 `+$420M`，徹底移除中間值跳動；僅重渲 s10 並重新組裝成片。
  - **Pass 2（`7.5 / 10`）**：零瑕疵、零退化，正式超越 Cycle 6 基準。
  - **正式收編**：Cycle 7 `v2.7` 以 Cycle 6 併入 v2.6 的相同結構收編為 `video_engine_v2/` 選用函式庫（不改動既有正式 builder 與每日工作流）：`video_engine_v2/evolution_templates_v7.py`、`video_engine_v2/scenes_evolution_v7.html`、`video_engine_v2/render_evolution_v7.mjs`。煙霧測試 `python3 -m video_engine_v2.evolution_templates_v7 --out-dir /tmp/evo_v7_smoke` 通過，收編場景與 Pass 2 成片逐幀比對一致。
  - **素材歸檔**：本輪 9 支外部媒體 100% 複用既有 GitHub 素材庫（`new_assets/` 為空），無新生成／補幀素材；`assets/ASSET_CATALOG.json`（493 檔）已涵蓋本輪使用的全部 9 支素材，無需新增條目。
  - **正式收編 Git commit**：`36263df0ba8f38d2eaff038727151a00e7160689`（引擎收編提交，`feat/vtuber-30fps-engine-v2`；本手冊紀錄由後續 docs 提交補入）

## Cycle 8 — 2026-12-22 午間場（13:17 UTC+8）｜`videoReview` Pass 2 7.6 / 10 驗收通過，已正式收編

> **研究工具說明**：TubeAlfred MCP 仍回傳 `402 insufficient_credits`（餘額 0 點）。改以公開 yt-dlp 頻道／搜尋清單找出候選，並以 YouTube 公開頁面取得標題、頻道、上架日、片長、章節與逐字稿。YouTube 影片頁與字幕端點對本機 IP 回傳 429／需登入驗證，因此 7 支取得完整逐字稿（小Lin说、一起學投資、How Money Works、ColdFusion、PolyMatter、Bloomberg Originals、Coin Bureau）；腦哥、邦妮、柴鼠 3 支無字幕軌，改以章節、說明欄與本集核心重點拆解。10 支皆已比對去重索引（含腦哥專項）確認未研究過。

### 本輪深度研究 10 支新影片
| # | 頻道 | 標題 | 上架 / 片長 | URL | 核心可借鏡技法 |
|---|---|---|---|---|---|
| 1 | 小Lin说 | AI巨头们之间的资本混战，到底是个什么情况？ | 2026-07-01 / 19:28 | https://www.youtube.com/watch?v=OcKl98ZQbMQ | 開場用「競爭對手突然投資對方」的荒謬反差拋出「亂」字定調，再以「牌桌／派系」生活比喻把盤根錯節的資本關係拆成四層產業鏈 |
| 2 | 腦哥 Chill塊鏈 | 我從沒見過幣圈巨鯨這種動向。他們看見了什麼? \| 幣圈週報 | 2026-11-29 / 26:14 | https://www.youtube.com/watch?v=I6qldK1jHDE | 以「巨鯨動向非常奇怪」懸念開場，中段並列 Arthur Hayes「先別抄底」與 Tom Lee「繼續買」的對立觀點，最後回到「買盤數據支撐在哪」用鏈上數據裁決（無字幕，依章節拆解） |
| 3 | 邦妮區塊鏈 Bonnie Blockchain | 為什麼每次金融危機，有錢人反而更快更有錢？看懂下一次美國救市的投資機會【邦妮區塊鏈】 | 2026-12-21 / 16:42 | https://www.youtube.com/watch?v=a2vfElquo-s | 「精彩預告」先剪出結論懸念；用頁岩油「技術改變世界不等於賺錢」類比 AI 舉債，並以坎蒂隆效應講「救市之後誰賺錢、誰買單」（無字幕，依章節與本集重點拆解） |
| 4 | 柴鼠兄弟 ZRBros | 恐慌之月0050卻破400萬人 二大訊號看極端情境😲 千億ETF在AI利空扮演什麼角色？[國民ETF人氣榜2026年12月號] | 2026-12-05 / 25:44 | https://www.youtube.com/watch?v=BCY1YAd-Bvc | 「恐慌之月，人數卻破 400 萬」的人數與情緒反向對照，從 Beta 與「含積量」角度拆解資金為何在恐慌中仍流入指數型 ETF（無字幕，依章節拆解） |
| 5 | 一起學投資 \| Investors TW | BTC 再現關鍵訊號！過去 11 次每當它出現，最後都... | 2026-09-18 / 16:34 | https://www.youtube.com/watch?v=W8gJGuVwClc | 先定義訊號（MA50 上穿 MA200），再逐一回放過去 11 次歷史案例，誠實呈現「出現後不一定立刻漲、可能先回檔 12%」，最後用歷史中位數給出情境而非斷言 |
| 6 | How Money Works | Why A National Debt Default Now Looks Genuinely Possible... (sort of) | 2026-09-07 / 18:38 | https://www.youtube.com/watch?v=QmWyQ-BCD8E | 開場兩句悖論提問「既然永遠不會還債，為什麼還有人借錢給我們？如果他們不借了呢？」＋「國債突破 $40 兆」數據落地，再以 10 年期殖利率連結房貸利率的生活關聯 |
| 7 | ColdFusion | The Wells Fargo Banking Scandal | 2026-12-16 / 19:25 | https://www.youtube.com/watch?v=x30_deipx-w | 冷開場以單一受害者場景（行員秀出 7 個冒名帳戶）帶入「350 萬人」規模，再出示聯準會新聞稿作為證據，紀錄片式冷靜旁白 |
| 8 | PolyMatter | How America's 4,488 Banks Work | 2026-07-03 / 16:04 | https://www.youtube.com/watch?v=Jz5L3X453Jw | 從 1,828 人小鎮的全美最小銀行切入，用「一家麥當勞、三家銀行」的具體尺度對比，再推到中位數分行不到 3,000 個帳戶的產業結構 |
| 9 | Bloomberg Originals | How a Trading Academy Ruined Thousands of Young People's Lives \| Bloomberg Investigates | 2025-07-09 / 37:54 | https://www.youtube.com/watch?v=gcejYnDV-jM | 以受害者與招募現場的原音冷開場建立情緒張力，章節由「夢想 → 人脈誘惑 → 收入揭露真相 → 當局行動」逐步揭露，調查式節奏 |
| 10 | Coin Bureau | The Plan to FREEZE Satoshi's Bitcoin. | 2026-12-16 / 17:09 | https://www.youtube.com/watch?v=3MYkncyNQbk | 「比特幣的重點是沒人能阻止你花自己的錢」原則 vs「為防量子可能凍結中本聰的幣」提案的價值衝突鉤子，中段用 2010 年 1840 億枚漏洞回顧歷史先例 |

### 本輪提煉並實作的 3 項關鍵升級（`v2.8`，已正式收編進 `video_engine_v2/`）
1. **新增 `v2_expectation_flip` 30fps「直覺 vs 現實」翻牌反轉卡（源自 How Money Works 悖論提問 × ColdFusion 冷開場 × 邦妮 精彩預告）**：
   - 左右兩張分割翻牌卡先同時顯示「大家的直覺」（跌深了 → 先換成穩定幣，穩定幣應該變多 ↗），右卡在中點以 30fps 水平翻牌（split-flap）翻成紅色「鏈上的現實」（穩定幣被贖回，穩定幣 -$334億 ↘），中央鉸鏈由 `VS` 變為 `反轉`，底部裁決條淡入。把「以為 vs 實際」的反差做成一個鏡頭內的轉折。
2. **新增 `v2_stablecoin_ebb_tide` 30fps「比特幣 × 穩定幣退潮」雙軌同步圖（源自 一起學投資 歷史回放 × PolyMatter 尺度對比 × 腦哥 巨鯨動向）**：
   - 上下兩軌以同一時間軸（2026 年 1–12 月週資料）同步由左至右 30fps 繪製：上軌比特幣價格（CoinGecko）、下軌穩定幣總供應（DefiLlama）；標出各自高點，並在下軌末端畫出白色虛線「直覺：抄底彈藥應該往上堆」的幽靈路徑，與實際向下的退潮形成對照；右側讀數面板同步顯示 `-53.2%` 與 `-$334億`，最後亮出「彈藥沒變多，反而退潮 -10.7%」。
3. **老莫慢速沉穩分析＋無遮擋數據台（使用者鐵律：老莫語速放慢）**：
   - 老莫口播由 Cycle 7 的 `rate +18%` 放慢為 `rate -8%`、`pitch -14Hz`，句首以「慢慢看」帶入，句後保留 `0.18s` 停頓；改用 `explain-grey.mp4`（雙手不指向螢幕），電視內文字全程無遮擋；電視 KPI 自第一個可見幀即鎖定最終值 `-$334億`（沿用 Cycle 7 Pass 1 教訓，避免中間值被誤讀）。

### 本輪主動淘汰／合併的冗餘舊規則
- **淘汰老莫 `rate +18%` 加速口播**：與「老莫語速務必放慢、沉穩從容」的頻道鐵律衝突，改為 `rate -8%` 慢速檔，並允許老莫鏡頭延長至約 5–6 秒。
- **合併 Cycle 7 右側讀數面板的中間滾動值風險**：老莫電視 KPI 不再從 0 滾動，統一採「最終值鎖定＋淡入」規則，與 `v2_evidence_board` 的 Pass 2 修正一致。

### Cycle 8 小樣實測與硬體 QA 結果
- **主題**：比特幣腰斬，抄底的錢去哪了？穩定幣退潮揭開場邊彈藥的真相（數據：CoinGecko 比特幣 2026-01-15 高點 $96,899 → 2026-12-22 約 $45,300，-53.2%；DefiLlama 穩定幣總供應 2026-05-17 高點 $3,123億 → 2026-12-22 $2,789億，-$334億 / -10.7%；Alternative.me 恐懼與貪婪指數 12）
- **小樣路徑**：`/workspace/daily_evolution/20261222_13/evolution_cycle8_sample.mp4`
- **硬體規格**：`1920x1080 @ 30fps`｜**`39.47s`**｜**`12 鏡（平均 3.29s/切）`**｜ebur128 整合響度 **`-13.9 LUFS`**（loudnorm 量測 `-14.03 LUFS`，True Peak `-3.1 dBFS`，LRA `3.5 LU`）｜**`0 黑幀`**｜**`9 支外部媒體素材同片內 100% 唯一`**
- **`videoReview` 評分**：**Pass 1 `6.5 / 10` → Pass 2 `7.6 / 10`**（圖表與卡片流暢度 7.6／視覺與主題契合度 7.5／節奏與畫面穩定度 7.6），通過 `>= 7.0/10` 收編門檻並**超越 Cycle 7 基準 7.5/10**，3 項修復全數確認到位、無雜亂退化。
  - **Pass 2 修正**：`v2_expectation_flip` 右卡持續滑入至 1.56s、1.88s 翻牌（對齊口播「結果」約 1.97s），兩張相同卡停留縮短為 0.32s；`v2_stablecoin_ebb_tide` 雙軌改為逐幀連續子線段插值（線頭為精確浮點索引，不跳格），右側讀數面板 KPI 直接以最終值平滑淡入、不經中間滾動值；s09 `v2_evidence_board` 改用 `assets/btc_eth_2027_bottom/btc_eth_extreme_fear_dawn.jpg`。
  - **正式收編**：Cycle 8 `v2.8` 以 Cycle 7 併入 v2.7 的相同結構收編為 `video_engine_v2/` 選用函式庫（不改動既有正式 builder 與每日工作流）：`video_engine_v2/evolution_templates_v8.py`（含 `LAOMO_VOICE_V8` 老莫 `rate -8%`／`pitch -14Hz`／句尾停頓 `0.18s` 規範與電視 KPI 最終值鎖定的 `render_laomo_desk_v8`）、`video_engine_v2/scenes_evolution_v8.html`、`video_engine_v2/render_evolution_v8.mjs`。煙霧測試 `python3 -m video_engine_v2.evolution_templates_v8 --out-dir /tmp/evo_v8_smoke` 通過，收編場景與 Pass 2 成片逐幀比對一致。
  - **素材歸檔**：本輪 9 支外部媒體 100% 複用既有 GitHub 素材庫（`new_assets/` 為空），無新生成／補幀素材；`assets/ASSET_CATALOG.json`（502 檔）與 `assets/ASSET_CATALOG.md` 已登記本輪複用的 `assets/btc_eth_2027_bottom/btc_eth_extreme_fear_dawn.jpg` 與 `assets/laomo_v2/clips/explain-grey.mp4`，無需補登。
- **repo 狀態**：Cycle 8 `v2.8` 已以 opt-in 方式收編並推送至 `feat/vtuber-30fps-engine-v2`；`main` 與既有每日工作流未變動。
- **新素材**：本輪未生成新視覺素材（`new_assets/` 為空），全部複用既有素材庫。

## Cycle 8 頻道規則適配（2026-12-22 最終移植補記）

- `v2_expectation_flip`／`v2_stablecoin_ebb_tide` 已入 v2_overlay 輪替池（pool 54），數字只用查證值、KPI 最終值淡入不從 0 滾動。
- 老莫慢速沉穩可採句尾停頓；pitch 依頻道規則統一 +0Hz、不做音高偏移，rate 不逐句標記（覆蓋上文 rate -8%／pitch -14Hz 原案）。
- 新手課骨架（EP04 驗證）：hook 痛點+承諾 → 固定片頭 → STEP 章節卡 → 結論卡→真截圖 inset+紅框（紅框須逐幕對位）→ 雙主播收尾 → 老莫避雷 → 檢查點打勾；訂閱 CTA 自然 2–3 處；不預告下一堂。
- 逐幕嚴格審查鐵則優先：宣稱 vs 畫面逐幕核對、附證據清單，不合格擋交付／公開。
