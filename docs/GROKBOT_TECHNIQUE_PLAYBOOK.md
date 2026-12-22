# GROK BOT 技巧拆解 Playbook（2026-12-20）

Mo 指示：務必把 grokbot 技巧學起來、盡量學、實際應用，下次成品
要看得出差異。本文件逐項拆解手法與參數，寫成我們可重用規則；
程式參數在 `media/v2_overlay.py` 的 `V2_PARAMS`，技巧入
`presentation_techniques.LEARNED_TECHNIQUES` overlay 輪替池
（只增不刪、全部輪替）。學手法不抄未查證內容；sprite 未逐幀
驗收（耳機一前一後）不換正式主播；禁止去背；事實查證優先。

## 1. 節奏骨架：beat 驅動，不是 slide 驅動
- 手法：劇本拆 beat（每 beat 一句話/一個數據點），TTS 逐 beat
  合成並拿 WordBoundary 時間，畫面元素揭露時刻綁 beat 內的
  關鍵詞位置（syncT），不是整幕固定秒數。
- 參數：元素進場 easeOutQuart/easeOutBack，單元素 0.55–0.85s
  落地；多列 stagger 每列延遲 0.14s；數字滾動 easeOutCubic
  同步口播到 syncT 才停。
- 我們套法：scene emphasis_at_sec 已綁關鍵數字位置比例；
  v2_wordboundary_highlight 高亮條標關鍵數字。下一步：Azure
  WordBoundary 事件接字幕逐字高亮（未全接，誠實註明）。

## 2. 主持活起來：pose + 聽者反應 + 口型平滑
- 手法：6 pose（neutral/point_explain/excited_pump/shocked_lean/
  thinking_chin/smirk_roast），軀幹 pivot 傾斜 ±8–12°、節奏
  bounce、呼吸縮放；聽者不僵住：前傾、跟說話者能量點頭、
  漫畫徽章彈出（easeOutBack，延遲 0.10s）。
- 口型：RMS 包絡 5 幀 Hanning 平滑 + hysteresis 門檻 + 最小
  hold 4 幀（峰值 5 幀，133–167ms），4 嘴型狀態；眨眼交錯
  （貓週期 2.85s/狗 3.10s，眨眼 5 幀，offset 錯開）。
- 我們套法：v2_banter_listener_badge、v2_lipsync_blink_ring
  套現有主播窗；正式主播仍用定版庫片段（同貓不換臉），
  pose 參數供日後補庫 brief：傾斜 8–12°、徽章延遲 0.1s、
  眨眼週期貓 2.85s 狗 3.10s 交錯。

## 3. 數據場景物件化（不畫裸圖表）
- surge_chart：上衝折線+箭頭，prog easeOutCubic 到 syncT。
- fear_gauge：半圓儀表四色段+指針，值查證才畫（我們鐵則）。
- etf_tugofwar：雙向拉鋸條，流入/流出方向感，長度須對應
  查證金額比例才可定量，否則只作方向強調不冒充比例。
- kpi_slam：大數字 easeOutBack 砸落（0.18s 延遲、0.55s 落地）。
- ticker_pulse/headline_zoom：標題 0.94→1.02 慢 zoom 2.6s，
  螢光筆 0.35s 後掃 0.85s。
- 我們套法：v2_surge_chart/v2_fear_gauge/v2_etf_tugofwar 已
  繪製進 chart/bignum 幕與 Shorts 資訊卡；數字只用查證值。

## 4. 聲音設計：程序化 SFX + BGM ducking + 笑點留白
- 手法：SFX 全程序合成（whoosh/impact/pop/chime/riser/
  rimshot 冷笑話鼓點），BGM 在人聲段 duck 到 0.30、無聲段
  0.88（包絡門檻 0.015、平滑窗），笑點前 BGM dropout 留白
  再 rimshot；TTS 靜音修剪門檻 0.012、pad 22ms；母帶
  -14 LUFS EBU R128；片尾音樂在最後一字之後才進。
