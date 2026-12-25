# 比特汪系列管線（repo 內）

參數化生產 15–20 分鐘正式集：主持/素材交替全幅、素材約 90%、主持約 10%、
動態素材幕 ≥70%、靜態 ≤30% 且無縮放、同片素材不重複、字幕單行阿拉伯數字、
Credit 左上、右下小圓汪 logo、火焰大字不與字幕共存。
正式集片長 900–1200 秒、Azure YunJhe 1.2 倍速（rate +20%）、訂閱 CTA 2–3 處。
閘門在 `scripts/bitdog_pipeline.py` 的 `validate()` 與成片後檢查，擋下不渲染/不交付。

## 檔案

| 路徑 | 用途 |
|---|---|
| `scripts/bitdog_pipeline.py` | 閘門 + 渲染（validate/render 子命令） |
| `scripts/bitdog_upload.py` | 參數化上傳（預設 unlisted，絕不預設 public） |
| `tests/test_bitdog_gates.py` | 閘門/上傳/播放清單參數化測試（validate.yml 會跑） |
| `.github/workflows/bitdog.yml` | 渲染 + artifact + 上傳 workflow |
| `episodes/bitdog/episode-formal.example.json` | 正式集 episode JSON 範本（不可直接渲染） |
| `assets/bitdog/host_frame.jpg` | 縮圖主持底圖（sample3 截幀，比特汪定裝） |
| `assets/vtuber_speaker_bound_clips/dog_solo_*.mp4` | 主持片段 5 支（excited/deadpan/warn/summarize/analyze） |

主持片段說明：5 支 `dog_solo_*.mp4` 早已在 repo
`assets/vtuber_speaker_bound_clips/`（合計約 13MB），與 sample3 使用的本地檔
git blob sha 逐支相同（analyze 983ad1b、deadpan 7385270、excited aad97b4、
summarize 061fc6f、warn e591716），因此不重複入庫，episode JSON 直接引用
`"host_clip_dir": "assets/vtuber_speaker_bound_clips"`。
形象為 sample3 同款：黃帽 T 比特汪、耳機、金色比特幣耳罩、播音室麥克風。

## 本機用法（只做 validate + 小樣；正式集走 GitHub Actions）

```bash
python3 scripts/bitdog_pipeline.py validate episodes/bitdog/ep01.json
python3 scripts/bitdog_pipeline.py render episodes/bitdog/ep01.json --out out/bitdog --workers 4
python3 -m unittest tests.test_bitdog_gates -v
```

相對路徑以 episode JSON 目錄為基準，找不到再以 repo 根目錄為基準。
素材用 JSON 內 `material.url`，渲染時下載到輸出目錄 `downloads/`，不進 git；
每幕片段須 ≥ 幕長（正式集循環重播閘門擋下，`allow_loop: true` 明示接受除外）。
Azure 金鑰只讀環境變數 `AZURE_SPEECH_KEY`/`AZURE_SPEECH_REGION`
（Actions Secrets 注入），本機無金鑰不索取。逐段 TTS cache 在
`.tts_cache/bitdog`（workflow 以 actions/cache 跨 run 保存），用量寫
`azure_usage.jsonl`（cache 命中不計）。

## GitHub Actions：BitDog Episode Render

`workflow_dispatch` inputs：

| input | 預設 | 說明 |
|---|---|---|
| `episode` | （必填） | episode JSON 路徑（repo 內） |
| `test_mode` | `true` | 只渲染存 artifact，絕不上傳 |
| `azure_in_test_mode` | `false` | test_mode 也注入 Azure 金鑰（省額度預設關；正式集 test 渲染需開） |
| `privacy_status` | `unlisted` | 上傳隱私（unlisted/private/public，絕不預設 public） |
| `title` | 空 | 上傳標題覆寫（空白用 publish.title / episode title） |
| `description_file` | 空 | 說明檔覆寫（空白用 publish.description_file / description） |
| `tags` | 空 | tags 覆寫，逗號分隔（空白用 publish.tags / 預設） |
| `thumbnail_path` | 空 | 縮圖覆寫（空白用渲染產出 thumbnail.jpg） |

流程：閘門 validate（先擋、後花 Azure）→ 渲染（Azure YunJhe 1.2x、cache、
用量帳本）→ 成片閘門 → artifact（mp4/縮圖/check 圖/逐幕證據/用量）→
`test_mode=false` 才上傳（`scripts/bitdog_upload.py`，缺標題/說明/成片/縮圖
或公開文字含內部術語/GitHub/短網址一律擋下），video_id 寫入 step summary
與 `bitdog_upload_result.json` artifact。

上傳一律先 unlisted；公開走既有排程機制（`set_youtube_privacy.yml` 轉 public
並讀回驗證），播放清單公開當天再加（見下）。

## 播放清單

`playlist_create_add.yml` 已參數化：`playlist_title` + `video_id`（既有呼叫相容）、
`playlist_description`（新建清單說明，未給 = 空，不再寫死二創文字）、
`playlist_privacy`（預設 public 維持既有行為）、
`result_commit_path`（未給 = 只存 artifact、不 commit 回 repo；
舊版寫死 commit 到二創 evidence 路徑，需要時由呼叫端指定）。
第 2 集起用既有 `playlist_add.yml`（playlist_id + video_id + position）。

## 已知缺口

- BGM/音效未做（只有可選 loudnorm -14 LUFS）；要加需另定規格與授權來源。
- 字幕時窗為併段比例分配，非逐字對齊。
- 主持片段只有 5 種情緒，正式集主持段會重複使用同一片段（庫存量問題，
  擴庫走主播動畫庫驗收流程）；同片素材不重複閘門只管素材幕。
- 證據清單「宣稱 vs 畫面」人工欄留空：整片逐幕看完/聽完仍須執行者完成，
  程式不宣稱自檢通過；未完成嚴格審查不得公開。
- 正式集素材原始檔量大（約 500MB–1GB），絕不 commit，一律 JSON url 下載。
