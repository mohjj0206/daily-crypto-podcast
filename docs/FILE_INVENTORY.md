# 專案檔案用途清冊

盤點基準：`main` 最新合併版本；歷史清理紀錄見 `docs/PROJECT_AUDIT.md`。
本清冊以目前 Git tree 為準；未列出的執行期產物可能由程式動態產生或被 `.gitignore` 忽略。

## 分類原則

- **入口／流程**：GitHub Actions 直接執行的程式或流程協調器。
- **模組**：被入口或其他模組呼叫的共用程式。
- **測試**：離線單元測試與回歸測試。
- **狀態資料**：帳本、課程進度、歷史紀錄及選題設定，禁止當垃圾檔清除。
- **人工研究／備份**：不要求程式引用；未經確認不得刪除。
- **素材**：頭像、動畫、音樂、音效、片頭片尾。
- **設定／文件**：Workflow、依賴清單、專案規範與文件。

## 品牌核心與編輯準則

| 路徑 | 用途 |
|---|---|
| `CHANNEL_STANCE.md` | 《幣看深潛》對比特幣長期價值、長期持有、熊市與技術危機的正式頻道立場；所有主要寫稿流程共用。 |
| `HOST_PERSONA_BIBLE.md` | 以太喵與比特汪的正式角色聖經，規範個性、主持分工、互動、情緒、聲音與畫面演出。 |

## 根目錄入口與共用程式

| 路徑 | 用途 |
|---|---|
| `build_and_upload.py` | 每日市場晨報、主影片與 Shorts 流程入口。 |
| `build_minimal_story.py` | Mini Story 研究稿、口播、長片及 Shorts 流程入口；共用渲染已逐步委派給 `media/`。 |
| `build_special_topic.py` | 單幣專題與常青教學流程入口；保留相容函式，資料選題及部分教學流程已拆分。 |
| `market_data.py` | 市場資料相容入口；實作分散於 `data/`。 |
| `script_writer.py` | 每日腳本組裝相容入口；AI、企劃、文字與 metadata 工具分散於 `scripts/`。 |
| `media_engine.py` | 共用媒體相容入口；實作分散於 `media/`。 |
| `presentation.py` | 簡報規劃與版型相容入口；文字／SSML 政策委派至 `scripts/voice_text.py`，金融格式委派至 `scripts/formatting.py`。 |
| `broll_engine.py` | Pixabay B-roll 查詢、語意篩選、下載、快取與素材清單。 |
| `chart_maker.py` | 市場技術圖、DCA 圖與教學圖。 |
| `daily_learner.py` | 標題去重、內容品質稽核、學習資料及每日歷史紀錄。 |
| `youtube_uploader.py` | YouTube API、metadata、上傳與播放清單。 |
| `publish_preview_to_youtube.py` | 獨立發布已產生的預覽影片。 |

## data/

| 路徑 | 用途 |
|---|---|
| `data/news.py` | RSS、新聞時效篩選、分類與全文擷取。 |
| `data/prices.py` | 即時報價、歷史日線、恐慌貪婪指數與價格驗證。 |
| `data/indicators.py` | SMA、RSI、技術指標序列與市場結構。 |
| `data/dca.py` | DCA 排程、帳本更新、歷史匯率及美元績效視圖。 |
| `data/onchain.py` | 鏈上活動、衍生品多空比、現貨成交量與穩定幣指標。 |
| `data/mvrv.py` | BTC MVRV Z-Score、來源驗證、備援與快取。 |
| `data/custom_sources.py` | 使用者自訂 RSS 與研究來源載入、篩選及摘錄。 |
| `data/special_topic.py` | 單幣專題幣種資料、新聞比對、選題、觸發新聞與技術指標純函式。 |
| `data/__init__.py` | Python package 標記。 |

## scripts/

| 路徑 | 用途 |
|---|---|
| `scripts/ai_provider.py` | Gemini／OpenRouter API 呼叫與模型備援。 |
| `scripts/brief.py` | 編輯簡報解析、新聞來源錨定及投影片錨點驗證。 |
| `scripts/editorial.py` | 節目角度、形式輪替、標題備援、開場鉤子，以及共用頻道立場／主持人角色提示。 |
| `scripts/evergreen.py` | 常青課程選擇、完成狀態與進度回寫。 |
| `scripts/story_research.py` | Mini Story 研究稿章節辨識、內容覆蓋與 JSON 解析。 |
| `scripts/story_schema.py` | Mini Story 文字、KPI、圖表與逐頁結構正規化。 |
| `scripts/text.py` | 旁白、新聞摘要、標題及術語文字清理。 |
| `scripts/formatting.py` | 幣價、美元、MVRV、百分比、比值與大型數字的共用顯示格式。 |
| `scripts/voice_text.py` | 共用中文數字正規化、主持人名稱、禁忌詞、TTS 語氣／SSML 與字幕數字切行；`presentation.py` 保留舊 API re-export。 |
| `scripts/production_runtime_check.py` | 驗證不可變 production container 的 Revideo／Node 全域套件版本與模組解析；只檢查、不安裝套件。 |
| `scripts/story_pages.py` | Mini Story 純頁面資料轉換、版型 QA 報告及 NotebookLM 場景素材來源資訊保留；不依賴渲染器。 |
| `scripts/tutorial.py` | 教學稿正規化、雙主持人台詞解析、圖卡 fallback 與快取。 |
| `scripts/youtube_metadata.py` | YouTube 標題、說明欄與章節時間軸。 |
| `scripts/__init__.py` | Python package 標記。 |

