# 專案結構盤點與整理執行紀錄

盤點日期：2026-11-29
最新執行進度：已完成空殼／重複備份清理，並將 media_engine.py 從 4,007 行縮減至 363 行，拆出 19 個專責媒體模組；新增模組 import／純函式 unittest 與 CI py_compile 清單。最新整理分支 head 尚無對應 Actions check-run，故不宣稱最新版本測試通過。
盤點分支起點：main @ 85843142d85688117406f06ab9df025651bba6aa；後續已同步 main 的安全修正
本文件目的：記錄可追溯的檔案用途、依賴關係、風險與分階段重整方案。

> 本次只進行低風險、可由 Git 歷史還原的整理。沒有改寫製片入口、研究原稿、素材或狀態資料；有調整 `validate.yml` 與 `special_topic.yml`。只執行 Python 驗證工作流程，沒有執行製片、排程或 YouTube 上傳。

## 1. 專案概況

- 盤點初始 main 時為 87 個 tree 項目；整理分支已新增 media 子模組與測試，最新檔案數以 Git tree 為準。
- Repository GitHub 顯示大小約 21,528 KB。
- 主要入口：`build_and_upload.py`（每日晨報）、`build_minimal_story.py`（Mini Story）、`build_special_topic.py`（目前預設常青教學；保留 MODE=coin_special 舊路徑）、`publish_preview_to_youtube.py`（預覽成片上傳）。
- 已建立 `tests/test_media_modules.py`，以標準庫 unittest 測試音訊、時間軸、字幕、TTS、縮圖、頭像、片尾、教學卡片與 topic-art 模組；`validate.yml` 執行 py_compile、模組 smoke test 與 unittest。完整 TTS／FFmpeg／Playwright 影片端到端測試仍未建立；topic-art 僅測試函式可載入，不呼叫外部 API。

## 2. 入口與主要模組依賴

### 每日晨報

`render.yml` → `build_and_upload.py` → `market_data.py`、`chart_maker.py`、`presentation.py`、`script_writer.py`、`media_engine.py`、`broll_engine.py`、`youtube_uploader.py`、`daily_learner.py`。

### Mini Story

`minimal_story.yml` → `build_minimal_story.py` → `presentation.py`、`script_writer.py`、`market_data.py`、`broll_engine.py`、`media_engine.py`、`youtube_uploader.py`；並直接使用 Pillow、Playwright 與 FFmpeg。

### 常青教學／舊單幣專題

`special_topic.yml` → `build_special_topic.py`。目前預設執行常青教學；只有 `MODE=coin_special` 才執行舊單幣新聞專題。常青教學路徑另外使用 `chart_maker.py`、`media_engine.py`、`script_writer.py`、`youtube_uploader.py`。

### 預覽上傳

`publish_youtube.yml` → 依節目類型下載 `latest-preview-daily`／`latest-preview-story`／`latest-preview-tutorial` Release → `publish_preview_to_youtube.py`（先以 ffprobe 驗證主片與 Shorts 的影音軌及時長）→ `youtube_uploader.py`。

### 共用模組職責（依目前程式碼）

| 模組 | 目前主要職責 | 初步處理 |
|---|---|---|
| `market_data.py` | RSS、新鮮度篩選、報價、K 線、技術指標、鏈上／衍生品、穩定幣、MVRV、DCA | 後續拆成 data 子模組 |
| `media_engine.py` | 主影片、Shorts、頭像、片頭片尾、教學渲染 | 保留相容入口；音訊、時間軸、字幕、TTS、縮圖、頭像、頭像合成、片尾、教學卡片、教學素材、FFmpeg、主題圖示、動態投影片、主片、Shorts、教學短片與教學流程協調器已拆出；目前以相容包裝與少量協調函式為主 |
| `script_writer.py` | 每日腳本、標題與章節、快取、教學稿、對話及內容正規化 | 拆成 daily/tutorial/validation |
| `presentation.py` | 版面、文字格式、幣價與 MVRV 格式、旁白對應投影片、B-roll 查詢 | 保留為共用 presentation 層，再視需要拆分 |
| `broll_engine.py` | Pixabay 搜尋、素材下載、語意篩選、快取與素材清單 | 保留獨立 media 子模組 |
| `chart_maker.py` | 技術圖、DCA 圖、通用圖與教學圖 | 保留獨立 charts 模組 |
| `daily_learner.py` | 歷史標題比對、學習資料、播報品質稽核、每日紀錄 | 保留獨立 learning 模組 |
| `youtube_uploader.py` | 統一影片上傳、Metadata／狀態驗證、縮圖、播放清單、留言及 Shorts 共用服務 | 保留唯一 YouTube Publishing Service；各節目入口只負責組裝內容與呼叫服務 |

## 3. 大型程式優先拆分順序

以下行數以整理分支目前檔案為準（非 main 舊版行數）：

| 檔案 | 行數 | 建議拆分 |
|---|---:|---|
| `media_engine.py` | 363（19 個媒體模組抽離後，另移除 6 個未使用 imports） | compatibility wrappers、教學流程協調與少量共用 helper |
| `build_minimal_story.py` | 2,160 | story_source、story_script、story_visuals、story_render、story_publish |
| `market_data.py` | 2,273 | news、quotes、technical、onchain、mvrv、dca |
| `build_special_topic.py` | 1,775 | legacy_coin_topic 與 evergreen_tutorial pipeline |
| `script_writer.py` | 1,731 | daily_script、tutorial_script、metadata、script_validation |

拆分原則：入口檔案保留原名稱與 CLI／Workflow 呼叫方式，內部逐步轉交新模組；每批拆分後都要驗證 import、輸出檔名、環境變數與時間軸，不以硬性行數作為唯一拆分依據。

## 4. 資料與素材依賴（不得誤刪）

### 研究原稿

- `CHATGPT.TXT`：Mini Story 深度研究主要輸入，必須保留，禁止製作後自動清空或重置。
- `CHATGPT_BTC_01`、`CHATGPT_SOL.TXT`：目前未找到 Python 直接讀取，但視為人工研究素材，保留並規劃移至 research/ 前先確認使用習慣。
- `backups/` 內的研究稿版本：保留作為可追溯歷史，不因未被 Python import 而刪除。

### 狀態資料

- `dca_portfolio.json`：`index.html` 與行情／DCA 程式會使用，保留。
- `evergreen_progress.json`、`knowledge_base/evergreen_curriculum.json`：教學課程進度，保留。
- `knowledge_base/*.json`：節目格式、主持人口頭禪、詞彙與來源設定，保留。
- `history_db/*.json`：每日選題與學習歷史，保留。
- `cache_last_script.json`、`cache_last_tutorial_script.json`、`learning_insights.json`：由程式讀寫，雖列於 .gitignore，仍屬執行狀態資料，不應當成無用檔案清除。

### 影片／音訊素材

- `cat_single.png`、`dog_single.png`、`dog_single.png.png`：頭像來源；後者仍在頭像備援候選清單中，不能刪除。
- `cat_vtober.mp4`、`dor_vtober.mp4`：角色說話動畫，程式會檢查並使用。
- `avatar.png`：通用頭像／備援來源，保留。
- `assets/audio/bgm_ambient.wav`、`assets/audio/sfx_transition.wav`：音訊引擎使用；缺少時雖可產生替代音，但現有素材應保留。
- 根目錄 `info.mp3`、`info.mp4`、`outro.mp3`：片頭／片尾路徑會使用，保留。
- `dog.gif`：本次在 12 個 Python 檔、5 個 Workflow 與 README 的字面引用檢查中未找到引用；仍可能是人工素材，列為「待確認」，不刪除。

## 5. 本次低風險清理

- 移除根目錄 `moneyPrinterTurbo`：檔案內容只有一個換行字元，沒有程式或 Workflow 引用，判定為空殼檔。
- 備份去重：三份 173 bytes 的備份經 Git Blob SHA 確認內容完全相同，保留 `backups/CHATGPT.TXT.before-btc-3m-outlook-20261128.bak`，移除另外兩份重複副本：
  - `backups/CHATGPT.TXT.before-video-pipeline-optimization-20261128.bak`
  - `backups/chatgpt/CHATGPT.TXT.46197924921.1.bak`
