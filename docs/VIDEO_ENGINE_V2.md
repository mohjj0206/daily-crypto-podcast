# Video Engine v2 — 30fps VTuber & Borderless Motion Graphics Engine

Formalized, GitHub-Actions-ready 30fps video production engine for **幣圈報報｜以太喵 × 比特汪**.

## Key Upgrades over Legacy Slideshow Pipeline
1. **Natural, Slower Smoothed VTuber Lip-Sync (`video_engine_v2/lipsync.py`)**:
   - 5-frame (~167ms) Hanning-smoothed RMS envelope + hysteresis thresholds + **minimum 4–5 frame (~133–167ms) mouth-state hold** across 4 aligned mouth states (`m0..m3`) and natural staggered eye blinks (`open/blink`).
2. **Expressive Speaking Body Language & Active Two-Host Interaction (`video_engine_v2/scenes_v2.html`)**:
   - 6 speaking poses (`neutral`, `point_explain`, `excited_pump`, `shocked_lean`, `thinking_chin`, `smirk_roast`) with Live2D-style torso pivot sway, tilt, and pose-specific kinetic FX.
   - Active listener reactions: while one host talks, the other visibly leans in, nods to the speaker's energy, and pops comic badges (`💦`, `?`, `!`, `😏`, `🔥`, `❄️`).
3. **相聲雙人搭檔（逗哏 × 捧哏）Humor & Cold-Joke Engine (`video_engine_v2/crosstalk_jokes.py`)**:
   - Wired directly into `HOST_PERSONA_BIBLE.md`, `knowledge_base/host_catchphrases.json`, and `knowledge_base/crosstalk_jokes.json`.
   - Enforces topical relevance (`適時加入`) and anti-repeat tracking across regimes (`extreme_fear`, `short_squeeze`, `etf_divergence`, `regulation_bullish`, `rally`).
4. **Reusable Asset Library & Dual Mode (`assets/asset_manifest.json`)**:
   - **Zero-API Library Mode (default)**: Uses the 16 committed VTuber sprites (`assets/vtuber_v2/`) and 6 compact 1080p30 3D cinematic B-roll clips (`assets/broll_3d/`) at zero extra API cost.
   - **Optional Video-Gen API Hook**: Set `VIDEO_GEN_API_URL` and `VIDEO_GEN_API_KEY` in GitHub Secrets to generate custom B-roll on demand with automatic fallback to the reusable library.

## CLI Usage
```bash
python3 -m video_engine_v2.cli \
  --episode path/to/episode.json \
  --out output/episode_final.mp4 \
  --contact-sheet output/contact_sheet.jpg
```

## GitHub Actions Automation
Trigger **Daily Crypto Report v2 (30fps VTuber Engine)** (`.github/workflows/daily_report_v2.yml`) via `workflow_dispatch`:
- `privacy_status`: defaults to `unlisted` (`unlisted | private | public`).
- `upload_to_youtube`: set `true` to hand the rendered MP4 + thumbnail directly to the repo's existing YouTube OAuth uploader (`YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`).

## Transplant notes (2026-12-20, from daily-crypto-podcast-grokbot)

Isolated optional engine; it does NOT replace the formal Daily/Shorts/beginner
pipelines. Adaptations for channel rules:

- Uniform TTS rate only; per-beat pitch/rate tags removed.
- Laomo person-mask keying is OFF by default (`LAOMO_PERSON_MASK=1` is
  experiment-only); formal renders keep the host clip whole.
- Workflow is manual-only, upload defaults to false, privacy defaults to
  unlisted. No push trigger.
- The grokbot 2026-12-20 episode JSON was NOT transplanted (unverified
  claims); `video_engine_v2/episodes/sample_verified.json` uses only
  2026-12-20 Daily verified numbers.
- VTuber sprites are a new side-profile set, not yet brand-locked host
  replacements: do not swap formal hosts until ear placement (one ear in
  front of headband, one behind) and identity are re-verified frame by frame.
- `assets/broll_3d/` clips are generated metaphor illustration, not real
  footage; label them as generated when used.

## 正式管線接線（2026-12-20，Mo：能學的都學、應用到下次製作）

- 11 項 v2 技巧加入 `presentation_techniques.LEARNED_TECHNIQUES`
  overlay 輪替池（只增不刪，舊技巧全保留、全部輪替；從未用過的
  v2 技巧優先排入，確保下次成品實際用到，用過後回正常輪替）。
- 繪製實作 `media/v2_overlay.py`：日報/新手/好書 scene engine 的
  chart/bignum 幕（`media/scene_engine/renderer.py`）與獨立 Shorts
  資訊卡（`media/shorts_info_card.py`）實際疊加；非 v2 技巧 no-op，
  失敗不擋片。數字只用 scene/spec 查證值，無值不畫數字。
- 現有管線本來就是 30fps（renderer FPS=30）、程序化 SFX bank
  （media/audio.py whoosh/impact/riser + ducking 增益）；v2 的
  口型/眨眼/聽者反應只學手法套現有主播窗，sprite 未逐幀驗收
  （耳機一前一後）前不換正式主播。老莫 v2 手勢片段整幅使用、
  mask 預設關（禁止去背），觸發條件不變。
