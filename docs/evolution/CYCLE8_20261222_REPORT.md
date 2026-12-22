# Self-Learning Cycle 8 Report — 2026-12-22 午間場

> Source: `/workspace/youtube_craft_playbook.md` (Cycle 8 section), `/workspace/daily_evolution/20261222_13/qa_cycle8.json`.
> Full evolved playbook: [`docs/YOUTUBE_CRAFT_PLAYBOOK.md`](../YOUTUBE_CRAFT_PLAYBOOK.md). Dedup ledger: [`studied_videos_registry.json`](./studied_videos_registry.json).

**Outcome:** Pass 1 `videoReview` **6.5 / 10** -> Pass 2 **7.6 / 10**, above the >= 7.0/10 merge bar and above the Cycle 7 baseline of 7.5/10. The Cycle 8 v2.8 upgrades (`v2_expectation_flip`, `v2_stablecoin_ebb_tide`, Laomo calm slow-speech spec `LAOMO_VOICE_V8` rate -8% + 0.18s sentence-final pause, and `render_laomo_desk_v8` with the TV KPI locked to its final value) are formalized as opt-in library code in `video_engine_v2/` (no production builder or existing daily workflow is changed). No new media assets were generated this cycle: all 9 external media assets were reused from the existing GitHub library, and `assets/btc_eth_2027_bottom/btc_eth_extreme_fear_dawn.jpg` and `assets/laomo_v2/clips/explain-grey.mp4` are already catalogued.

---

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