- Git commit 歷史仍保留被移除檔案的原始版本，可由歷史 commit 還原。
- 其餘備份均未刪除；即使檔案內容相近，也尚未確認是否代表不同時間點的重要狀態。

## 6. 發現的結構與維護風險

1. `media_engine.py` 已從 4,007 行降至 363 行；目前主要保留舊介面包裝，下一步應檢查各新模組間是否仍有重複責任，而非繼續為了行數切檔。
2. `build_minimal_story.py` 同時處理素材讀取、腳本生成、簡報 HTML、音訊、字幕、FFmpeg、縮圖、Metadata 與上傳。
3. `market_data.py` 混合 RSS、報價、技術指標、鏈上、衍生品、MVRV 與 DCA。
4. `script_writer.py` 混合每日晨報與教學腳本流程。
5. 三個製片 Workflow 重複安裝相同 Python 套件；建議建立共用 `requirements.txt`，但應先確認各入口完整依賴與版本，再一次改 Workflow。
6. `validate.yml` 已納入 `publish_preview_to_youtube.py` 與三個 media 子模組，並執行 unittest；仍需擴充真實輸入樣本與影片端到端驗證。
7. README 的單幣專題說明與目前 `special_topic.yml` 的常青教學輸入介面不一致，應依實際程式更新。
8. `special_topic.yml` 原本的 `git checkout -- .` 與 `git clean -fd` 已在整理分支移除，改為只提交教學進度檔案並檢查其他追蹤檔案變更；未合併 main。
9. 多個檔案存在重複 import（例如 `build_special_topic.py` 的 youtube_uploader、`script_writer.py` 的 daily_learner）；可在模組拆分階段一併清理，但需保留 import 順序與副作用行為。

## 7. 已完成的第一個模組拆分

- 新增 `media/__init__.py` 與 `media/audio.py`。
- 將原本 `media_engine.py` 中約 100 行的 WAV 音效生成、背景音素材檢查與語音混音函式原封不動搬到 `media/audio.py`。
- `media_engine.py` 透過 `from media.audio import ...` 重新匯入原函式名稱，保留現有呼叫介面；`build_minimal_story.py` 仍可使用 `media_engine.mix_voice_with_bed()`。
- 搬移前後函式區塊逐字比對一致；`media_engine.py` 從 4,007 行降至 3,905 行。
- `validate.yml` 已加入 `publish_preview_to_youtube.py` 與 `media/audio.py` 語法檢查，並加入音訊模組匯入／取樣 smoke test。
- GitHub Actions run `46214235582`：`Python Syntax Validation` 成功。這只驗證語法與音訊模組載入／取樣，不代表已實際渲染影片或測試 FFmpeg 混音。

## 8. 第二個模組拆分與測試基線

- 新增 `media/timeline.py`，集中處理對話解析、投影片錨點、頁面時長與逐句 reveal 時間。
- 原本 `media_engine.extract_dialogues_and_slide_anchors()` 仍保留相容包裝，並繼續套用 `script_writer.normalize_long_term_terms()`；其餘時間函式由 `media_engine.py` 重新匯入。
- 新增 `tests/test_media_modules.py`，使用 Python 標準庫 unittest 測試音訊 sample 產生、對話錨點、投影片時長與 reveal 時間。
- `validate.yml` 已執行 py_compile、音訊模組 smoke test 與 unittest。
- GitHub Actions run `46214485678`：成功。此驗證不包含完整 TTS、Playwright、FFmpeg 或影片輸出測試。
- `media_engine.py` 從原始 4,007 行降至 3,764 行；目前已將兩個相對獨立的共用功能模組化，但渲染核心仍未拆分。

## 9. 第三個模組拆分與 Workflow 安全修正

- 新增 `media/subtitles.py`，集中 ASS 時間格式、Shorts 字寬與斷句、文字換行、重點數字標記、reveal 時間分配。
- `media_engine.py` 重新匯入原函式與常數，保留原呼叫介面；原本字幕函式區塊整段搬移，沒有改變演算法。
- `tests/test_media_modules.py` 增加字幕時間格式、中文字寬、Shorts 斷句、數字標記與 reveal 時間測試。
- `validate.yml` 將 `media/subtitles.py` 加入語法檢查，並執行 unittest；GitHub Actions run `46214865214` 成功。
- `media_engine.py` 在後續階段已降至 3,032 行，另拆出 thumbnails、avatars、branding、tutorial_cards、tutorial_render、topic_art；詳見第 10～18 節。
- 修正 `special_topic.yml`：移除廣泛的 `git checkout -- .` 與 `git clean -fd`，改為檢查是否仍有未提交的 tracked file 變更；若有則停止回寫，避免清除其他修改。保留原本只提交教學進度檔案的行為。

## 10. 第四個模組拆分：TTS 與片尾音訊

- 新增 `media/tts.py`，集中 Google Cloud TTS SSML 包裝、長口播分段、雙主持人語音合成、聲音不可用時的 fallback，以及片尾音訊產生。
- `media_engine.py` 保留 `synth_audio_segment()`、`create_outro_audio()`、`_split_tts_text()` 等相容介面；TTS 模組透過 callback 接收既有文字正規化、字幕顯示與發音轉換函式，避免模組循環引用。
- 單幣專題、Daily、Mini Story 與 Evergreen Tutorial 共用台灣華語 WaveNet B（男）／A（女）及 Google 原生 1.2 倍語速；正式節目使用情緒感知 SSML，保留音高、停頓與強調變化，不以情緒標籤覆蓋整體語速。
- 新增超長 SSML 分段測試，確認每段 UTF-8 SSML 不超過 4,500 bytes。
- `validate.yml` 已納入 `media/tts.py` 語法檢查及上述 unittest；尚待新 Draft PR 觸發 CI，通過後才算完成驗證。
- `media_engine.py` 後續已降至 3,034 行；此模組拆分尚未呼叫 Google TTS API，也未進行 FFmpeg 片尾音訊或影片實際渲染測試。

## 11. 第五個模組拆分：縮圖排版

- 新增 `media/thumbnails.py`，集中主影片縮圖標題斷行、CJK hook 長度調整、每日市場訊號縮圖 hook 與衝擊式縮圖繪製。
- `media_engine.py` 保留既有 helper 名稱及包裝函式；字型路徑透過 callback 傳入，避免新模組依賴媒體引擎。
- Pillow 改為只在實際繪製縮圖時延遲匯入，純文字 helper 測試不依賴影像套件。
- 新增縮圖 hook 單元測試，並納入 CI 語法檢查。
- 此次只移動既有邏輯，沒有更改縮圖設計或輸出規則；仍需以實際產出縮圖做視覺驗收。

## 12. 第六個模組拆分：主持人頭像

- 新增 `media/avatars.py`，集中雙主持人圖片載入、影片首幀 fallback、裁切與說話／聆聽狀態素材輸出。
- `media_engine.py` 保留原 `create_speaker_avatars()` 入口，避免其他製片程式呼叫方式改變。
- Pillow 延遲至實際產生頭像時匯入，模組本身可在沒有影像套件時被 import；新增 CI 語法檢查與 import smoke test。
- 未刪除任何頭像來源圖片或影片；`cat_single.png`、`dog_single.png` 等仍保留。

## 13. 第七個模組拆分：片尾畫面

- 新增 `media/branding.py`，集中片尾靜態畫面繪製與片尾影片輸出。
- `media_engine.py` 保留 `create_outro_frame()`、`create_outro_video()` 相容入口，並注入既有尺寸、FPS、CRF、字型與文字換行函式。
- Pillow 僅在繪製片尾畫面時載入；FFmpeg 只會在明確呼叫片尾輸出函式時執行。
- 新增模組 import／函式暴露 smoke test，CI 納入語法檢查。尚未實際產生片尾圖或影片。

## 14. 第八個模組拆分：教學卡片 HTML