- 尚未全接：v2 HTML Canvas 全場景取代 scene engine、WordBoundary
  逐字時間軸（現用關鍵詞高亮條近似）、sprite 主播。分階段推進，
  不得宣稱已全接。

## GROK BOT 同步移植（2026-12-20 晚，feat/vtuber-30fps-engine-v2 @2aceff1，92 檔）

Mo 明確同意複製並執行後全量移植，清單見 `assets/grokbot_sync_manifest.json`：
雙軌阿拉伯數字字幕/TTS 單位（text_tracks）、VTuber clip library＋
speaker-bound 引擎（speaker_vtuber/subtitle_bar）、poses 20 張、
speaker-bound clips 16 支、vtuber_v3 clips 6 支、book_ep03_long／
eth_ep01_long 素材與 35 分鐘 builders、字幕 2 行分頁修復、2 個新測試。

規則適配（不照單全收）：
- 統一語速、移除逐句 pitch（audio 與三個 builder）。
- 老莫 person mask 預設關（禁止去背），`LAOMO_PERSON_MASK=1` 才實驗。
- pipeline audit regex 保留我方修復版（`\s`），不退回 grok 版。
- studio 引擎預設 html；clips 為 opt-in（`VTUBER_STUDIO_ENGINE=clips`），
  耳機耳位未逐幀驗收（一前一後）前不換正式主播。2026-12-20 抽幀
  目視：同貓狗一致，但耳位未符定版、clip05 耳機 logo 異常。
- 三個 workflow 全 manual-only、無 push trigger、上傳預設 false/unlisted；
  日報 v2 預設仍 sample_verified，不用未查證 episode JSON 當預設。
- 好書 EP03 暫停中：builder/workflow 只移植不執行不發布，等 Mo 恢復。
- book/eth/episode 腳本數據未查證，公開前逐項查證，絕不原樣發布；
  生成素材標示意非實拍。
## GROK BOT 同步移植 Cycle 4（2026-12-21，feat/vtuber-30fps-engine-v2 @55451ab，18 檔）

Mo 明確同意複製並執行。新增：Brain Bro 說故事共鳴規則
（docs/STORYTELLING_RESONANCE_RULES.md）、EP02 Solana 深潛腳本/builder/
sol_visuals、sol_ep02_long 6 張圖、mci30_vtuber_clips 5 支真 30fps 片段、
ASSET_CATALOG 更新（474 檔）。

學會使用（接進正式製作，不是只 copy）：
- sol_visuals 五場景手法入 media/v2_overlay.py：v2_sol_chapter_divider /
  v2_sol_quote_card / v2_sol_cycle_chart / v2_sol_etf_flows /
  v2_sol_timeline，加入 presentation_techniques overlay 輪替池
  （只增不刪、未用優先，日報/新手/好書/Shorts 共用，數字只用查證值）。
- 說故事規則程式化 media/storytelling_resonance.py（10 規則＋6 項
  pre-script QA），寫稿自檢呼叫 storytelling_qa()。
- media/grok_asset_catalog.py：mci30 clips 主播 opt-in（抽幀目視耳位
  兩耳同側未符一前一後，不換正式主播、整幅使用不去背）、
  sol_ep02_long 圖標生成示意。

規則適配：builder 統一語速 pitch +0Hz；Solana 腳本數據未查證，
公開前逐項查證、不得原樣發布；生成圖標示意非實拍；無上傳預設變更。

## Scriptwriting & Storytelling Standard

- **Scriptwriting & Human-Resonant Storytelling Rules**: See [`docs/STORYTELLING_RESONANCE_RULES.md`](./STORYTELLING_RESONANCE_RULES.md) (10-rule Brain Bro–inspired multi-perspective storytelling standard & 6-point pre-script QA checklist).

## Self-Learning Craft Playbook & Evolution Archive