## media/

| 路徑 | 用途 |
|---|---|
| `media/audio.py` | 背景音、轉場音效與旁白混音。 |
| `media/timeline.py` | 對話解析、投影片時長與 reveal 時間。 |
| `media/visual_timeline.py` | 跨節目視覺／字幕時間軸正規化、素材重複、動態多樣性、效果覆蓋與旁白對齊 QA；純資料處理。 |
| `media/broll_constants.py` | B-roll 視覺評分、方法及授權來源共用常數。 |
| `media/broll_reporting.py` | B-roll manifest、字幕／旁白視覺對齊報告、輸出影音驗收與授權標註；不執行素材搜尋。 |
| `media/broll_policy.py` | B-roll 取得政策、統一 manifest／報告、輸出驗收及授權標註；維持 visual_timeline 舊 API 相容匯出。 |
| `media/subtitles.py` | ASS 時間、字幕寬度、Shorts 斷句與換行。 |
| `media/story_subtitles.py` | Mini Story ASS 字幕清理、切行與時間分配。 |
| `media/broadcast_subtitles.py` | 教學／廣播 ASS 字幕輸出。 |
| `media/tts.py` | Google TTS SSML、雙主持人語音與 voice fallback。 |
| `media/avatars.py` | 主持人頭像讀取、裁切與 speaking/listening 素材。 |
| `media/avatar_compositor.py` | 教學長片頭像與音軌合成。 |
| `media/branding.py` | 片尾畫面與影片輸出。 |
| `media/ffmpeg_utils.py` | FFmpeg concat 共用工具。 |
| `media/thumbnails.py` | 主片及教學縮圖排版。 |
| `media/topic_art.py` | 專題插圖、幣種圖示與 fallback。 |
| `media/tutorial_assets.py` | 教學片頭及片尾素材準備。 |
| `media/tutorial_cards.py` | 教學卡片 HTML 與 B-roll 背景。 |
| `media/tutorial_episode.py` | 常青教學長片流程協調。 |
| `media/tutorial_render.py` | 教學卡片 Playwright 錄影與 FFmpeg 輸出。 |
| `media/tutorial_short.py` | 常青教學 Shorts 合成。 |
| `media/slide_renderer.py` | 每日動態投影片 HTML 與內容組裝。 |
| `media/slide_capture.py` | 每日投影片 Playwright 錄影與 FFmpeg 輸出。 |
| `media/story_slides.py` | Mini Story 投影片 HTML、B-roll 與 KPI／圖表 reveal；加大口播重點、標題、數據字級並強化背景影片上的文字對比。 |
| `media/story_visual_query.py` | Mini Story B-roll 場景查詢品質判斷與 narration/title query 對齊；以 mapper callback 避免依賴入口模組。 |
| `media/story_capture.py` | Mini Story Playwright 錄影、錄影驗收與轉檔。 |
| `media/main_renderer.py` | 每日主影片合成。 |
| `media/short_renderer.py` | 每日 Shorts 合成。 |
| `media/__init__.py` | Python package 標記。 |

## tests/

| 路徑 | 用途 |
|---|---|
| `tests/test_ai_provider.py` | AI provider 設定與備援。 |
| `tests/test_brief_helpers.py` | 編輯簡報解析與來源錨點。 |
| `tests/test_data_modules.py` | 新聞、指標、DCA、鏈上與市場資料。 |
| `tests/test_editorial_helpers.py` | 節目企劃、開場鉤子、頻道立場與主持人角色提示。 |
| `tests/test_evergreen.py` | 常青課程選擇與進度回寫。 |
| `tests/test_media_modules.py` | 媒體模組、字幕、時間軸與渲染 helper。 |
| `tests/test_minimal_story_helpers.py` | Mini Story 流程 helper。 |
| `tests/test_story_visual_query.py` | Mini Story B-roll 場景查詢的純函式／注入測試。 |
| `tests/test_voice_text.py` | 共用中文文字正規化、主持人名稱、TTS SSML 與舊 API 相容性。 |
| `tests/test_prebuilt_story.py` | Mini Story 預製片來源、章節、角色互動與頻道立場驗證。 |
| `tests/test_script_text.py` | 文字清理與正規化。 |
| `tests/test_special_topic_helpers.py` | 單幣專題 provider 與選題邏輯。 |
| `tests/test_story_research.py` | 研究稿章節、內容覆蓋與篇幅。 |
| `tests/test_story_schema.py` | Mini Story KPI、圖表與輸出 schema。 |
| `tests/test_tutorial_helpers.py` | 教學稿正規化與 fallback。 |
| `tests/test_youtube_metadata.py` | YouTube metadata 與章節。 |
| `tests/test_youtube_uploader.py` | YouTube 上傳前驗證 helper：影片 ID、標題、標籤、說明欄與授權錯誤判斷。 |
| `tests/test_presentation_formatting.py` | 共用金融數據格式、幣種報價精度與舊介面相容測試。 |
| `tests/test_slide_readability.py` | 動態投影片字體大小、對比度、彩色資訊卡與溢位縮字下限測試。 |

