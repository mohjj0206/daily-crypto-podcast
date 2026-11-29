# 檔案逐項用途盤點

盤點基準：整理分支 `chore/project-cleanup-20261129`，由 main @ `85843142d85688117406f06ab9df025651bba6aa` 建立。
狀態：本文件只分類用途與風險，不代表所有「待確認」項目已獲准刪除。

## 分類代碼

- **KEEP**：目前程式／Workflow／網站有引用，或是不可替代的狀態資料。
- **KEEP-RESEARCH**：研究原稿、人工素材或歷史資料，即使程式沒有直接讀取也必須保留。
- **KEEP-ASSET**：影片、圖片、音訊等素材，程式有使用或可能供製片使用。
- **REFACTOR**：保留檔案，但應在架構拆分時調整位置或內容。
- **REVIEW**：目前未找到程式引用，仍可能供人工或舊流程使用；本輪不刪除。
- **ARCHIVE**：保留內容，後續可移到 archive/，但搬移前必須先改讀取路徑並測試。

## 根目錄與文件

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `README.md` | KEEP | 已更新目前入口、模組職責、依賴安裝與安全驗證方式。 |
| `.gitignore` | KEEP/REFACTOR | 忽略快取、影片產物及暫存資料；後續檢查是否漏列新產物。 |
| `CHATGPT.TXT` | KEEP-RESEARCH | Mini Story 深度研究輸入；禁止自動清空、重置或覆寫。 |
| `CHATGPT_BTC_01` | KEEP-RESEARCH | 未找到程式直接讀取；保留為人工研究素材。 |
| `CHATGPT_SOL.TXT` | KEEP-RESEARCH | 未找到程式直接讀取；保留為人工研究素材，內容與一份歷史備份相同但不刪除原稿。 |
| `index.html` | KEEP | BTC DCA 網頁入口，直接讀取 `dca_portfolio.json` 與 `avatar.png`；未來可獨立網站目錄。 |
| `dca_portfolio.json` | KEEP | DCA 帳本，網站與行情程式會讀寫，不能當成暫存檔。 |
| `evergreen_progress.json` | KEEP | 常青教學進度，Workflow 會回寫。 |
| `avatar.png` | KEEP-ASSET | 通用頭像及備援素材。 |
| `info.mp3` | KEEP-ASSET | 舊專題／教學片頭音訊路徑會使用。 |
| `info.mp4` | KEEP-ASSET | 舊專題／教學片頭影片路徑會使用。 |
| `outro.mp3` | KEEP-ASSET | 主片與教學片片尾音樂路徑會使用。 |
| `dog.gif` | REMOVED | 已搜尋所有 12 支 Python、5 個 Workflow 與 README，均無引用；已從整理分支移除以減少約 660 KB。 |

## Python 程式

| 路徑 | 分類 | 用途與後續方向 |
|---|---|---|
| `build_and_upload.py` | KEEP/REFACTOR | 每日晨報入口；保留相容入口，未來只負責 pipeline orchestration。 |
| `build_minimal_story.py` | KEEP/REFACTOR | 約 1,341 行；研究稿解析／輸出結構已拆至 `scripts/`，投影片 HTML、錄影與字幕已拆至 `media/story_*`。 |
| `build_special_topic.py` | KEEP/REFACTOR | 約 1,581 行；保留常青教學與舊單幣入口，純資料選題／指標及常青進度管理已抽至 `data/`、`scripts/`。 |
| `market_data.py` | KEEP/REFACTOR | 約 319 行；保留既有相容入口，新聞、報價、指標、鏈上、MVRV、DCA 等資料功能已拆至 `data/`。 |
| `media_engine.py` | KEEP/REFACTOR | 約 363 行；19 個專責媒體模組已抽至 `media/`，本檔保留相容入口與教學流程協調。 |
| `script_writer.py` | KEEP/REFACTOR | 約 640 行；每日稿組裝流程保留在此，AI provider、編輯企劃、brief、教學稿與 YouTube metadata 已拆至 `scripts/`。 |
| `presentation.py` | KEEP/REFACTOR | 共用版型、文字格式、旁白對應與 B-roll 查詢；先保留穩定介面。 |
| `broll_engine.py` | KEEP | Pixabay 查詢、語意篩選、下載、快取與素材清單。 |
| `chart_maker.py` | KEEP | 技術圖、DCA 圖與教學圖。 |
| `daily_learner.py` | KEEP | 標題去重、學習資料、內容品質稽核與每日歷史紀錄。 |
| `youtube_uploader.py` | KEEP | YouTube API、Metadata、上傳與播放清單。 |
| `publish_preview_to_youtube.py` | KEEP | 獨立的預覽成片上傳入口；已納入 validate.yml 的 py_compile 清單。 |

