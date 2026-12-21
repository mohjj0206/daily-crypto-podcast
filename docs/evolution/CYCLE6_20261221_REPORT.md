# Self-Learning Cycle 6 Report — 2026-12-21 晚間場

> Source: `/workspace/youtube_craft_playbook.md` (Cycle 6 section), `/workspace/daily_evolution/20261221_20/qa_cycle6.json`, `/workspace/daily_evolution/20261221_20/stabilized_vtuber/stabilization_report.json`.
> Full evolved playbook: [`docs/YOUTUBE_CRAFT_PLAYBOOK.md`](../YOUTUBE_CRAFT_PLAYBOOK.md). Dedup ledger: [`studied_videos_registry.json`](./studied_videos_registry.json).

**Outcome:** Pass 2 `videoReview` **7.0 / 10**, meeting the >= 7.0/10 merge bar (Cycle 5 was 4.5/10). The Cycle 6 v2.6 upgrades are formalized as opt-in library code in `video_engine_v2/` (no production builder or existing daily workflow is changed), and all 6 reusable Cycle 6 media assets are archived and catalogued.

**videoReview verdict (Pass 2):**
- Shot 9 (`laomo_desk_v2`): TV graphic is recessed within the physical bezel with inner shadow & sheen, pointing hand cleanly in front with accurate perspective.
- Hook, pacing, `v2_timeline_domino`, `v2_hidden_mechanism`, stabilized VTuber clips (zero warping/ghosting), audio & subtitles all clean and synchronized.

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

## Stabilization metrics (stabilization_report.json, strict static studio mask)

| Clip | Static mask | Static std before | Static std after | Reduction | Moving-region MAE |
|---|---:|---:|---:|---:|---:|
| `dual_cat_talks_explain_stab.mp4` | 63.0% | 1.2632 | 0.6226 | -50.72% | 2.175 |
| `dog_solo_analyze_stab.mp4` | 67.6% | 1.4565 | 0.875 | -39.93% | 1.762 |
| `cat_solo_emphasize_stab.mp4` | 67.6% | 0.8175 | 0.196 | -76.03% | 1.763 |
| `dual_dog_talks_warn_stab.mp4` | 66.6% | 1.3984 | 0.7666 | -45.18% | 1.989 |

Average strict static-region jitter reduction: **52.97%**.

## Archived reusable assets (SHA256-deduplicated against `assets/ASSET_CATALOG.json`; 0 duplicates found)

| Path | Size (bytes) |
|---|---:|
| `assets/evolution_c6/c6_liquidity_dam_3d.jpg` | 730,326 |
| `assets/evolution_c6/c6_whale_sonar_vault_3d.jpg` | 486,767 |
| `assets/vtuber_speaker_bound_clips/stabilized/dual_cat_talks_explain_stab.mp4` | 3,685,055 |
| `assets/vtuber_speaker_bound_clips/stabilized/dog_solo_analyze_stab.mp4` | 2,631,449 |
| `assets/vtuber_speaker_bound_clips/stabilized/cat_solo_emphasize_stab.mp4` | 3,216,823 |
| `assets/vtuber_speaker_bound_clips/stabilized/dual_dog_talks_warn_stab.mp4` | 2,771,664 |

`assets/ASSET_CATALOG.json`: total_files 474 → **480**.

## Formalized engine modules (v2.6, opt-in)

- [`video_engine_v2/vtuber_stabilizer.py`](../../video_engine_v2/vtuber_stabilizer.py) — static-anchor stabilizer module + CLI (`python3 -m video_engine_v2.vtuber_stabilizer SRC DST` or `--clips ... --out-dir ...`).
- [`video_engine_v2/evolution_templates_v6.py`](../../video_engine_v2/evolution_templates_v6.py) — exports `v2_hidden_mechanism`, `v2_timeline_domino`, `v2_psychology_gauge`, `v2_evidence_board`, and physical-bezel + foreground hand-mask `render_laomo_desk_v2`. Smoke: `python3 -m video_engine_v2.evolution_templates_v6 --out-dir /tmp/evo_v6_smoke`.
- [`video_engine_v2/scenes_evolution_v6.html`](../../video_engine_v2/scenes_evolution_v6.html) + [`video_engine_v2/render_evolution_v6.mjs`](../../video_engine_v2/render_evolution_v6.mjs) — Cycle 6 HTML scenes and their 30fps headless renderer.

## Hardware QA (qa_cycle6.json)

```json
{
  "mp4": "/workspace/daily_evolution/20261221_20/cycle6_evolution_sample.mp4",
  "size_mb": 18.74,
  "duration_s": 38.83,
  "shots": 13,
  "avg_s_per_cut": 2.99,
  "resolution": "1920x1080",
  "fps": "30/1",
  "lufs": -13.9,
  "true_peak_dbfs": -2.2,
  "lra_lu": 2.8,
  "black_frames_events": 0,
  "unique_external_assets": 8,
  "assets_list": {
    "/workspace/daily_evolution/20261221_20/assets_new/c6_liquidity_dam_3d.jpg": "s01(broll_3d_ken_burns)",
    "/workspace/daily_evolution/20261221_20/stabilized_vtuber/dual_cat_talks_explain_stab.mp4": "s03(stabilized_vtuber)",
    "/workspace/daily_evolution/20261221_20/stabilized_vtuber/dog_solo_analyze_stab.mp4": "s04(stabilized_vtuber)",
    "/workspace/daily_evolution/20261221_20/assets_new/c6_whale_sonar_vault_3d.jpg": "s05(photo_3d)",
    "/workspace/daily_evolution/20261221_20/stabilized_vtuber/cat_solo_emphasize_stab.mp4": "s07(stabilized_vtuber)",
    "/workspace/daily-crypto-podcast-grokbot/assets/laomo_v2/clips/point-screen-grey.mp4": "s09(laomo_clip)",
    "/workspace/daily_evolution/20261221_20/stabilized_vtuber/dual_dog_talks_warn_stab.mp4": "s11(stabilized_vtuber)",
    "/workspace/daily-crypto-podcast-grokbot/assets/eth_ep01_long/metaphor_bull_vs_bear.mp4": "s12(broll)"
  },
  "contact_sheet": "/workspace/daily_evolution/20261221_20/contact_sheet.jpg",
  "qa_frames": {
    "s02": "/workspace/daily_evolution/20261221_20/frame_v2_timeline_domino.jpg",
    "s05": "/workspace/daily_evolution/20261221_20/frame_v2_evidence_board.jpg",
    "s06": "/workspace/daily_evolution/20261221_20/frame_v2_hidden_mechanism.jpg",
    "s07": "/workspace/daily_evolution/20261221_20/frame_vtuber_stab.jpg",
    "s08": "/workspace/daily_evolution/20261221_20/frame_v2_psychology_gauge.jpg",
    "s09": "/workspace/daily_evolution/20261221_20/frame_laomo_desk_v2.jpg",
    "s13": "/workspace/daily_evolution/20261221_20/frame_v2_kpi_slam.jpg"
  },
  "pass2_laomo_quad_tl_tr_br_bl": [
    [
      1068,
      176
    ],
    [
      1902,
      40
    ],
    [
      1890,
      827
    ],
    [
      1072,
      748
    ]
  ]
}
```