- 新增 `media/tutorial_cards.py`，集中教學卡片 HTML 生成、迷思／真相／步驟／圖表版型，以及 B-roll 背景影片的 data URI 嵌入。
- `media_engine.py` 保留 `_tutorial_card_html()` 名稱作相容入口；HTML 內容與既有版型不改寫。
- 新增文字 HTML escaping 單元測試，確認標題、內容中的特殊字元不會被當成 HTML 標籤執行。
- CI 納入新模組語法檢查及 unittest。

## 15. 第九個模組拆分：教學卡片錄製

- 新增 `media/tutorial_render.py`，集中 Playwright 卡片錄影、B-roll 播放等待與 FFmpeg 輸出。
- `media_engine.py` 保留 `_record_tutorial_card()` 相容入口，並將既有尺寸、FPS、CRF 與 HTML builder 注入新模組。
- 移除原錄製函式內未使用的 `tpad` 空字串變數，FFmpeg filter 的實際輸出不變。
- 新增 renderer import smoke test，CI 納入新模組語法檢查；尚未實際啟動 Playwright 或 FFmpeg。

## 16. 第十個模組拆分：主題圖示生成

- 新增 `media/topic_art.py`，集中 Gemini 圖像生成、CoinGecko 官方圖示 fallback 與本地幣種徽章繪製。
- `media_engine.py` 保留 `generate_topic_icon()` 相容入口，注入既有 `script_writer` 與字型路徑函式。
- 圖像 API 與 CoinGecko 網路請求僅在實際呼叫函式時執行；模組 import 不會發出網路請求。
- 新增函式暴露 smoke test，CI 納入新模組語法檢查；尚未呼叫圖像 API或產生主題圖示。

## 17. 第十一個模組拆分：動態投影片 renderer

- 新增 `media/slide_renderer.py`，搬出原本約 1,128 行的動態投影片 HTML 組裝、揭示動畫時間軸、Playwright 錄影與 FFmpeg 輸出。
- `media_engine.py` 保留 `render_animated_slide()` 相容入口，將 `script_writer`、`presentation`、畫面尺寸、FPS、CRF、數字標示與 reveal 時間函式以明確參數注入，避免新模組依賴整個媒體引擎。
- 搬移後檢查新模組不再引用 `MAIN_*`、`VIDEO_*` 全域常數或舊 `_resolve_reveal_timestamps` 名稱。
- 新增 import smoke test 並納入 CI 語法檢查；尚未啟動 Playwright、FFmpeg 或實際投影片輸出。
- `media_engine.py` 由 3,034 行降至 1,911 行，減少 1,123 行。

## 18. 第十二個模組拆分：Shorts renderer

- 新增 `media/short_renderer.py`，集中 9:16 Shorts 腳本整理、雙主持人 TTS 排程、字幕切分與 ASS 產生、Pixabay 直式 B-roll、HTML 畫面、Playwright 錄影及 FFmpeg 音畫合成。
- `media_engine.py` 保留 `render_short_video(sdata, mdata, config)` 相容入口，透過明確參數注入 script_writer、presentation、broll_engine、TTS／字幕 helper、畫面尺寸與編碼設定。
- 新模組內部延遲匯入 OpenCC、Pillow、Playwright；單純 import 不會啟動瀏覽器、呼叫 API 或執行 FFmpeg。
- 新增 renderer import smoke test，CI 加入語法檢查與 import 驗證；尚未實際生成 Shorts。
- `media_engine.py` 由 1,911 行降至 1,468 行，減少 443 行。

## 19. 第十三個模組拆分：主影片 renderer

- 新增 `media/main_renderer.py`，集中每日主片的旁白合成、片頭片尾、字幕與投影片時間軸、B-roll／圖卡渲染、主持人動畫合成、縮圖與影片描述組裝。
- `media_engine.py` 保留 `render_main_video(sdata, mdata, dca_data, chart_paths, config)` 相容入口，將既有服務、媒體 helper、畫面尺寸與編碼參數透過 dependencies 字典注入。
- 新模組僅在函式執行時使用注入的影像、TTS、Playwright 與 FFmpeg 依賴；import 本身不製作影片。
- 新增 main renderer import smoke test，CI 加入語法檢查；尚未實際產生主影片或呼叫 TTS／FFmpeg。
- `media_engine.py` 由 1,468 行降至 759 行，減少 709 行。

## 20. 第十四個模組拆分：常青教學流程

- 新增 `media/tutorial_episode.py`，抽出常青教學長片的流程協調：課程卡片與逐句語音展開、音訊時間線、教學卡片錄製、字幕／主持人合成、教學 Shorts 與縮圖輸出。
- `media_engine.py` 保留 `render_tutorial_episode()` 相容入口，透過 dependencies 注入原有的 TTS、B-roll、Playwright、FFmpeg 與卡片 helper；既有檔名與輸出路徑不變。
- 新模組 import 不會啟動 Playwright 或執行 FFmpeg；實際渲染仍待端到端驗收。
- 新增 import smoke test，CI 加入語法檢查。
- `media_engine.py` 由 757 行降至 677 行，減少 80 行。

## 21. 第十五至第十九個模組拆分：教學支援功能

- 新增 `media/avatar_compositor.py`：教學長片角色頭像與音軌 FFmpeg 合成。
- 新增 `media/tutorial_short.py`：常青教學短影音的口播、字幕、B-roll、頭像與直式成片。
- 新增 `media/tutorial_assets.py`：教學片頭／片尾素材準備。
- 新增 `media/broadcast_subtitles.py`：教學與廣播口播 ASS 字幕輸出。
- 新增 `media/ffmpeg_utils.py`：FFmpeg concat demuxer 共用工具。
- `media/thumbnails.py` 同時承接教學縮圖 helper，避免再建立只放一個小函式的檔案。
- `media_engine.py` 保留既有 helper 名稱作相容入口；新模組均透過參數注入相依函式與設定。
- 新增 import smoke test，CI 納入語法檢查；尚未實際執行教學短片、FFmpeg、Playwright 或頭像合成。
- `media_engine.py` 從 677 行降至 363 行。

## 22. 建議執行階段

### Phase 1 — 盤點與依賴基線（已部分完成）
- 已建立逐檔用途清冊與主要入口依賴圖。
- 已補上 Python 語法檢查、音訊 smoke test 與 media 模組 unittest。
- 待補：全專案動態檔案路徑盤點、各 Workflow 的環境變數／產物／回寫路徑矩陣。

### Phase 2 — 安全清理與目錄整理（安全清理已完成第一批，目錄搬移待執行）
- 已移除一個空殼檔案與兩份完全重複備份；其他待確認素材均保留。
- 只移除已證實空殼或完全重複的檔案。
- 備份與研究稿以 archive/research 分類；搬移前先修改所有讀取路徑並測試。
- 暫時不搬動影片素材與狀態 JSON，避免 CI 相對路徑失效。

### Phase 3 — 共用模組拆分（media_engine 第一批已完成）
- 已從 media_engine 拆出 audio、timeline、subtitles、tts、thumbnails、avatars、branding、tutorial_cards、tutorial_render、topic_art；已拆大型 slide、Shorts 與 main renderer；已抽出常青教學流程協調；下一步檢查 media_engine 剩餘相容 helper，再拆 market_data、script_writer。
- 以相容入口維持現有 Workflow 指令。
- 每一批拆分獨立 commit，並跑語法與功能測試。

### Phase 4 — Pipeline 與設定統一
- 拆分 Mini Story 與 Evergreen pipeline。
- 建立 requirements.txt，Workflow 改為統一安裝。
- 已修正 `special_topic.yml` 的廣泛清理指令；README 與依賴清單仍待後續整理。
- 更新 README 與驗證工作流程。

### Phase 5 — 完整驗收
- 每個入口執行語法與 import 測試。
- 驗證研究稿保留、狀態資料讀寫、素材路徑、字幕與音訊時間軸。
- 分別產生主影片、Mini Story、教學片與 Shorts 預覽。
- 最後由使用者明確確認後，才執行正式 YouTube 上傳驗收。

## 23. 執行限制