## 測試

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `tests/test_media_modules.py` | KEEP | 使用 unittest 驗證音訊 sample、對話錨點、投影片時長、逐句 reveal 時間、Shorts 斷句、字幕標記、HTML escaping 與各新模組 import。 |

## GitHub Actions

| 路徑 | 分類 | 用途與後續方向 |
|---|---|---|
| `.github/workflows/render.yml` | KEEP/REFACTOR | 每日排程與手動晨報；目前同時包含產片、預覽 Release、歷史資料與 DCA 回寫。 |
| `.github/workflows/minimal_story.yml` | KEEP/REFACTOR | 手動 Mini Story；與其他製片流程重複安裝依賴。 |
| `.github/workflows/special_topic.yml` | KEEP/REFACTOR | 每週常青教學；含舊單幣模式；整理分支已移除 `git checkout -- .` 與 `git clean -fd`，改成檢查追蹤檔案變更後才回寫。 |
| `.github/workflows/publish_youtube.yml` | KEEP | 僅手動發布已存在的預覽 Release；不應與產片流程混為一談。 |
| `.github/workflows/validate.yml` | KEEP/REFACTOR | Python 語法檢查；納入 data/media/scripts 模組、單幣專題 import smoke test，並執行 unittest。 |

## IDE 與 AI 助手設定

| 路徑 | 分類 | 用途與後續方向 |
|---|---|---|
| `.cursor/prompt.txt` | REMOVED | 2026-11-26 的一次性舊任務提示，含危險的清除與切分支指令；已無任何規則引用，移除。 |
| `.cursor/output.txt` | REMOVED | 2026-11-26 的舊任務執行日誌，不是 runtime 必需且規則已不再使用；內容仍可由 Git 歷史回溯。 |
| `.cursor/rules/workflow.mdc` | KEEP | 已改為工作分支、測試先行、保護研究稿及禁止未授權製片／上傳。 |
| `.gemini/styleguide.md` | KEEP | 已改為安全分支作業、保護使用者資料與驗證規範。 |

## media/（新增共用媒體模組）

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `media/__init__.py` | KEEP | 共用媒體處理 package 標記。 |
| `media/audio.py` | KEEP | 背景音生成、轉場音效生成與旁白混音。 |
| `media/timeline.py` | KEEP | 對話解析、投影片錨點、頁面時長、reveal 時間與 Mini Story 逐句 TTS 揭示計算。 |
| `media/subtitles.py` | KEEP | ASS 時間格式、字幕視覺字寬、Shorts 斷句、換行、數字標示與 reveal 時間。 |
| `media/tts.py` | KEEP | Google TTS SSML 分段、雙主持人語音合成、voice fallback 與片尾音訊。 |
| `media/thumbnails.py` | KEEP | 主片與教學縮圖標題排版、CJK hook 與縮圖繪製。 |
| `media/avatars.py` | KEEP | 雙主持人頭像讀取、影片首幀 fallback、裁切與 speaking/listening 素材。 |
| `media/avatar_compositor.py` | KEEP | 教學長片雙主持人頭像與旁白音軌 FFmpeg 合成。 |
| `media/branding.py` | KEEP | 片尾靜態畫面繪製與片尾影片輸出。 |
| `media/broadcast_subtitles.py` | KEEP | 教學／廣播口播 ASS 字幕檔輸出。 |
| `media/ffmpeg_utils.py` | KEEP | FFmpeg concat demuxer 共用工具。 |
| `media/main_renderer.py` | KEEP | 每日主影片旁白、時間軸、投影片、頭像、字幕與成片合成。 |
| `media/short_renderer.py` | KEEP | 每日 Shorts 短稿、語音、字幕、B-roll、直式畫面與最終合成。 |
| `media/slide_renderer.py` | KEEP | 動態投影片 HTML、揭示動畫與投影片內容組裝；錄影與 FFmpeg 輸出委派至 `media/slide_capture.py`。 |
| `media/slide_capture.py` | KEEP | Playwright 錄影、B-roll 實際播放確認、poster/tail 時間軸組合與 FFmpeg 輸出。 |
| `media/story_subtitles.py` | SOURCE | Mini Story 專用 ASS 逐行字幕清理、字寬切行與時間分配；由舊入口相容呼叫。 |
| `media/topic_art.py` | KEEP | Gemini 圖像生成、CoinGecko 圖示 fallback 與本地幣種徽章。 |
| `media/tutorial_assets.py` | KEEP | 常青教學片頭與片尾素材準備。 |
| `media/tutorial_cards.py` | KEEP | 教學卡片 HTML、版型內容與 B-roll 背景嵌入。 |
| `media/tutorial_episode.py` | KEEP | 常青教學長片流程協調：TTS、卡片、B-roll、字幕、頭像、Shorts 與縮圖。 |
| `media/tutorial_render.py` | KEEP | Playwright 教學卡片錄影、B-roll 播放等待與 FFmpeg 輸出。 |
| `media/tutorial_short.py` | KEEP | 常青教學短影音旁白、字幕、B-roll、頭像與成片合成。 |

