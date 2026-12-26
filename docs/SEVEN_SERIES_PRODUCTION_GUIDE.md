# 幣圈報報｜七大主題製片規格與發布節奏（Engine v2.9）

本文件彙整自 `daily-crypto-podcast` 移植並全面升級至 **30fps 講者綁定 VTuber（以太喵 × 比特汪）＋ v2.8 / v2.9 動態視覺工藝** 的七大核心節目系列與標準發布節奏。

## 一、七大主題與發布節奏總表

所有節目預設 YouTube 上傳隱私皆為 **`unlisted`（不公開）**，確認成片品質通過後才由頻道主核准轉公開；每支長片皆支援配套 **9:16（1080×1920）引流 Shorts**。

| # | 主題名稱 | Series ID | 發布節奏（UTC+8） | Cron（UTC） | 目標片長 | 主播配置（30fps VTuber） | 老莫分析 |
|---|---|---|---|---|---|---|---|
| 1 | **每日晨報** | `daily_morning` | 週二至週日 08:00（品質優先） | `0 0 * * 2,3,4,5,6,0` | 8–12 分鐘 | 以太喵 × 比特汪 雙主播 | 條件觸發（-8% 慢速） |
| 2 | **幣圈週報** | `crypto_weekly` | 每週一 08:00 | `0 0 * * 1` | 18–24 分鐘 | 以太喵 × 比特汪 雙主播 | 內建（-8% 慢速） |
| 3 | **喵懂幣圈** | `miaodong_crypto` | 每週三 10:00（頻道招牌） | `0 2 * * 3` | 10–15 分鐘 | 以太喵 單人喜劇棚拍（附主題對聯） | 否 |
| 4 | **好書深潛** | `book_deep_dive` | 每兩週一次 週六 09:00 | `0 1 1-7,15-21 * 6` | 30–40 分鐘 | 以太喵 × 比特汪 雙主播 | 內建（-10% 慢速） |
| 5 | **比特幣新手10堂課** | `bitcoin_beginner_10` | 每週六 09:00（EP01–EP10 循序） | `0 1 * * 6` | 12–18 分鐘 | 以太喵 × 比特汪 雙主播 | 內建（-10% 慢速） |
| 6 | **名人訪談 · 喵解讀** | `celebrity_interview_meow` | 每日一篇 18:00 | `0 10 * * *` | 10–15 分鐘 | 以太喵 單人最右欄解說＋雙語訪談原音 | 否 |
| 7 | **比特汪開講** | `bitdog_talks` | 每週日 12:00 | `0 4 * * 0` | 15–20 分鐘 | 比特汪 單人主講（`dog_solo_*.mp4`）＋可選以太喵客串 | 否 |

> 我方適配註記：排程表為參考規格，series_unified_v2 workflow 在我方 repo 為 manual-only，不啟用 cron，避免與既有系列排程重複上傳；實際發布節奏以頻道排程為準。

機器可讀排程設定檔：[`config/series_publishing_schedule.json`](../config/series_publishing_schedule.json)。

## 二、七大主題共用製片升級標準（Engine v2.9）

1. **流暢 30fps VTuber 動畫（以太喵 × 比特汪）**
   - 全部 7 大主題統一透過 `video_engine_v2/speaker_vtuber.py` 解析 `assets/vtuber_speaker_bound_clips/` 的 16 支 30fps 原生動畫片段（含 `cat_solo_*`、`dog_solo_*`、`dual_cat_talks_*`、`dual_dog_talks_*`）。
   - 嚴禁靜態角落圓形頭像、2D 貼片嘴巴或卡頓的靜態 PNG 切換；全面消除舊版 `remotion_daily` 比特汪無動畫的限制。
2. **v2.8 / v2.9 動態視覺與去重閘門**
   - 支援 Cycle 8 / Cycle 9 選用動態模板：`v2_zoom_out_reveal`（單日放大拉遠全景）、`v2_fund_divergence_bars`（零軸雙向資金分流圖）、`v2_expectation_flip`（翻牌反轉卡）、`v2_stablecoin_ebb_tide`（雙軌退潮圖）。
   - 全面整合 `assets/ASSET_CATALOG.json` 去重檢查（同支影片內 B-roll／照片絕不重複），並嚴禁電視「無訊號／SMPTE 彩條」過場。
   - 所有 SFX 包絡線共用 NaN-safe `nan_safe_envelope`，所有中文步驟卡共用 `draw_fitted_text_box` 自動換行與縮字防爆框。
3. **固定 16:9 頻道品牌片頭與片尾**
   - 16:9 長片一律保留固定片頭（`info.mp4` + `info.mp3`，置於 5–12 秒冷開場鉤子後）與原生 16:9 固定片尾（`outro.mp3` + `media/branding.py` 原生 16:9 `main_outro.mp4`）。
   - 嚴禁在 16:9 橫式長片中放入 9:16 直式 `short_outro_frame.png`。
4. **腳本與旁白硬性規範**
   - 全程面向 YouTube 觀眾（不稱呼頻道主、不洩漏幕後指令、不提 YouTube Analytics 年齡區間如「35 到 44 歲」）。
   - 自然融入 1–3 處訂閱 CTA；老莫分析保持沉穩慢速（`-8%` 至 `-10%`）。
   - **喵懂幣圈專屬規則**：棚拍畫面左右懸掛主題訂製對聯（上聯／下聯／橫批），但腳本與旁白**絕不唸出或提及對聯**，由程式閘門強制把關。

## 三、快速驗證與操作指令

```bash
# 列出 7 大主題與發布節奏
python3 -m video_engine_v2.series_runner --list

# 驗證單一主題的 30fps VTuber 素材、品牌與規則並輸出 1920x1080 預覽幀
python3 -m video_engine_v2.series_runner --series miaodong_crypto --smoke-render /tmp/smoke_out

# 執行七大主題完整自動化測試
python3 -m unittest tests.test_seven_series_v2 tests.test_bitdog_gates tests.test_erchuang_scaffold -v
```