- 不在整理過程中觸發每日排程、製片 Workflow 或 YouTube 上傳。
- 不清空、覆寫或自動重置 `CHATGPT.TXT`。
- 不刪除研究原稿、DCA、課程進度、history_db、頭像或音訊素材。
- 所有結構性修改先在整理分支進行；通過檢查後以 Pull Request 提供審核，不直接強推 main。


## 24. 第二十至第二十二個模組拆分：市場資料與腳本文字處理

- 新增 `data/news.py`：RSS 新聞擷取、時效篩選、新聞分類與全文擷取；`market_data.py` 保留明確匯入的相容入口。
- 新增 `data/indicators.py`：SMA、RSI、技術指標序列、近 90 日市場結構與 RSI 超賣事件計算；原 `market_data` 函式名稱繼續可用。
- 新增 `scripts/text.py`：資料缺漏句清理、旁白系統錯誤洩漏清除、新聞摘要拆分、投影片標題清理、長期持有術語正規化與來源雜訊清理；`script_writer.py` 保留原函式相容匯入。
- `market_data.py` 目前約 1,826 行（原始盤點約 2,273 行）；`script_writer.py` 目前約 1,619 行（原始盤點約 1,731 行）。
- 新增 `tests/test_data_modules.py` 與 `tests/test_script_text.py`，涵蓋新聞時效、新聞分類、RSI／SMA、超賣事件與文字正規化。
- `validate.yml` 已加入新模組 py_compile 與 unittest。
- 最新整理分支 head：`9f02e4135332c263fa6f1175d0709498a08f6fd1`。GitHub workflow-run/status 查詢尚未回傳對應 CI 結果，故不能宣稱測試通過。
- PR #3 仍開啟、尚未合併；GitHub 回報目前不可直接合併，整理分支仍落後 `main` 1 個提交。需先釐清差異與衝突。
- `CHATGPT.TXT` 整理分支與 `main` 的 Blob SHA 相同，確認本階段沒有更動研究原稿。
- 本階段未執行製片、TTS、Playwright、FFmpeg 或 YouTube 上傳。

### 後續拆分原則

- `market_data.py` 剩餘 DCA、鏈上與行情抓取功能相互依賴較多，下一步先畫出函式依賴與資料流，再以依賴注入方式拆分；禁止建立循環匯入。
- `script_writer.py` 剩餘 Gemini／OpenRouter 呼叫、快取、編輯企劃、新聞錨點與長短稿組裝，應按職責拆分，保留舊入口與函式簽名。
- 不以行數作為唯一拆分目標；必須先補可重現的純函式測試，再拆 API／快取等副作用功能。


## 25. 專案瘦身與維護規範補強

- 全專案 119 個 tree entries 完整盤點；12 支主要 Python、4 個 production workflows 與 README 均未引用 `dog.gif`，已從整理分支刪除，約減少 660 KB。
- 新增 `requirements.txt` 與 `requirements-youtube.txt`，每日、Mini Story、專題與獨立發布流程改用共用依賴清單，避免多份 pip install 清單逐漸分歧。
- `validate.yml` 現在安裝測試依賴，並將 `data/**`、`scripts/**`、`requirements*.txt` 納入 PR 觸發路徑，避免新模組單獨變更時漏掉驗證。
- 更新 Cursor 與 Gemini 專案規範，移除自動推送 main、廣泛清除工作目錄等高風險指示；改為分支作業、測試先行、保護研究稿與禁止未授權正式上傳。
- 重寫 README，移除已過時的固定投影片數量、固定畫面配置與錯誤的 DCA 幣別等歷史說明，改為目前入口、目錄、依賴與驗證方式。
- `CHATGPT.TXT`、其他研究稿、DCA、history_db、教學進度、角色與音訊素材、備份均未刪除或搬移。
- 本階段仍未執行正式製片、TTS、FFmpeg、Playwright 錄製或 YouTube 上傳；CI 尚待 GitHub 回報。


## 26. 第二十三個模組拆分：DCA 帳本

- 新增 `data/dca.py`，集中每月 25 日排程、DCA 帳本更新、歷史價格與匯率計算、美元績效視圖及快照讀取。
- 網路資料函式以參數注入，避免 `data.dca` 反向匯入 `market_data` 造成循環依賴。
- `market_data.update_dca_portfolio()` 保留原函式簽名，作為相容 wrapper；既有呼叫端無需修改。
- `market_data.py` 從約 1,826 行降至約 1,591 行。
- 新增 DCA 排程、匯率日期選擇與美元績效計算測試，並將 `data/dca.py` 加入 CI 編譯及匯入檢查。
- 此次只移動程式碼，沒有執行 DCA 帳本更新，也沒有寫入或重置 `dca_portfolio.json`。
- CI 結果尚待 GitHub Actions 回報。


## 27. 第二十四個模組拆分：鏈上與衍生品資料

- 新增 `data/onchain.py`，集中 OKX／Bybit 多空比、OKX 現貨成交量、Blockchain.com 鏈上活動、穩定幣總市值與市場結構／超賣報告格式化。
- 模組直接依賴 `data.news.fetch_json` 與 `presentation`，沒有反向匯入 `market_data`，避免循環依賴。
- `market_data.py` 保留原函式名稱的明確相容匯入；既有流程仍可使用原 API。
- `market_data.py` 從約 1,591 行降至約 1,148 行。
- 新增鏈上／超賣與穩定幣報告純函式測試，CI 加入編譯與 import smoke test。
- 本階段沒有呼叫 OKX、Bybit、Blockchain.com 或 DefiLlama API，也沒有執行製片。


## 28. 第二十五個模組拆分：MVRV Z-Score

- 新增 `data/mvrv.py`，集中 CoinMetrics 與 MacroMicro MVRV Z-Score 資料取得、計算、時效驗證、來源標記與 48 小時快取。
- 只接受明確標記為 Z-Score 的資料；不將 MVRV Ratio 或價格回撤代理值冒充 Z-Score。
- `market_data.fetch_btc_mvrv()` 與 `fetch_mvrv()` 透過相容匯入維持既有介面。
- 模組直接依賴 `data.news` 的 HTTP helper，沒有反向匯入 `market_data`。
- `market_data.py` 從約 703 行進一步降至約 480 行。
- 新增 CI 編譯與匯入檢查；未呼叫外部 API，未改寫 MVRV 快取。


## 29. 第二十六個模組拆分：自訂研究來源

- 新增 `data/custom_sources.py`，集中讀取 `knowledge_base/custom_sources.json`、RSS 時效與主題篩選、網頁正文摘錄及來源錯誤處理。
- 使用 `data.news` 的 HTTP、新聞分類與發布時間工具；沒有反向匯入 `market_data`。
- `market_data.fetch_custom_sources()` 保留相容入口。
- `market_data.py` 從約 493 行降至約 400 行。
- 新增 CI 語法與 import smoke test；沒有實際連線使用者設定的來源。


## 30. 第二十七個模組拆分：AI 生成供應商

- 新增 `scripts/ai_provider.py`，集中 Gemini 與 OpenRouter API 呼叫、模型候選清單、錯誤切換與暫時性錯誤重試。
- `script_writer.py` 改為明確匯入 AI provider 函式，保留既有 `call_gemini()`、`reuse_script_enabled()`、模型清單等名稱供舊呼叫端使用。
- `script_writer.py` 從 1,619 行降至 1,435 行；新模組約 204 行。
- 新增不連外的測試，驗證模型清單與 REUSE_SCRIPT 環境旗標；CI 加入語法編譯及 import smoke test。
- 本階段沒有呼叫 Gemini 或 OpenRouter，也沒有消耗任何 AI API 額度。


## 31. 腳本產生器移除失效的舊邏輯

- 全專案檢查 `script_writer.py` 的函式定義與主要呼叫端後，移除 9 個沒有任何呼叫點的舊 helper，包含舊版固定投影片 slot 清單、舊新聞標記解析／排序管線、已停用的長度 gate。
- 舊新聞排序管線只會呼叫彼此，主流程及其他模組均沒有使用；固定 slot helper 也與目前不再強制固定分鏡的製作原則衝突。
- 一併移除只供舊新聞排序使用的 `itertools.permutations` import。
- `script_writer.py` 從 1,435 行降至 1,241 行，減少 194 行；保留現行主腳本與教學稿生成流程、快取及 AI provider 相容入口。
- 修改後待 CI 執行語法、匯入與單元測試；未執行任何 AI API。


