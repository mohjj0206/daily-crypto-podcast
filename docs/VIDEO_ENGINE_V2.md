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
