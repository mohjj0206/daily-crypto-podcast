# Remotion 日報管線（並行試作，未取代舊管線）

2026-12-26 小樣（4.5 分鐘、720p、逐字字幕/數字滾動/圖表生長）程式化骨架。
取代評估約 34%（見頻道工作區 REPLACEMENT_ASSESSMENT.md）：素材庫、主播庫動畫、
引流 Shorts、上傳排程尚未接，**舊管線（render.yml）照常是正式日報**。

## 跑法
- GitHub Actions：`Remotion Daily (test only, no upload)` workflow_dispatch，
  `test_mode` 預設 true（只渲染＋artifact）；`test_mode=false` 目前 fail-closed，
  本管線沒有任何上傳步驟，不會誤發。
- `use_azure` 預設 false（靜音佔位、省額度）；true 才用既有 secrets
  `AZURE_SPEECH_KEY` / `AZURE_SPEECH_REGION`（與 render.yml 同名），
  以太喵 HsiaoChen、比特汪 YunJhe，逐段快取＋`azure_usage.jsonl` 用量紀錄。
- 本機：`python3 scripts/prepare_timeline.py examples/timeline.smoke.json --smoke
  && python3 scripts/azure_tts.py && npm install && npm run render
  && python3 scripts/make_evidence.py out/daily.mp4`

## Timeline 輸入格式
JSON list，每幕 `{id, scene, speaker(cat|dog|none), text, dur, title?, bars?,
cards?, material?, audio?}`。新幕用 `scene:"generic"`＋title/bars/cards 參數化；
舊命名場景（hook/price/etf/fear…）仍帶 2026-12-26 小樣寫死數據，prepare 會警告，
正式使用前須逐一改參數化。劇本/facts 沿用舊管線產出轉 timeline，本管線不產稿不查證。

## 閘門（prepare_timeline.py，擋渲染）
結構/字幕存在、內部術語黑名單（鉤子/hook/拆解…）、同素材不重複、
鬥嘴 ≥3、冷笑話 ≥1、訂閱 CTA 2–3（`--smoke` 只供 CI 煙霧測試放寬計數）。
證據：`make_evidence.py` 產 ffprobe＋每 10 秒幀＋逐幕宣稱清單；
人眼整片看完聽完仍是交付條件，程式證據不能代替。

## 切換 / Fallback
- 切換條件：素材層（動態 ≥70%）、主播庫 speaking 片段、引流 Shorts、上傳
  （unlisted 先行、Mo 同意才公開）四項接完，且雙產出對照 2–3 天數據不輸舊版。
- Fallback：任一步失敗就用舊管線 render.yml 出當日日報；本分支不合併 main
  前不影響正式排程。渲染成本高（完整日報 Actions 估 12–20 分鐘），切換前實測分鐘數。