## 31. 第二十八個模組拆分：常青教學稿正規化

- 新增 `scripts/tutorial.py`，抽出教學稿 JSON 解析、雙主持人台詞解析、段落字數、圖卡正規化、fallback 與快取讀取。
- 模組依賴 `presentation`、`scripts.text` 與 `scripts.ai_provider`，沒有反向匯入 `script_writer`。
- `script_writer.py` 保留原 helper 名稱與 `TUTORIAL_CACHE_PATH` 相容匯入，教學生成主流程仍由既有入口負責。
- 新增教學 helper 單元測試，CI 納入編譯及 import smoke test。
- 沒有呼叫 Gemini、讀寫教學快取或製作教學影片。


## 32. 移除確認無呼叫點的舊程式

- `build_minimal_story.py` 移除已被 `media.avatars.create_speaker_avatars()` 取代的舊頭像裁切 helper。
- `broll_engine.py` 移除沒有任何呼叫點的泛用英文備援關鍵字池、輪替 helper 與狀態；避免主題素材查無結果時回退成與旁白無關的通用影片。現在無相關素材時應由既有流程退回動態簡報背景。
- `presentation.py` 移除未被任何主流程呼叫的舊 MVRV Ratio／Z-Score 區間分類與市場區域修正程式。實際 MVRV Z-Score 資料取得與驗證仍由 `data/mvrv.py` 負責。
- `script_writer.py` 移除舊固定投影片 slot、舊新聞標記解析排序及失效長度 gate；沒有刪除現行生成流程。
- `build_special_topic.py` 移除沒有呼叫點的舊條件抽取與預設條件函式。
- 以上以全專案根目錄 Python、媒體模組與測試的靜態引用掃描為依據；未將動態資產路徑誤判為未使用素材。研究稿、帳本、歷史資料、頭像、VTuber 影片、音樂與備份均保留。


## 32. Mini Story 共用服務去重

- `build_minimal_story.fetch_opening_prices()` 不再自行呼叫 CoinGecko simple-price API，改用 `market_data.fetch_coingecko_quotes()` 與 `fetch_market_quote()`，共用即時性驗證與 Yahoo 備援。
- 移除 Mini Story 對 `urllib.request` 的直接依賴。
- `media/ffmpeg_utils.py` 新增共用 `escape_filter_path()` 與 `ensure_nonempty_file()`；Mini Story 保留原 helper 名稱作相容 wrapper。
- Mini Story 的音訊 concat 改呼叫 `media.ffmpeg_utils.concat_media()`，不再複製 FFmpeg concat 命令。
- 新增 FFmpeg 路徑跳脫與輸入檔案驗證測試。
- 沒有啟動 Playwright、FFmpeg、TTS 或外部行情 API。


## 27. 清除確認未使用的依賴引用

- `script_writer.py` 的 `OpenCC` 匯入在整個檔案中只有匯入本身，沒有任何使用點；已移除這個無效匯入。
- 專案目前由 `presentation.py` 統一處理繁簡與 TTS 文字正規化，`script_writer.py` 不需要自行初始化 OpenCC。
- 本次沒有刪除 `opencc-python-reimplemented` 依賴，因為 `presentation.py` 等其他模組仍需要它。


## 33. 第二十八個模組拆分：YouTube Metadata

- 新增 `scripts/youtube_metadata.py`，將標題、說明欄看點及章節時間軸從每日腳本組裝器拆出。
- `script_writer.py` 保留三個原函式名稱的相容匯入，既有 `generate_script()` 不需改變呼叫方式。
- 新增離線測試，驗證標題備援、看點與逐字稿 slide anchor 的章節時間。
- CI 加入新模組 py_compile 與 import smoke test。
- 沒有呼叫 Gemini，也沒有觸發 YouTube 發布。


## 33. 第二十九個模組拆分：節目編輯企劃

- 新增 `scripts/editorial.py`，集中節目切入角度、近期主題避重、主持人口頭禪抽樣、節目形式輪替、動態標題與開場鉤子、DCA 損益旁白指引。
- `script_writer.py` 改為明確匯入編輯企劃 helper，保留原函式與常數名稱的相容介面。
- 模組依賴 `presentation` 與 `scripts.text`，沒有反向匯入 `script_writer`。
- 新增動態主軸、標題 fallback、DCA 損益語氣及開場清理測試。
- 沒有寫入 recent_topics_log、learning_insights 或呼叫 AI API。


## 34. 第二十九個模組拆分：Mini Story 研究素材解析

- 新增 `scripts/story_research.py`，集中研究稿主要章節辨識、章節主題詞抽取、實質口播覆蓋驗證、依原稿長度決定口播篇幅、指定章節原文擷取及 JSON 解析。
- `build_minimal_story.py` 保留原函式名稱的相容匯入，現有深度稿生成流程與 `CHATGPT.TXT` 讀取方式不變。
- 新增離線單元測試，涵蓋 Markdown 章節、來源區段停止條件、實際口播覆蓋、動態篇幅及 JSON 格式。
- CI 加入模組編譯與 import smoke test；沒有讀寫或重置任何研究原稿。

## 24. 單幣專題純資料邏輯拆分（2026-11-29）

- 新增 `data/special_topic.py`，集中舊單幣專題的幣種設定、RSS 時間戳、幣種別名比對、文章相關度分數、新聞去重、SMA 與 RSI 純函式。
- `build_special_topic.py` 改為匯入上述函式，保留既有函式呼叫名稱與單幣專題執行流程；本輪未改動常青教學、TTS、FFmpeg、Playwright 或 YouTube 發布邏輯。
- `tests/test_data_modules.py` 新增純函式測試，並移除原有重複的技術指標 import。
- `validate.yml` 增加新模組語法檢查、import smoke test，以及 `build_special_topic` 入口載入檢查。
- 本輪未執行任何正式製片或上傳；GitHub 目前尚未回報這批最新提交的 Actions check-run，因此測試狀態仍標示為待 CI 驗證。
- 新模組不讀寫 DCA 帳本、研究稿、教學進度或其他執行狀態檔案。

## 25. Mini Story 旁白揭示時間共用化（2026-11-29）

- 將 `build_minimal_story.py` 的純函式 `distribute_reveal` 移入 `media/timeline.py`，集中管理 TTS 句長與文字長度對應的揭示時間。
- 原入口保留同名相容 wrapper，既有呼叫點不需修改；缺少逐句 TTS 資料時仍沿用原本平均分配備援。
- `tests/test_media_modules.py` 增加逐句時間、平均備援、空項目與零時長測試。
- `validate.yml` 增加 Mini Story 入口 import smoke test，避免新模組雖可編譯但入口匯入失敗。
- 這是純時間計算拆分，沒有改動影片素材、字幕樣式、TTS 生成、FFmpeg、Playwright 或上傳流程；最新提交仍待 GitHub Actions 實際驗證。


## 35. Mini Story JSON Schema 模組驗證

- 確認 `scripts/story_schema.py` 已集中 Mini Story 主播文字清理、KPI／圖表欄位驗證、逐頁 JSON 正規化與 fallback；`build_minimal_story.py` 保留原函式相容匯入。
- 新增 `tests/test_story_schema.py`，測試錯誤主播名稱清理、模板標籤隱藏、KPI 來源要求、圖表最低數值點數、空白頁剔除與 fallback。
- `validate.yml` 加入 story_schema 編譯與 import smoke test。
- 本階段只測試純函式，沒有讀寫 `CHATGPT.TXT`、呼叫 Gemini 或執行製片。


## 36. Mini Story 結構模組化與專案盤點更新