## assets/

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `assets/audio/bgm_ambient.wav` | KEEP-ASSET | media_engine.ensure_broadcast_audio() 使用的內建背景音。 |
| `assets/audio/sfx_transition.wav` | KEEP-ASSET | media_engine.ensure_broadcast_audio() 使用的轉場音效。 |

## 頭像與角色素材

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `cat_single.png` | KEEP-ASSET | 以太喵靜態頭像。 |
| `dog_single.png` | KEEP-ASSET | 比特汪靜態頭像。 |
| `dog_single.png.png` | KEEP-ASSET | 目前程式明確列為頭像備援候選，不可刪除；日後修正路徑後才重新評估。 |
| `cat_vtober.mp4` | KEEP-ASSET | 以太喵說話動畫。 |
| `dor_vtober.mp4` | KEEP-ASSET | 比特汪說話動畫（檔名拼法雖不一致，但程式使用此名稱）。 |

## knowledge_base/

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `knowledge_base/custom_sources.json` | KEEP | 額外新聞／研究來源設定。 |
| `knowledge_base/evergreen_curriculum.json` | KEEP | 常青教學課程內容與課程順序。 |
| `knowledge_base/host_catchphrases.json` | KEEP | 比特汪、以太喵的口頭禪與對話語氣。 |
| `knowledge_base/recent_topics_log.json` | KEEP | 最近選題紀錄。 |
| `knowledge_base/script_angles.json` | KEEP | 節目選題與敘事角度。 |
| `knowledge_base/show_formats.json` | KEEP | 節目呈現格式指引。 |
| `knowledge_base/vocab_db.json` | KEEP | 專有名詞與播報詞彙。 |

## history_db/

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `history_db/schema.json` | KEEP | 歷史資料結構定義。 |
| `history_db/2026-11-25.json` | KEEP | 每日學習／節目歷史資料。 |
| `history_db/2026-11-26.json` | KEEP | 每日學習／節目歷史資料。 |
| `history_db/2026-11-27.json` | KEEP | 每日學習／節目歷史資料。 |
| `history_db/2026-11-28.json` | KEEP | 每日學習／節目歷史資料。 |

## 備份 backups/

所有備份均保留為歷史來源，僅本次確認完全相同的 173 bytes 副本已去重。

