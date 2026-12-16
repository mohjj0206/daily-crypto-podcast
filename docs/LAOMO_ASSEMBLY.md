# 老莫段組裝工作流（日報 + 老莫 + 片尾）

Mo 2026-12-16 定版：老莫非常駐，只在劇烈震盪（單日 ≥5%、週 ≥15%、
恐懼貪婪 ≤10 或 ≥90、ETF 流向 ≥5 億美元、爆倉 ≥5 億美元）或爭議
分歧點出場，位置在日報正片結束後、固定片尾前；「下次見」後直接接
片尾。組裝全程程式化在 GitHub Actions 執行，本機只開發與驗收。

## 檔案

- `scripts/build_laomo_segment.py`：JSON（lines / screen_cards / outfit）
  → 老莫段 mp4（1920×1080、30fps、燒錄單行字幕、雙聲道置中、-14 LUFS）。
  片段只取預製庫 `assets/laomo/clips`，同集同衣服 assert 把關；
  滑手機只配電視卡切換句；結尾正視鏡頭；停頓預設 0.35s、上限 0.6s。
  聲音 Azure 男聲 `zh-TW-YunJheNeural`（secrets `AZURE_SPEECH_KEY` /
  `AZURE_SPEECH_REGION`）套變聲鏈 pitch 0.68；Azure 不可用時 gTTS 備援
  並在 log 明示；test mode 預設不用 Azure。記帳字數印在 log 與
  `<out>.report.json`（`azure_chars` / `gtts_chars`）。
- `scripts/assemble_daily_laomo.py`：日報成片（正片+片尾）+ 老莫段 →
  正片（切掉最後 `--outro-duration`，預設 12s）→ 老莫段 → 原片尾，
  段間 0.6s 交叉淡入淡出、無靜態卡；雙聲道、響度補到約 -14 LUFS；
  內嵌字幕軌不映射（單層燒錄字幕）。
- `.github/workflows/daily_laomo_assemble.yml`：組裝 workflow。
- `assets/laomo/sample_laomo_segment.json`：小樣 JSON（驗證用）。
- `tests/test_laomo_assembly.py`：plan 規則單元測試。

## Workflow 用法

Actions → Daily + Laomo Assemble → Run workflow：

- `daily_run_id`：日報 render 的 run id，自動下載其
  `podcast-preview-*` artifact 並挑最大的 mp4（可用 `daily_artifact` /
  `daily_mp4` 指定）。留空則用合成小樣片驗證組裝。
- `laomo_json`：repo 內老莫 JSON 路徑（預設小樣）。
- `outro_duration`：片尾秒數，預設 12。
- `test_mode`（預設 true）：不用 Azure，gTTS 合成。
- `use_azure`（預設 false）：正式組裝才開，用 Azure 男聲並記帳。

產出 artifact `daily-laomo-<run_number>`：最終片、老莫段、兩份
report.json（時長 / LUFS / 聲道 / Azure 字數）與驗收摘要；
step summary 同步顯示。

push 到 workflow / 兩支腳本 / 小樣 JSON / 測試時，自動跑 test mode
煙霧驗證（合成小樣片 + silent TTS，不耗 Azure 額度）。

## 老莫 JSON 格式

```json
{
  "outfit": "grey",
  "pitch": 0.68,
  "lines": [
    {"text": "我是老莫。", "gesture": "explain_left", "card": 0,
     "pause_after": 0.35},
    {"text": "先看幣圈內圈。", "card": 1},
    {"text": "我是老莫，我們下次見。", "card": 1}
  ],
  "screen_cards": [
    {"title": "老莫分析", "kind": "rings", "highlight": 0,
     "lines": [{"text": "原則：不聽喊話", "color": "white"}]},
    {"title": "① 幣圈內圈", "kind": "gauge", "highlight": 0,
     "lines": [{"text": "恐懼指數低檔", "color": "red"}]}
  ]
}
```

- `gesture` 可選：explain_left / open_hands / tap_phone / point_screen /
  nod / palm_up / settle / think_down；未指定時卡片切換句自動 tap_phone、
  其餘交替 explain_left / palm_up；最後一句強制 settle 正視鏡頭。
- `card` 未指定時沿用上一句；`kind` 可選 rings / gauge / bars / half /
  flow / water / trend / check。
- 本機驗證：`python3 scripts/build_laomo_segment.py --input x.json --dry-run`