- 新增 `scripts/story_schema.py`，集中 Mini Story 的主播名稱清理、KPI／圖表來源驗證、投影片文字長度限制、故事 JSON 正規化與 fallback。
- `build_minimal_story.py` 保留原函式與設定常數的相容匯入；原始口播長度目標、每頁行數上限、每行字數上限及 CHATGPT 檔名設定均維持原值。
- 新增離線測試驗證故事結構、來源欄位、圖表、主播名稱及保底內容；測試亦會載入 Mini Story 入口，檢查設定常數沒有因模組拆分遺失。
- `FILE_INVENTORY.md` 已更新最新資料／腳本模組與測試清單，修正主要檔案行數，並記錄不再適用的 IDE 設定已改正。
- 最新整理分支包含 138 個 tree entries；新增檔案多為職責拆分與測試，沒有因此增加正式製片 Workflow。
- GitHub Actions 最新可查到的成功紀錄仍停留在較早提交；本輪新增程式尚無對應 check-run，因此不能宣稱最新版本測試通過。
- 沒有觸發每日製片、Mini Story 製片、常青教學、TTS、Playwright 錄製、FFmpeg 或 YouTube 上傳。
- `CHATGPT.TXT`、其他研究稿、DCA 帳本、history_db、教學進度、角色圖片／影片、音樂、音效與歷史備份均保留。

## 26. 動態投影片錄製與輸出拆分（2026-11-29）

- 新增 `media/slide_capture.py`，集中 Playwright context/page 建立、B-roll 解碼與播放確認、錄影時間量測、poster/tail 片段組合及 FFmpeg 輸出。
- `media/slide_renderer.py` 保留投影片 HTML、版面計算、重點揭示動畫及素材組裝，錄製與輸出改呼叫 `capture_slide_video`。
- 原本錄影前導 0.75 秒、尾段緩衝、時間軸 offset、B-roll 播放確認及 FFmpeg filter graph 均沿用原邏輯；本次只移動責任邊界。
- 新模組明確匯入 `time`。原投影片模組使用 `time.monotonic()` 卻未明確匯入 `time`，拆分後一併補正，避免錄製時發生 NameError。
- `tests/test_media_modules.py` 新增模組 import 測試；`validate.yml` 加入新模組 py_compile 與 import smoke test，並移除重複的 `scripts/story_schema.py` 編譯項目。
- 本輪未啟動 Playwright、FFmpeg、正式製片或 YouTube 上傳。新提交會由 PR 驗證 workflow 自動檢查，尚待結果確認。


## 補充整理：共用服務與相容介面

- 新增 `scripts/brief.py`，集中每日編輯簡報 JSON 解析、新聞卡來源對齊、週條件清理、投影片錨點驗證及口播字數計算；`script_writer.py` 保留原 helper 相容匯入。
- 新增 `scripts/story_schema.py`，集中 Mini Story 主播名稱清理、KPI／圖表欄位驗證、逐頁內容正規化及 fallback；`build_minimal_story.py` 保留原 helper 相容匯入。
- `build_special_topic.py` 改用 `scripts.ai_provider` 的 Gemini／OpenRouter 共用備援與 `data.news` 的 HTTP helper，移除重複模型清單、文字 API 呼叫及不必要的 `script_writer` AI 備援依賴；仍保留 `script_writer.generate_tutorial_script`，因常青教學流程確實使用它。
- 單幣專題文字清理改共用 `scripts.text.clean_txt`，保留原本 HTML unescape、平台名稱正規化及空白折疊結果。
- 新增 `tests/test_special_topic_helpers.py`，驗證 provider wrapper 與文字清理，不呼叫外部 AI 或網路。
- 以上變更沒有啟動正式製片、TTS、FFmpeg、Playwright 或 YouTube 上傳。


## 37. Mini Story 投影片 HTML 職責拆分

- 新增 `media/story_slides.py`，集中 Mini Story 的投影片 HTML、B-roll data URI 嵌入、KPI／圖表顯示時段與重點揭示動畫。
- `build_minimal_story.py` 保留原函式相容匯入，Playwright 錄製、FFmpeg 輸出與原有時間軸仍由入口流程協調。
- `build_minimal_story.py` 從約 1,760 行降至約 1,481 行；移除因搬移 B-roll HTML 而不再使用的 `base64` import。
- 新增 HTML escaping、slide duration 與 B-roll data URI 離線測試；CI 加入新模組 py_compile 及 import smoke test。
- 沒有啟動 Playwright、FFmpeg 或正式製片。


## Mini Story ASS 字幕模組拆分（2026-11-29）

- 新增 `media/story_subtitles.py`，集中 Mini Story 專用 ASS 時間格式、字幕文字清理、依字型寬度切行，以及依口播區間分配單行字幕時間。
- `build_minimal_story.py` 保留 `_fmt_ass`、`_clean_subtitle_text`、`_split_ass_subtitle`、`build_ass` 原函式名稱與呼叫簽名，改由新模組執行；舊入口不需調整。
- 新模組以參數注入 `presentation`、`media_engine` 與畫面尺寸，避免反向匯入 Mini Story 主程式造成循環依賴。
- 新增離線測試，涵蓋 ASS 時間格式，以及清理標點時保留小數與百分比；CI 加入新模組語法與 import smoke。
- 本輪只移動字幕程式責任，沒有改動字幕規則、字體大小、畫面邊界、時間分配邏輯或影片合成流程；未執行 TTS、Playwright、FFmpeg、正式製片或 YouTube 上傳。
- 最新版本仍需以 GitHub Actions 結果確認；靜態程式碼變更不等同於完整影片同步驗收。


## 38. Mini Story 投影片錄影與轉檔拆分

- 新增 `media/story_capture.py`，將 Mini Story 的 Playwright context/page 錄影、B-roll 解碼播放確認、錄影檔驗收及 FFmpeg 輸出移出入口程式。
- `build_minimal_story.py` 保留原 `render_slide_video()` 名稱的相容匯入；現有呼叫端不需改寫。
- 新模組使用獨立的 Story HTML 結構與錄影時間軸，不直接套用每日主片 `media.slide_capture` 的 poster/tail 流程，避免改變既有成片時間軸。
- `build_minimal_story.py` 從約 1,481 行降至約 1,405 行；CI 加入新模組編譯及入口匯入檢查。
- 沒有啟動瀏覽器錄影、FFmpeg 或正式製片。


## 常青教學入口縮排修正（2026-11-29）

- 靜態檢查 build_special_topic.py 時發現 main() 內的區域匯入 youtube_uploader 多縮排一層，屬於 Python 語法錯誤，會使入口無法載入。
- 已將該行縮排修正為與同區塊的 chart_maker、media_engine 匯入一致；沒有更動教學流程、課程選擇、進度回寫或上傳條件。
- validate.yml 原本已將 build_special_topic.py 納入 py_compile；最新提交仍需等待 GitHub Actions 實際結果，尚未宣稱驗證通過。
- 未執行常青教學製片、TTS、Playwright、FFmpeg、課程進度回寫或 YouTube 上傳。


## 常青教學課程與進度模組拆分（2026-11-29）

- 新增 scripts/evergreen.py，集中課表 JSON fallback 讀取、自訂題目優先、指定課號、依已完成紀錄選擇下一堂，以及成功完成後的課程／進度回寫。
- build_special_topic.py 保留 _load_json、select_evergreen_lesson、mark_evergreen_complete 原入口名稱與參數，改由新模組處理；既有 Workflow 不需更改呼叫方式。
- 新模組支援注入課表路徑、進度路徑、環境變數與完成日期；測試只在 TemporaryDirectory 暫存資料中寫入，不會觸碰正式 evergreen_progress.json 或 knowledge_base/evergreen_curriculum.json。
- 新增 tests/test_evergreen.py，覆蓋自訂題目優先、指定課號、下一堂選擇、完成回寫與 CUSTOM 不回寫；CI 加入 py_compile 與 import smoke。
- 本次沒有執行常青教學製片、課程進度回寫、AI API、TTS、Playwright、FFmpeg 或 YouTube 上傳；測試仍須等待 GitHub Actions 結果。


## 39. 最新整理快照（2026-11-29）