| 路徑 | 分類 | 用途與判斷 |
|---|---|---|
| `backups/CHATGPT.TXT.before-bitcoin-cycle-rewrite-20261129.bak` | ARCHIVE | 比特幣週期研究稿修改前備份；與 `CHATGPT_SOL.TXT` 內容相同，仍保留備份。 |
| `backups/CHATGPT.TXT.before-btc-3m-outlook-20261128.bak` | ARCHIVE | 保留一份 173 bytes 的相同舊備份副本。 |
| `backups/CHATGPT.TXT.before-btc-3m-outlook-40000-20261128.bak` | ARCHIVE | 研究稿歷史版本。 |
| `backups/CHATGPT.TXT.before-btc-3m-outlook-expansion-20261128.bak` | ARCHIVE | 研究稿歷史版本。 |
| `backups/CHATGPT.TXT.before-btc-3m-outlook-final-expansion-20261128.bak` | ARCHIVE | 研究稿歷史版本。 |
| `backups/CHATGPT.TXT.before-btc-40000-final-20261128.bak` | ARCHIVE | 研究稿歷史版本。 |
| `backups/broll_engine.py.before-contextual-overlays-20261129.bak` | ARCHIVE | B-roll 程式歷史版本。 |
| `backups/broll_engine.py.before-semantic-match-20261129.bak` | ARCHIVE | B-roll 程式歷史版本。 |
| `backups/build_minimal_story.py.before-contextual-overlays-20261129.bak` | ARCHIVE | Mini Story 程式歷史版本。 |
| `backups/build_minimal_story.py.before-editorial-fidelity-20261128.bak` | ARCHIVE | Mini Story 程式歷史版本。 |
| `backups/build_minimal_story.py.before-json-recovery-20261128.bak` | ARCHIVE | Mini Story 程式歷史版本。 |
| `backups/build_minimal_story.py.before-label-free-overlay-20261129.bak` | ARCHIVE | Mini Story 程式歷史版本。 |
| `backups/build_minimal_story.py.before-preserve-chatgpt-20261129.bak` | ARCHIVE | Mini Story 程式歷史版本；保留自動重置移除前的狀態。 |
| `backups/build_minimal_story.py.before-section-supplement-20261128.bak` | ARCHIVE | Mini Story 程式歷史版本。 |
| `backups/chatgpt/CHATGPT.TXT.20261129T070827919908.bak` | ARCHIVE | 研究原稿備份，必須保留。 |
| `backups/media_engine.py.before-contextual-overlays-20261129.bak` | ARCHIVE | 影片引擎歷史版本。 |
| `backups/media_engine.py.before-floating-overlay-20261129.bak` | ARCHIVE | 影片引擎歷史版本。 |
| `backups/minimal_story.yml.before-preserve-chatgpt-20261129.bak` | ARCHIVE | Workflow 歷史版本。 |
| `backups/presentation.py.before-context-broll-20261129.bak` | ARCHIVE | Presentation 歷史版本。 |
| `backups/presentation.py.before-contextual-overlays-20261129.bak` | ARCHIVE | Presentation 歷史版本。 |

## 執行產物與執行期資料

以下檔案名稱在程式或 Workflow 中作為輸出／快取使用，部分被 .gitignore 忽略，因此未出現在 Git tree。它們不應在整理時被誤認為可刪除的程式垃圾：

- `cache_last_script.json`、`cache_last_tutorial_script.json`、`learning_insights.json`：腳本快取與學習狀態。
- `publish_bundle.json`、`youtube_metadata.txt`、`transcript.txt`：YouTube 發布資料與逐字稿。
- `daily_main.mp4`、`daily_short.mp4`、`story_main.mp4`、`tutorial_main.mp4` 等：製片輸出。
- `assets/broll_cache/`：Pixabay B-roll 快取。
- `mvrv_zscore_cache.json`：MVRV 快取。

## 本次處理結果

已將原 `media_engine.py` 的音訊、時間軸、字幕、TTS、縮圖、頭像、片尾、教學卡片、教學錄製、主題圖示、動態投影片、主片與 Shorts 等 19 類功能已拆至 `media/`；`media_engine.py` 保留相容入口。新增 `tests/test_media_modules.py` 並擴充 CI。整理分支最新 head 尚無 check-run，因此尚不能宣稱最新版本 CI 通過。另已修正 `special_topic.yml` 的廣泛清理指令，詳見 `PROJECT_AUDIT.md`。



已移除：
- `moneyPrinterTurbo`（只有一個換行字元，無引用）。
- `backups/CHATGPT.TXT.before-video-pipeline-optimization-20261128.bak`（與保留副本完全相同）。
- `backups/chatgpt/CHATGPT.TXT.46197924921.1.bak`（與保留副本完全相同）。

未移動或刪除任何研究原稿、程式入口、Workflow、JSON 狀態資料、頭像、動畫、音樂、音效或其他備份。


## 新增模組（2026-11-29 整理分支）