- **YouTube Craft Playbook (Cycles 1–6)**: See [`docs/YOUTUBE_CRAFT_PLAYBOOK.md`](./YOUTUBE_CRAFT_PLAYBOOK.md) — integrated 7 golden production rules, retired anti-patterns, per-cycle study notes (10 new videos per cycle), and the Brain Bro human-resonant storytelling rules.
- **Cycle 5 Learning Report (2026-12-21 noon)**: See [`docs/evolution/CYCLE5_20261221_REPORT.md`](./evolution/CYCLE5_20261221_REPORT.md) — studied videos, candidate `v2.5` upgrades, QA results (4.5/10, below the 7.0/10 baseline, so not merged into production) and defects carried to Cycle 6.
- **Studied-Video Dedup Ledger**: See [`docs/evolution/studied_videos_registry.json`](./evolution/studied_videos_registry.json) — 60 unique studied video IDs (Baseline Rounds 1–10 + Cycles 1–6) used to keep each cycle's research non-overlapping.
- **Cycle 5 Opt-in Visual Templates (`video_engine_v2/evolution_templates_v5.py`)**: `v2_psychology_gauge` and `v2_evidence_board` (HTML scenes in [`video_engine_v2/scenes_evolution_v5.html`](../video_engine_v2/scenes_evolution_v5.html), rendered by [`video_engine_v2/render_evolution_v5.mjs`](../video_engine_v2/render_evolution_v5.mjs) via `render_html_templates()`), plus `render_laomo_desk_v2()` (Laomo TV card inset ~4% inside the bezel, LIVE tag inside the TV header, native 30fps). Archived as a reusable library only; no production builder imports it, and the sparse `v2_dual_contradiction` split-screen variant is intentionally excluded. Smoke render: `python3 -m video_engine_v2.evolution_templates_v5 --out-dir /tmp/evo_v5_smoke`.
- **Cycle 5 Learning Report (2026-12-21 noon)**: See [`docs/evolution/CYCLE5_20261221_REPORT.md`](./evolution/CYCLE5_20261221_REPORT.md) — studied videos, candidate `v2.5` upgrades, QA results (4.5/10, below the 7.0/10 baseline, so not merged into production) and defects carried to Cycle 6.
- **Cycle 6 Learning Report (2026-12-21 evening)**: See [`docs/evolution/CYCLE6_20261221_REPORT.md`](./evolution/CYCLE6_20261221_REPORT.md) — 10 studied videos, v2.6 upgrades (static-anchor VTuber stabilization, `v2_hidden_mechanism`, `v2_timeline_domino`, physical-bezel Laomo desk), 2 retired rules (`v2_dual_contradiction`, unstabilized raw VTuber clips), hardware QA and Pass 2 `videoReview` **7.0 / 10** (met the >= 7.0/10 merge bar).
- **Cycle 6 v2.6 Engine Modules (opt-in)**: [`video_engine_v2/vtuber_stabilizer.py`](../video_engine_v2/vtuber_stabilizer.py) locks static studio/mic/desk props to the temporal median while keeping moving faces and hands crisp (`python3 -m video_engine_v2.vtuber_stabilizer SRC DST`); [`video_engine_v2/evolution_templates_v6.py`](../video_engine_v2/evolution_templates_v6.py) exports `v2_hidden_mechanism`, `v2_timeline_domino`, `v2_psychology_gauge`, `v2_evidence_board` (HTML scenes in [`video_engine_v2/scenes_evolution_v6.html`](../video_engine_v2/scenes_evolution_v6.html), rendered by [`video_engine_v2/render_evolution_v6.mjs`](../video_engine_v2/render_evolution_v6.mjs) via `render_html_templates()`) and the physical-bezel + foreground hand-mask `render_laomo_desk_v2()`. No production builder imports these modules. Smoke render: `python3 -m video_engine_v2.evolution_templates_v6 --out-dir /tmp/evo_v6_smoke`.
- **Cycle 6 Archived Assets**: `assets/evolution_c6/` (2 new 3D visuals) and `assets/vtuber_speaker_bound_clips/stabilized/` (4 static-anchor stabilized 30fps VTuber clips), registered in `assets/ASSET_CATALOG.json` (480 files).

## GROK BOT 同步移植 Cycle 6（2026-12-21，feat/vtuber-30fps-engine-v2 @b523b4f，16 檔）

Mo 明確同意複製並執行。新增：v2.6 模板（evolution_templates_v6/
scenes_evolution_v6/render_evolution_v6）、vtuber_stabilizer.py、
evolution_c6 2 張 3D 圖、stabilized 4 支 30fps 主播片段、
ASSET_CATALOG 更新（480 檔）、Cycles 1-6 playbook/ledger/report。

學會使用：v2_hidden_mechanism/v2_timeline_domino 繪進
media/v2_overlay.py 並入 overlay 輪替池（只增不刪、未用優先，
日報/新手/好書/Shorts 共用，數字/日期只用查證值，報告範例
數字未查證不得原樣上片）；stabilizer 供主播片段靜物鎖定；
evolution_c6 圖標生成示意。

規則適配：stabilized 片段抽幀耳位未符一前一後定版，opt-in
整幅不去背、不換正式主播；老莫 desk 整幅使用 mask 預設關。

- Cycle 7 (grokbot 855db90, 2026-12-22): BTC/ETH 2027 bottom builders + evolution v7 templates transplanted opt-in; workflow manual-only, pitch +0Hz, laomo pitch-shift removed, btc_eth_2027_bottom images are generated illustration, script claims must be fact-checked before any publish.

- **Cycle 8 v2.8 + Beginner EP04 (grokbot 4f78787, transplanted 2026-12-22)**: `video_engine_v2/evolution_templates_v8.py` (`v2_expectation_flip`, `v2_stablecoin_ebb_tide`, `render_laomo_desk_v8`), `channel_branding.py` fixed brand intro, Beginner EP04 main/shorts builders + script + 8 real MAX UI screenshots (`assets/beginner_ep04/`). Adaptations: workflow manual-only (no push trigger), TTS pitch unified +0Hz, laomo pitch-shift removed, mainland fallback voices removed, new techniques entered overlay rotation pool (verified numbers only), EP04 script claims must be re-verified before any republication. Laomo voice spec rate -8% retained, pitch +0Hz per channel rule.