- 整理分支目前共 146 個 Git tree entries；其中包含程式模組、測試、工作流程、研究稿、帳本、教學資料、角色與音訊素材及備份。
- 主要入口／相容檔目前行數：`build_minimal_story.py` 約 1,341 行、`build_special_topic.py` 約 1,581 行、`script_writer.py` 約 640 行、`market_data.py` 約 319 行、`media_engine.py` 約 363 行。
- `build_minimal_story.py` 已將研究解析、故事 schema、投影片 HTML、Playwright 錄影及 ASS 字幕拆至 `scripts/` 與 `media/`；原入口保留相容函式名稱。
- 已對主要根目錄 Python 模組做函式呼叫點掃描；確認無呼叫點的舊 helper 已移除，仍有跨模組引用的 B-roll、字幕與呈現函式保留。
- 素材盤點以動態路徑與 fallback 順序檢查，保留 `cat_single.png`、`dog_single.png`、`dog_single.png.png`、VTuber 影片、音樂、音效、片頭片尾及研究備份。
- 最新 GitHub Actions run 仍是早於本輪模組拆分的提交；尚無最新 HEAD 對應的測試結果。不能將 py_compile／unittest 標示為已通過。
- PR #3 仍在整理分支，尚未合併；分支與 main 尚有 1 個提交差異，必須先檢查並同步，不能強制合併。
- 正式製片、TTS、Playwright 錄影、FFmpeg 成片與 YouTube 上傳均未觸發。


## 40. 單幣專題選題 helper 收斂（2026-11-29）

- 將 `select_coin`、`search_feed_url`、`select_trigger_article`、`article_context` 移至 `data/special_topic.py`，統一單幣新聞選題的純函式責任。
- `build_special_topic.py` 改為從資料模組匯入上述函式，保留相同名稱供原本流程呼叫；移除重複實作約 54 行。
- 新增測試覆蓋指定幣種、AUTO 新聞選擇、無相關新聞時的錯誤處理、RSS URL 編碼、觸發新聞 fallback 與缺少來源時的提示。
- 本次未執行外部 RSS、AI、TTS、Playwright、FFmpeg、製片或 YouTube 上傳。
- GitHub Actions 尚未提供這個最新提交的實際測試結果，不能宣稱測試通過。

## 41. 清冊重新整理

- 將重複追加、重複列出相同模組的清冊改寫為按入口、data、scripts、media、tests、Workflow、使用者資料與素材分組的單一清單。
- 明確區分來源程式、人工研究、狀態資料、備份與執行期產物，避免因「沒有程式引用」就誤刪研究資料或素材。


## 42. 執行期快取與發布暫存檔忽略規則

- 確認 `data/mvrv.py` 將資料快取寫入 `cache/mvrv_zscore_cache.json`，而 YouTube 發布 bundle 會產生根目錄 `publish_bundle.json`。
- 將 `cache/` 與 `publish_bundle.json` 加入 `.gitignore`，避免機器本地快取與一次性發布暫存資料被誤提交。
- 沒有忽略或刪除 `dca_portfolio.json`、`evergreen_progress.json`、`history_db/`、`knowledge_base/`、研究原稿或備份。

## 43. YouTube 上傳前驗證測試（2026-11-29）

- 新增 `tests/test_youtube_uploader.py`，以離線測試覆蓋 11 碼影片 ID、標題清理與長度、標籤總長度、說明欄 UTF-8 5,000 bytes 上限，以及 OAuth 授權錯誤辨識。
- `.github/workflows/validate.yml` 加入 YouTube uploader import smoke test，並補上 pull_request 的 `**/*.py` 路徑監看，避免未來新增子目錄 Python 模組時漏觸發驗證。
- 測試不建立正式上傳、不呼叫 YouTube API、不寫入上傳失敗旗標；仍須等待 GitHub Actions 實際執行結果。
- 重新比較 main 與整理分支時，發現兩個研究稿備份路徑在整理分支差異中標示為 removed；嘗試從 main 讀取這兩個路徑均回傳 404。尚未取得可安全還原的來源，因此不建立空白替代檔，也不宣稱已恢復。後續需查 Git 歷史／備份來源後再處理。

## 44. 金融數據格式共用化（2026-11-29）

- 新增 `scripts/formatting.py`，集中處理美元四捨五入、分級幣價精度、BTC／ETH／SOL／ZEC 整數報價、XRP／ADA 四位小數、MVRV、百分比、比值及大型數字縮寫。
- `presentation.py` 改為匯入共用函式，保留原有函式名稱與呼叫介面，避免每日主片、Mini Story、單幣專題等既有呼叫端因模組拆分而失效。
- 新增 `tests/test_presentation_formatting.py`，覆蓋四捨五入、幣種精度、負數、compact 單位、未知格式錯誤及舊介面相容性。
- 驗證 Workflow 加入新模組 py_compile 與 import smoke；是否通過仍以 GitHub Actions 實際結果為準。
- 本次未修改研究稿、帳本、歷史資料、素材或 YouTube 上傳設定；未執行正式製片及上傳。

## 45. 動態簡報字體與視覺可讀性優化（2026-11-29）

- 調整 `media/slide_renderer.py` 的共用動態投影片前景：標題改為 42–76px 響應式字體，口播重點改為 30–46px，並提高字重、行高與陰影對比。
- 當口播重點進入 active 狀態時，顯示半透明玻璃資訊卡、彩色側邊識別與柔和進場效果；多空對照分別使用紅／綠色，核心洞察使用金色，次要補充使用紫色，時間線使用金色。
- 保留 B-roll 全畫面連續播放，資訊卡採半透明底，不再用完全透明的小字直接壓在複雜影片上。
- 調整溢位自動縮字邏輯：標題最低 42px、內文最低 28px，避免過度縮小；只有內容超出可視範圍時才逐步縮字。
- 新增 `tests/test_slide_readability.py`，守住字級、對比、彩色卡片與縮字下限；檔案已加入清冊。
- 本次修改的是每日主片共用動態投影片 renderer；Mini Story 有獨立的 `media/story_slides.py`，本輪未更動該流程，避免不同影片版型被意外改動。
- 尚未執行實際 Playwright／FFmpeg 成片視覺驗收；必須等 GitHub Actions 執行後再確認字體在 1080p 輸出中的實際大小與版面是否溢位。


## 46. Mini Story 動態背景上的文字可讀性（2026-11-29）

- Mini Story 使用獨立的 `media/story_slides.py`，不會自動繼承每日主片 renderer 的字體調整；本次補齊獨立版型的可讀性。
- 放大標題、逐條口播重點、KPI 數值與圖表標籤，並增加深色文字陰影，提升明亮 B-roll 畫面上的辨識度。
- 保持 B-roll 全螢幕位於底層、文字位於上層，不新增不透明簡報底板，避免遮住背景影片。
- 新增 Mini Story HTML regression tests，驗證字級、文字陰影與 B-roll 疊放層級。
- 僅修改 Mini Story 投影片 HTML 與測試／文件；未執行實際 Playwright 錄影、FFmpeg 製片或 YouTube 上傳。


## 11. 頻道固定聲線與語氣交付（2026-12-07）

- 正式聲線定案：比特汪 `cmn-TW-Wavenet-B`、以太喵 `cmn-TW-Wavenet-A`；Google 原生 `speakingRate=1.2`。
- Daily 原有設定保留；Mini Story、單幣 Special Topic、Evergreen Tutorial 主片及 Shorts 均明確傳入同一份頻道 TTS profile。
- 五種語氣（excited／serious／data／analytical／debate）由共同 SSML builder 控制音高、段落停頓與重點強調；uniform rate 模式下不覆寫 1.2 倍語速。
- Mini Story、Special Topic 與 Tutorial 主片／Shorts 新增逐句 voice delivery audit；Daily 保留原有報告。報告中的時長來自 TTS 後 ffprobe 實測值，供檢查語氣分布及時間軸輸入。


## 48. 實際 Mini Story 渲染效能基線與主持人合成優化（2026-12-08）