| 路徑 | 分類 | 用途 |
|---|---|---|
| `data/__init__.py` | SOURCE | 市場資料模組套件入口。 |
| `data/news.py` | SOURCE | RSS 新聞擷取、時效篩選、新聞分類與全文擷取。 |
| `data/indicators.py` | SOURCE | SMA、RSI、技術指標序列與市場結構分析。 |
| `scripts/__init__.py` | SOURCE | 腳本支援模組套件入口。 |
| `scripts/text.py` | SOURCE | 旁白、新聞摘要、投影片標題與術語文字清理。 |
| `tests/test_data_modules.py` | TEST | 新聞、技術指標、DCA、鏈上、行情與舊單幣專題純函式回歸測試。 |
| `tests/test_script_text.py` | TEST | 腳本文字清理與正規化回歸測試。 |

`market_data.py` 與 `script_writer.py` 均保留原有公開函式名稱的相容匯入；既有呼叫端不必在本階段全面改寫。


## 開發依賴清單

| 路徑 | 分類 | 用途 |
|---|---|---|
| `requirements.txt` | KEEP | 每日、Mini Story 與專題製片共用 Python 套件。 |
| `requirements-youtube.txt` | KEEP | 獨立 YouTube 發布所需的精簡套件。 |


| `data/dca.py` | SOURCE | DCA 排程、帳本更新、歷史匯率換算與美元績效視圖；行情 API 以依賴注入方式提供。 |

| `data/onchain.py` | SOURCE | 鏈上活動、衍生品多空比、現貨成交量、穩定幣市值與相關報告格式化。 |

| `data/mvrv.py` | SOURCE | BTC MVRV Z-Score 即時資料、來源驗證、備援與 48 小時快取。 |

| `data/custom_sources.py` | SOURCE | 使用者自訂 RSS 與研究網頁來源載入、篩選及摘錄。 |
| `data/special_topic.py` | SOURCE | 舊單幣專題的幣種清單、RSS 時間、幣種別名比對、新聞去重、SMA 與 RSI 純函式；不含網路或影音副作用。 |


| `scripts/ai_provider.py` | SOURCE | Gemini／OpenRouter 生成 API 與模型備援策略。 |
| `tests/test_ai_provider.py` | TEST | AI provider 模型設定與環境旗標離線測試。 |

| `scripts/tutorial.py` | SOURCE | 教學稿 JSON 正規化、雙主持人台詞解析、圖卡 fallback 與快取讀取。 |
| `scripts/evergreen.py` | SOURCE | 常青教學課程選擇、JSON fallback 讀取與進度回寫（路徑與日期可注入）。 |


## 本輪確認移除的失效程式

- `script_writer.py`：舊固定 slide slot、舊新聞標記解析／排序、舊長度 gate。
- `build_minimal_story.py`：未使用的舊 avatar crop helper。
- `build_special_topic.py`：未使用的舊條件抽取 helper。
- `broll_engine.py`：無呼叫點的泛用 B-roll fallback keyword pool 與輪替狀態。
- `presentation.py`：無呼叫點的舊 MVRV 區間分類與市場區域修正 helper。

| `script_writer.py` | REFACTOR | 已移除未使用的 OpenCC 匯入；繁簡與 TTS 文字正規化仍由 presentation 共用模組處理。 |

| `scripts/editorial.py` | SOURCE | 節目切入角度、形式輪替、標題備援、開場鉤子與 DCA 旁白指引。 |


| `scripts/story_research.py` | SOURCE | Mini Story 研究稿章節辨識、實質口播覆蓋檢查與 JSON 解析。 |
| `tests/test_story_research.py` | TEST | 研究稿章節、內容覆蓋、長度範圍與 JSON parser 離線測試。 |

| `scripts/brief.py` | SOURCE | 編輯簡報 JSON 解析、新聞來源錨定、動態週條件與投影片錨點驗證。 |

| `tests/test_brief_helpers.py` | TEST | 編輯簡報欄位、新聞卡、週條件與錨點順序離線測試。 |

| `scripts/story_schema.py` | SOURCE | Mini Story 文字清理、KPI／圖表／逐頁內容正規化與 fallback。 |

| `tests/test_story_schema.py` | TEST | Mini Story 內容清理、圖表、KPI 與保底結構離線測試。 |


## 最新新增模組與測試（2026-11-29）

