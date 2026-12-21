# Self-Learning Cycle 5 Report — 2026-12-21 午間場

> Source: `/workspace/youtube_craft_playbook.md` (Cycle 5 section) and `/workspace/daily_evolution/20261221_13/qa_cycle5.json`.
> Full evolved playbook: [`docs/YOUTUBE_CRAFT_PLAYBOOK.md`](../YOUTUBE_CRAFT_PLAYBOOK.md). Dedup ledger: [`studied_videos_registry.json`](./studied_videos_registry.json).

**Outcome:** self-score 4.5/10 (Pass 1 5.5 → Pass 2 4.5), below the 7.0/10 baseline, so the Cycle 5 engine changes were NOT merged into production builders. The two new reusable visual templates (`v2_psychology_gauge`, `v2_evidence_board`) and the fixed Laomo desk renderer (`render_laomo_desk_v2`) are archived as opt-in library code in [`video_engine_v2/evolution_templates_v5.py`](../../video_engine_v2/evolution_templates_v5.py) + [`video_engine_v2/scenes_evolution_v5.html`](../../video_engine_v2/scenes_evolution_v5.html); no production module imports them.

**Known defects carried to Cycle 6:** (1) AI VTuber clips show slight deformation of static objects (microphone / headphones) while the character moves — background stabilisation is the Cycle 6 priority. (2) The red/green diagonal split scene (`v2_dual_contradiction`, s09) looked nearly empty with only small corner text in spot checks; it is deliberately NOT ported into the v5 template library.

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

## Hardware QA (qa_cycle5.json)

```json
{
  "mp4": "/workspace/daily_evolution/20261221_13/cycle5_evolution_sample.mp4",
  "size_mb": 24.73,
  "duration_s": 40.73,
  "shots": 14,
  "avg_s_per_cut": 2.91,
  "resolution": "1920x1080",
  "fps": "30/1",
  "lufs": -14.2,
  "true_peak_dbfs": -1.4,
  "lra_lu": 2.6,
  "black_frames_events": 0,
  "unique_external_assets": 10,
  "assets_list": {
    "/workspace/daily-crypto-podcast-grokbot/assets/eth_ep01_long/eth_crystal_shatter.mp4": "s01(broll)",
    "/workspace/daily-crypto-podcast-grokbot/assets/vtuber_speaker_bound_clips/dual_cat_talks_roast.mp4": "s03(speaker_vtuber)",
    "/workspace/daily-crypto-podcast-grokbot/assets/vtuber_speaker_bound_clips/dog_solo_deadpan.mp4": "s04(speaker_vtuber)",
    "/workspace/daily-crypto-podcast-grokbot/assets/eth_ep01_long/federal_reserve_eccles_building.jpg": "s05(photo)",
    "/workspace/daily-crypto-podcast-grokbot/assets/vtuber_speaker_bound_clips/cat_solo_curious.mp4": "s07(speaker_vtuber)",
    "/workspace/daily-crypto-podcast-grokbot/assets/eth_ep01_long/goldman_sachs_200_west_street.jpg": "s08(photo)",
    "/workspace/daily-crypto-podcast-grokbot/assets/laomo_v2/clips/point-screen-grey.mp4": "s10(laomo_clip)",
    "/workspace/daily-crypto-podcast-grokbot/assets/eth_ep01_long/cold_wallet_trezor.jpg": "s11(photo)",
    "/workspace/daily-crypto-podcast-grokbot/assets/vtuber_speaker_bound_clips/dual_dog_talks_excited.mp4": "s12(speaker_vtuber)",
    "/workspace/daily-crypto-podcast-grokbot/assets/eth_ep01_long/eth_wallstreet_vault.mp4": "s13(broll)"
  }
}
```