## GitHub Actions 與依賴

| 路徑 | 用途 |
|---|---|
| `.github/workflows/render.yml` | 每日晨報、主影片、Shorts 與預覽產物。 |
| `.github/workflows/minimal_story.yml` | 手動 Mini Story 製作。 |
| `.github/workflows/special_topic.yml` | 常青教學／單幣專題製作。 |
| `.github/workflows/publish_youtube.yml` | 手動發布既有預覽影片。 |
| `.github/workflows/validate.yml` | Python 語法、import smoke 與 unittest。 |
| `requirements.txt` | Daily、Mini Story 與專題製片核心依賴。 |
| `requirements-notebooklm.txt` | NotebookLM Q&A／Studio 與 PDF 轉換選用依賴；只安裝於 production profile。 |
| `requirements-youtube.txt` | 獨立 YouTube 發布依賴。 |
| `.gitignore` | 排除快取、虛擬環境、測試暫存與影片產物。 |
| `.cursor/rules/workflow.mdc` | Cursor 安全修改與驗證規範。 |
| `.gemini/styleguide.md` | Gemini 專案修改規範。 |

## 使用者資料、研究稿與素材（保護項目）

| 路徑 | 分類 | 用途／保護原因 |
|---|---|---|
| `CHATGPT.TXT` | 人工研究 | Mini Story 研究輸入；禁止自動清空、重置或覆寫。 |
| `CHATGPT_BTC_01`、`CHATGPT_SOL.TXT` | 人工研究 | 其他研究稿；無直接程式引用不代表可刪除。 |
| `dca_portfolio.json` | 狀態資料 | DCA 帳本，程式與網站會讀寫。 |
| `evergreen_progress.json` | 狀態資料 | 常青教學進度。 |
| `history_db/` | 歷史資料 | 每日節目、標題與學習紀錄。 |
| `knowledge_base/` | 設定資料 | 自訂來源、課程、口頭禪、近期選題、腳本角度、節目格式及詞彙。 |
| `backups/README.md` | 封存索引 | main 只保留封存說明；完整歷史備份保存在獨立 Git branch `archive/historical-backups-2026-12-08`，不進入日常 checkout、runtime、CI 或程式碼搜尋。只有明確要求還原／比對時才切換該分支。 |
| `assets/audio/` | 素材 | 背景音樂與轉場音效。 |
| `avatar.png`、`cat_single.png`、`dog_single.png`、`dog_single.png.png` | 素材 | 通用與雙主持人頭像，包含備援路徑。 |
| `cat_vtober.mp4`、`dor_vtober.mp4` | 素材 | 以太喵與比特汪動畫。 |
| `info.mp3`、`info.mp4`、`outro.mp3` | 素材 | 既有片頭／片尾路徑使用的素材。 |
| `index.html` | 網頁入口 | BTC DCA 網頁，讀取帳本與頭像。 |

## 執行期產物

以下常見檔案由程式動態建立，或已被 `.gitignore` 忽略，不是可任意清除的來源程式：腳本快取、學習狀態、YouTube metadata、逐字稿、發布 bundle、影片、縮圖、Pixabay B-roll 快取、MVRV 的 `cache/` 資料夾及主持人合成 PNG；已將 `cache/` 與 `publish_bundle.json` 加入 `.gitignore`。

## 清理紀錄與待辦

- 已移除確認無引用的 `dog.gif`、只有換行字元的 `moneyPrinterTurbo`，以及過時的一次性 Cursor prompt／output 日誌。
- 相同內容的備份副本曾經去重；研究原稿、帳本、歷史資料、頭像、動畫、音樂與音效均保留。程式／研究／Workflow 歷史備份已移至獨立分支 `archive/historical-backups-2026-12-08`；main 僅保留 `backups/README.md` 索引，避免每次 checkout、搜尋與架構盤點重新載入備份內容。
- `market_data.py`、`script_writer.py`、`media_engine.py` 保留舊介面相容層；後續應逐一盤點呼叫端，確認無外部依賴後再評估是否縮減。
- 任何檔案只有在程式、Workflow、設定、動態路徑與人工用途均確認無依賴後，才列為可刪除。
- 本分支尚未完成與 main 的同步；未同步及 CI 未驗證前，不合併正式分支。