| 路徑 | 分類 | 用途 |
|---|---|---|
| `data/prices.py` | SOURCE | 行情報價、歷史日線、恐慌貪婪指數與價格驗證。 |
| `data/special_topic.py` | SOURCE | 單幣專題幣種比對、新聞去重與純技術指標。 |
| `scripts/ai_provider.py` | SOURCE | Gemini／OpenRouter API 呼叫與模型備援。 |
| `scripts/tutorial.py` | SOURCE | 常青教學稿正規化、對話解析、圖卡 fallback 與快取。 |
| `scripts/editorial.py` | SOURCE | 節目切入角度、形式輪替、標題備援、開場鉤子與 DCA 旁白指引。 |
| `scripts/brief.py` | SOURCE | 編輯簡報 JSON 解析、新聞來源錨定、動態週條件與投影片錨點驗證。 |
| `scripts/story_research.py` | SOURCE | Mini Story 研究稿章節辨識、實質口播覆蓋、篇幅與 JSON 解析。 |
| `scripts/story_schema.py` | SOURCE | Mini Story 文字清理、投影片欄位、KPI、圖表與輸出結構正規化。 |
| `scripts/youtube_metadata.py` | SOURCE | YouTube 標題、說明欄看點與章節時間軸。 |
| `tests/test_ai_provider.py` | TEST | AI provider 模型清單與環境旗標離線測試。 |
| `tests/test_brief_helpers.py` | TEST | 編輯簡報解析、新聞錨定與 slide anchor 測試。 |
| `tests/test_editorial_helpers.py` | TEST | 節目切入角度與編輯企劃純函式測試。 |
| `tests/test_minimal_story_helpers.py` | TEST | Mini Story 純函式與流程 helper 測試。 |
| `tests/test_story_research.py` | TEST | 研究稿章節、內容覆蓋、篇幅與 JSON parser 測試。 |
| `tests/test_tutorial_helpers.py` | TEST | 教學稿正規化、快取與圖卡 fallback 測試。 |
| `tests/test_youtube_metadata.py` | TEST | YouTube metadata 純函式離線測試。 |


| `scripts/youtube_metadata.py` | SOURCE | YouTube 標題、說明欄看點與章節時間軸生成。 |

| `tests/test_youtube_metadata.py` | TEST | YouTube metadata 與章節錨點離線測試。 |

| `tests/test_editorial_helpers.py` | TEST | 節目主軸、動態標題、DCA 指引與開場鉤子測試。 |

| `tests/test_tutorial_helpers.py` | TEST | 教學稿 JSON、主播對話與內容 fallback 測試。 |

| `tests/test_special_topic_helpers.py` | TEST | 單幣專題共用 AI、HTTP 與文字清理 wrapper 測試。 |


| `media/story_slides.py` | SOURCE | Mini Story 投影片 HTML、B-roll 背景嵌入、KPI／圖表浮層與揭示時間動畫。 |

| `tests/test_media_modules.py` | TEST | 包含 Mini Story ASS 字幕清理與時間格式的離線回歸測試。 |


| `media/story_capture.py` | SOURCE | Mini Story 投影片 Playwright 錄影、錄影驗收與 FFmpeg 轉檔。 |

| `tests/test_evergreen.py` | TEST | 常青教學自訂題目、指定課號、下一堂選擇與暫存進度回寫測試。 |


## 補充模組與測試（最新盤點）

| 路徑 | 分類 | 用途 |
|---|---|---|
| `data/prices.py` | SOURCE | 即時報價、歷史日線與市場價格資料取得。 |
| `scripts/evergreen.py` | SOURCE | 常青課程選擇、完成狀態及進度資料回寫。 |
| `media/story_subtitles.py` | SOURCE | Mini Story ASS 字幕格式、文字清理、寬度切行與時間分配。 |
| `tests/test_evergreen.py` | TEST | 常青課程選擇、課程進度回寫測試。 |
| `tests/test_special_topic_helpers.py` | TEST | 單幣專題純資料 helper 測試。 |
| `tests/test_story_schema.py` | TEST | Mini Story KPI、圖表與輸出 schema 測試。 |


| `data/special_topic.py` | SOURCE | 單幣專題幣種選擇、RSS 搜尋網址、觸發新聞選擇與新聞上下文組裝純函式。 |
