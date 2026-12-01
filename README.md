# 幣看深潛｜Daily Crypto Podcast

本專案以 GitHub Actions 自動製作加密貨幣市場節目，包含每日市場晨報、Mini Story 深度專題、單幣／常青教學專題，以及獨立的 YouTube 預覽發布流程。

## 自動化流程

| Workflow | 用途 | 入口程式 |
|---|---|---|
| `.github/workflows/render.yml` | 每日市場晨報、主影片與 Shorts | `build_and_upload.py` |
| `.github/workflows/minimal_story.yml` | 手動製作 Mini Story 深度影片 | `build_minimal_story.py` |
| `.github/workflows/special_topic.yml` | 排程或手動製作單幣／常青教學專題 | `build_special_topic.py` |
| `.github/workflows/publish_youtube.yml` | 將已產生的預覽成片發布至 YouTube | `publish_preview_to_youtube.py` |
| `.github/workflows/youtube_analytics.yml` | 每週唯讀擷取 CTR、觀看時間與留存資料 | `scripts/youtube_analytics.py` |
| `.github/workflows/validate.yml` | Python 語法、匯入與單元測試 | `tests/` |

正式製片流程可能會呼叫外部資料、AI、TTS、Pixabay、Playwright 與 FFmpeg；發布流程會使用 YouTube OAuth。各節目預覽分別保存於 `latest-preview-daily`、`latest-preview-story`、`latest-preview-tutorial` Release，避免不同節目互相覆蓋。執行發布 Workflow 時必須選擇節目類型；隱私狀態預設為 unlisted，確認後才選 public。TEST_MODE 不得更新預覽 Release、跨集 B-roll 歷史或素材庫快取。請只在 GitHub Actions 的 Secrets 設定必要金鑰，不要將金鑰寫入程式碼或提交至 Git。

## 程式架構

- 根目錄的 `build_*.py`：各節目入口與流程協調。
- `script_writer.py`：每日節目腳本組裝；`scripts/ai_provider.py`：Gemini／OpenRouter API 備援。
- `data/`：新聞擷取、行情、技術指標、DCA 帳本、鏈上／衍生品、MVRV、自訂研究來源與單幣專題選題純函式。
- `scripts/`：AI 供應商呼叫、常青課程進度、文字清理、教學稿正規化、節目編輯企劃、Mini Story 研究解析與 YouTube metadata。
- `media/`：音訊、TTS、字幕、時間軸、Mini Story／每日投影片 HTML、Playwright 錄製與 FFmpeg 輸出、頭像合成、主影片、Shorts 與教學影片渲染。
- `knowledge_base/`：選題、節目格式、詞彙與教學課程設定。
- `history_db/`、`dca_portfolio.json`、`evergreen_progress.json`：歷史、帳本與課程進度資料。
- `assets/` 與根目錄媒體檔：角色、音樂、音效及片頭片尾素材。
- `backups/`：程式與研究稿修改前的歷史備份。

根目錄的 `market_data.py`、`script_writer.py` 與 `media_engine.py` 暫時保留相容入口，讓既有 Workflow 與呼叫端可逐步遷移到新模組。

## 開發與驗證

使用 Python 3.11。一般製片相依套件集中於 `requirements.txt`；獨立 YouTube 發布流程使用較精簡的 `requirements-youtube.txt`。

本機驗證：

```bash
python -m pip install -r requirements.txt
python -m py_compile build_and_upload.py build_minimal_story.py build_special_topic.py
python -m unittest discover -s tests -v
```

需要瀏覽器錄製時，依環境安裝 Playwright Chromium；需要輸出影片時，需另備 FFmpeg 與 CJK 字型。渲染期間產生的頭像合成 PNG 與本機測試快取已列入 `.gitignore`，不應當作來源素材提交。

## 觀眾數據學習（Phase 14）

每週執行 `.github/workflows/youtube_analytics.yml`，唯讀擷取頻道最近 28 天影片的曝光、CTR、觀看次數、平均觀看時間、平均觀看百分比及抽樣留存曲線。製片流程會讀取最近一次分析報告，將同格式影片的 CTR 與觀看表現整理成建議；不會自動改標題、縮圖或發布設定。

首次啟用需在 GitHub Secrets 設定 `YT_ANALYTICS_REFRESH_TOKEN`。此 refresh token 必須另外授權以下 OAuth scopes，與既有上傳 token 分開保存：

- `https://www.googleapis.com/auth/youtube.readonly`
- `https://www.googleapis.com/auth/yt-analytics.readonly`

並沿用既有 `YT_CLIENT_ID`、`YT_CLIENT_SECRET`。未設定時，分析工作會產生 `not_configured` 報告，不影響影片製作或上傳。此流程使用 YouTube 官方唯讀 API，不呼叫付費 AI 服務。

## 重要資料保護

- `CHATGPT.TXT` 是 Mini Story 深度研究輸入，製作完成後不得自動清空、重置或覆寫。
- 不得將研究原稿、DCA 帳本、課程進度、歷史紀錄或使用者素材當成暫存檔清除。
- 任何刪除或搬移都必須先確認程式、Workflow、設定及執行期路徑引用。
- 一般架構整理在獨立分支進行；未經明確授權不得合併至 `main`。