- 我們套法：media/audio.py 已有程序化 SFX bank 與增益表；
  v2_procedural_sfx_wave 視覺落點對齊 SFX cue；新增規則：
  冷笑話/逗哏落點配 rimshot 類 cue、BGM duck 參數照上表。

## 5. 相聲引擎：笑話要扣題且不重複
- 手法：依市場 regime（extreme_fear/short_squeeze/
  etf_divergence/regulation_bullish/rally）選梗，跨集
  anti-repeat 追蹤，audit_script_humor 檢查密度與相關性。
- 我們套法：v2_crosstalk_rhythm 氣泡標逗哏/捧哏節奏；
  寫稿規則：梗扣當天數據、regime 對應、近集不重複同梗。

## 6. 畫面質感：Canvas 動態底 + EQ + vignette
- 手法：cyber 背景粒子、底部 EQ 條跟 RMS 跳、vignette 壓角，
  元素永遠在動但不搶主體；30fps 全程。
- 我們套法：v2_canvas_30fps_scene 角標速度線；管線本來
  30fps；EQ/粒子全場景底為分階段項目（未全接）。

## 7. Shorts builder：選窗避片頭、9:16 安全框
- 手法：從主片 beats 選最衝突窗、避片頭片尾、直式重排
  安全邊、第一幀衝突數字。
- 我們套法：v2_shorts_9x16_frame 安全框 + 資訊卡 v2 疊加；
  引流 Shorts 既有規則（≤45s、說明第一行主片連結）不變。

## 8. 老莫 v2：同服裝手勢庫 + 動態電視卡
- 手法：8 支同服裝手勢片段依旁白情緒排程、電視卡透視貼入
  螢幕逐行揭露、punch-in、單行字幕。
- 我們套法：v2_laomo_gesture_tvcard 電視卡框；片段整幅
  使用、mask 預設關（禁止去背）；觸發條件不變。

## 9. QA audit：成品自己驗
- 手法：ffprobe/blackdetect/ebur128 + contact sheet 4x4，
  渲染後自動 audit 才算完成。
- 我們套法：自檢抽幀+log [V2Overlay] 行+scene_plan
  overlay_techniques 對照，確認本集實際用到的 v2 技巧；
  沒用到查根因，不得只宣稱已接。

## 分階段誠實清單
- 已接（下次成品看得到）：11 項 v2 overlay 輪替繪製進
  日報/新手數據幕與獨立 Shorts 資訊卡、排程指示更新。
- 未全接：v2 HTML Canvas 全場景取代 scene engine、Azure
  WordBoundary 逐字時間軸、sprite 主播（耳位驗收後）、
  EQ/粒子全場景底。逐步接，不宣稱已全接。

## 10. Cycle 2+3（grokbot 69102f7，2026-12-20 移植）
- 新場景 scale_metaphor/editorial_callout/frontier_curve/
  chapter_rail 已繪製進 media/v2_overlay.py 並入 overlay 輪替池
  （只增不刪），日報/新手/好書 renderer 與 Shorts 資訊卡共用；
  自檢看 [V2Overlay] log 與抽幀。參數 sync_t 1.65s、slam 0.45、
  呼吸 1.2%/2.4Hz。
- 唯一性守衛：同集素材不得重複，pipeline 硬失敗；先查
  assets/ASSET_CATALOG.json，挑選器 media/grok_asset_catalog.py
  pick_asset(tags, used)，生成示意標示意、EP03 素材暫停、
  主播 clips 未驗收 opt-in。
- speaker-bound push-in 3.5%、聽者 -24%/說話者 +6%；耳機未
  逐幀驗收不換正式主播。TTS $T 兆美元修復。

## §11 Cycle 4（55451ab，2026-12-21）說故事+Solana 場景

- 說故事共鳴 10 規則＋6 項 QA：media/storytelling_resonance.py，
  寫稿自檢用；共鳴不編造。
- sol_visuals 五場景入 v2_overlay 輪替池（見 VIDEO_ENGINE_V2.md）。
- mci30 clips 耳位未符一前一後，opt-in 整幅不去背，不換正式主播。
- Solana 腳本未查證，公開前逐項查證。