- 從 Run 47802999398 的 production_stage_timings.jsonl 量測：Workflow 3,106 秒；主片 1,395.37 秒。Avatar mux 860.79 秒、17 個 scene render 合計 988.41 秒、B-roll engine operation 19 次合計 470.58 秒。
- 該 run 發生於 PR #304 Revideo production activation 之前；目前 Daily／Mini Story workflow 已設定 REVIDEO_ENABLED=true。舊 browser capture／motion capture 數據只作為歷史基線，不得宣稱是 Revideo 上線後的效能。
- Avatar compositor 不依賴 Revideo，仍是重要耗時點：將 FFmpeg filter graph 從固定單執行緒改為 CPU 數量上限內的 bounded parallelism，預設最多 2 threads，並可用 AVATAR_FFMPEG_FILTER_THREADS 調整。
- cat_think_nod_smug_ez.mp4 原先每個 reaction interval 各自開啟一份輸入；改為單一解碼來源 split 成多個 timestamped branches，保留每個事件時間軸與反應動畫。
- 新增 filter thread policy、CPU cap 與 nod/smug split helper 測試；telemetry 記錄 filter_threads、nod_smug_decode_streams，待下一次核准的正式影片量測實際效能。
- B-roll 搜尋／下載與 OpenCLIP 累計遠低於 reel operation 總耗時；後續優先檢查 clip preparation、ffprobe、FFmpeg reel assembly，不應直接增加網路並行或放寬素材相關性門檻。


## 49. 專案效能與架構深度盤點（2026-12-08）

### 專案體積與檔案邊界
- GitHub repository metadata 回報約 28,601 KB；main tree 約 344 個 entries。這是整個 Git repository 的大小估值，包含 Git 歷史，不能直接視為每次影片執行都會載入的記憶體或 runtime 成本。
- 盤點出 22 個歷史備份檔，合計 1,658,570 bytes（約 1619.7 KiB）。已建立獨立封存分支 `archive/historical-backups-2026-12-08`，其起點固定在清理前 main SHA `42ef8c555e05bfcae4313ee3fc9ff40149c9d8a8`；所有原備份均保留在該分支的 `backups/`。日常 PR 分支僅保留 `backups/README.md`，避免備份程式碼出現在 main 的預設搜尋結果與一般盤點清單。
- 封存資料不納入 production Docker build context（`.dockerignore` default-deny），也不作 runtime import、glob、parse、index 或 load。Git 歷史與封存分支仍可供人工回溯，不代表備份內容會在製片時讀取。
- 使用者研究輸入、DCA 帳本、歷史資料庫、knowledge base、角色頭像／動畫、音樂、音效及片頭片尾均列為保護項目；不以「沒有字面 import」作為刪除依據。

### 已量測的主要程式體積（清理前）
| 模組 | 行數 | 結構觀察 |
|---|---:|---|
| `build_minimal_story.py` | 3,059 | 原先入口同時承擔研究、prompt、逐幕 transcript condensation、B-roll 查詢、render 與發布；本批移除確認未使用的 runtime AI／RSS／舊濃縮路徑並抽出 `media/story_visual_query.py`。 |
| `media/slide_renderer.py` | 1,758 | 只有 2 個 Python 函式，主要體積集中在單一 HTML/CSS/JS 組裝與 render 函式；後續應拆成模板／呈現資料／capture adapter，而非任意切行。 |
| `broll_engine.py` | 1,621 | 37 個函式混合 Pixabay API、query ranking、跨集學習、快取、影片下載、ffprobe、re-encode 與 reel 組裝；是下一個高價值拆分目標。 |
| `build_special_topic.py` | 1,693 | 47 個函式混合資料擷取、AI 寫稿、圖像生成、TTS、簡報、縮圖、發布及 evergreen 課程；應逐步委派到 `data/`、`scripts/`、`media/`。 |
| `media/main_renderer.py` | 1,500 | 4 個 Python 函式，其中主 render 協調函式過大；需要把 narration/timeline、scene render、episode assembly 分離。 |
| `presentation.py` | 1,136 | 22 個函式混合 slide planning、B-roll query、中文數字／字幕文字及 SSML；應以兼容 facade 保留舊 API，將責任移入專用模組。 |
| `script_writer.py` | 1,034 | 5 個大型函式，主要是 generate_script 與 generate_tutorial_script；應拆出步驟協調與 prompt/context builder，避免一次改動既有內容生成行為。 |

### 真正效能瓶頸（實際 Production run）
- Run `47802999398` 的全流程耗時 3,106 秒；主片 1,395.37 秒。
- Avatar mux 860.79 秒；17 個 scene render 合計 988.41 秒；B-roll engine operation 19 次合計 470.58 秒。
- 該 run 早於 Revideo production activation；browser-capture 數據僅為歷史基線，不得拿來代表目前 Revideo 速度。
- 本批已把 nod/smug reaction 素材改為單次 decode 後 split，並將 FFmpeg filter graph threads 改為 CPU cap 內最多 2 threads、可由 `AVATAR_FFMPEG_FILTER_THREADS` 設定；新增 telemetry。這是針對已量測熱點的實作改善，但真實百分比提升仍需下一次核准的正式 render telemetry 證明。
- B-roll 19 次 operation 的總時間不能直接歸因於 API；後續需分別量測 query、download、visual scoring、ffprobe、re-encode、concat，避免盲目增加網路並行或降低語意門檻。

### 本批驗收證據
- PR head `2198f4aef8f073a82b83b0d7f9d9c0f5b9520151`：1,139 項 unittest 通過，耗時 8.751 秒。
- Python compile、GitHub Actions actionlint、FFmpeg availability checks 通過。
- Production Docker image build、NotebookLM optional imports（`notebooklm`、`fitz`）及 Revideo headless smoke test 通過；四種 image/video B-roll、native motion、animated chart render paths 均通過。
- Docker runtime smoke workflow 的獨立 matrix job 顯示 skipped，但同一 Build job 內的 `Smoke-test production image` step 成功；不可把 skipped matrix job 說成執行成功。
- 上述是 CI／smoke 驗收，不是完整 Daily 或 Mini Story 實際上傳驗收；沒有執行正式 YouTube upload。

### 後續架構順序
1. 先完成本批 Mini Story entrypoint 瘦身、NotebookLM optional dependency profile、archive isolation、avatar compositor 熱點改善。
2. 下一批優先拆 `broll_engine.py`：Pixabay transport、asset scoring/cache、episode state/history、FFmpeg reel assembly 分層；保留舊 facade 與 API，避免 Daily／Mini Story／Special Topic 呼叫端一次改寫。
3. 再拆 `media/slide_renderer.py` 的模板層、`media/main_renderer.py` 的流程協調層、`build_special_topic.py` 的 orchestrator，並逐步收斂 `presentation.py`／`script_writer.py` 的 compatibility facade。
4. 每一層拆分需有純函式測試、import smoke、既有行為 contract；不得同時改變主持人動畫、字幕時間軸、B-roll 選擇策略、版型、音訊或上傳語意。
5. 不以行數、檔案數或 PR 數作為效能成果；以實際 stage telemetry、相同輸入的 render duration、CPU／記憶體與素材命中品質比較為準。


## 50. 共用文字／TTS 政策與簡報規劃分層（2026-12-08）

- 將原本集中在 `presentation.py` 的共用中文數字正規化、主持人名稱修正、禁忌詞清理、情緒判斷、TTS 發音轉換、SSML 生成及數字安全字幕切行，抽出至 `scripts/voice_text.py`。
- `presentation.py` 保留原有公開及相容名稱，從新模組 re-export；Daily、Mini Story、Special Topic 與既有第三方呼叫端不需要一次改寫，避免改變字幕／語音行為。
- `presentation.py` 從 1,136 行降至約 850 行；新模組約 341 行。這是責任分層，不是刪掉原有功能。
- `validate.yml` 加入新模組 py_compile 與 import smoke；新增 `tests/test_voice_text.py`，驗證相容 API、主持人名字與中文數字、百分比讀法，以及 uniform SSML 不覆寫既有 speaking rate。
- 新模組不 import `presentation.py`，避免 circular import；`presentation.py` 仍 re-export `EXCLUDED_PLATFORMS`、`EXCLUDED_TERMS`、`_NUMBER` 與原有函式名稱。
- 本節是程式碼分層記錄；實際是否無行為回歸，以 PR 最新 head 的完整 unittest、compile 與 import smoke 為準。