## §12 Cycle 5（03d9b01，2026-12-21）v5 模板+Shorts builder
- v2_psychology_gauge/v2_evidence_board/v2_laomo_desk 入
  v2_overlay 輪替池（日報/新手/好書/Shorts 共用，只增不刪）；
  數字只用查證值，老莫整幅不去背。
- Solana EP02 9:16 companion Shorts builder 已移植；pitch 統一
  +0Hz、mci30 主播 opt-in（耳位未符不換正式主播）、腳本數字
  公開前逐項查證。Cycles 1-5 playbook/ledger 入 docs。

## §13 Cycle 6（b523b4f，2026-12-21）v6 模板+穩定器
- v2_hidden_mechanism/v2_timeline_domino 入 v2_overlay 輪替池
  （日報/新手/好書/Shorts 共用，只增不刪）；數字/日期只用
  查證值，無值不畫；報告範例數字未查證不得原樣上片。
- vtuber_stabilizer.py 靜物鎖定穩定化（中位數幀鎖背景/麥克風，
  動作區保留原像素）；stabilized 4 支抽幀耳位未符一前一後
  定版，opt-in 整幅不去背，不換正式主播。
- evolution_c6 2 張 3D 圖標生成示意；Cycles 1-6 playbook/ledger
  入 docs。

## §14 冷錢包深潛（981fc65，2026-12-22 移植）
- v2_cw_protection_boundary/v2_cw_address_anatomy/
  v2_cw_signature_types 入 v2_overlay 輪替池（日報/新手/好書/
  Shorts 共用，只增不刪）；只畫概念，數字只用查證值，原
  cold_wallet_visuals 未查證統計（83%/99% 等）不原樣上片。
- 15 分鐘主片/9:16 Shorts builders + 腳本 JSON 已移植；workflow
  改 manual-only、上傳預設 false/unlisted、trigger 停用；pitch
  統一 +0Hz、老莫不做音高偏移。腳本公開前逐項查證。
- cold_wallet_deep_dive 8 張圖標生成示意；catalog total_bytes
  保留我方累計（grok 版該欄位倒退未採用）。

## §15 Cycle 7 v2.7（grokbot 855db90，2026-12-22 移植）

- 新技巧入 overlay 輪替池（只增不刪、內容資格判定）：`v2_macro_contagion`
  全球流動性傳染鏈、`v2_leverage_decay` 槓桿波動耗損雙曲線、
  `v2_orderflow_ledger` 訂單流帳本；概念圖，數字只用 scene 查證值，
  原模板示範數字不上片。單一左對齊大標＋6px 章節條、留白≥25% 併入
  版面紀律（舊技巧不刪、降頻）。
- BTC/ETH 2027 底部主片/Shorts builders + visuals + 腳本 JSON 移植為
  opt-in；腳本預測主張公開前逐項查證、不得當事實播報。workflow
  manual-only 無 push、上傳預設不公開；pitch 統一 +0Hz、老莫音高
  偏移移除；btc_eth_2027_bottom 5 圖標生成示意。

## §16 Cycle 8 v2.8 + 新手第4堂（grokbot 4f78787，2026-12-22 移植）

- 新技巧入 overlay 輪替池（只增不刪、內容資格判定）：
  `v2_expectation_flip` 直覺 vs 現實翻牌、`v2_stablecoin_ebb_tide`
  BTC×穩定幣雙軌退潮；概念圖數字只用 scene 查證值。
- 新手第4堂 main/shorts builders + visuals + 腳本 + 8 張 MAX 真實
  UI 截圖 + 縮圖移植；channel_branding 固定品牌片頭模組入庫。
  workflow 改 manual-only 無 push；pitch 統一 +0Hz、老莫音高偏移
  移除、大陸腔 fallback 聲線移除；catalog 合併保留我方累計。
- 第4堂骨架學入第5堂：hook→固定片頭→STEP卡→真截圖inset紅框
  →雙主播收尾→老莫避雷→四檢查點；不照抄預告下一堂、免責重複。
