# 幣看深潛｜Daily Crypto Podcast

本專案以 GitHub Actions 自動製作加密貨幣市場節目，包含每日市場晨報、Mini Story 深度專題、好書深潛、單幣／常青教學專題，以及獨立的 YouTube 預覽發布流程。

## 自動化流程

| Workflow | 用途 | 入口程式 |
|---|---|---|
| `.github/workflows/render.yml` | 每日市場晨報、主影片與 Shorts | `build_and_upload.py` |
| `.github/workflows/minimal_story.yml` | 手動製作 Mini Story 深度影片 | `build_minimal_story.py` |
| `.github/workflows/book_deep_dive.yml` | 好書深潛：書籍研究、雙主持人播報與 20 分鐘影片 | `scripts/book_deep_dive.py`（重用 Mini Story 媒體引擎） |
| `.github/workflows/special_topic.yml` | 排程或手動製作單幣／常青教學專題 | `build_special_topic.py` |
| `.github/workflows/publish_youtube.yml` | 將已產生的預覽成片發布至 YouTube | `publish_preview_to_youtube.py` |
| `.github/workflows/youtube_analytics.yml` | 每週唯讀擷取 CTR、觀看時間與留存資料 | `scripts/youtube_analytics.py` |
| `.github/workflows/validate.yml` | Python 語法、匯入與單元測試 | `tests/` |

**製片硬規則可在 GitHub Actions 手動執行介面查看與調整**：Render and Upload Podcast 與 Minimal Story 的 Run workflow 表單提供各自的字數、新聞品質、TTS 時長及 Workflow timeout 門檻；每次執行的 Summary 會列出實際生效值。完整規則與固定安全檢查請見 [製片規則控制台](docs/PRODUCTION_RULES.md)。

正式製片流程可能會呼叫外部資料、AI、TTS、Pixabay、Playwright 與 FFmpeg；發布流程會使用 YouTube OAuth。各節目預覽分別保存於 `latest-preview-daily`、`latest-preview-story`、`latest-preview-tutorial` Release，避免不同節目互相覆蓋。執行發布 Workflow 時必須選擇節目類型；隱私狀態預設為 unlisted，確認後才選 public。TEST_MODE 不得更新預覽 Release、跨集 B-roll 歷史或素材庫快取。請只在 GitHub Actions 的 Secrets 設定必要金鑰，不要將金鑰寫入程式碼或提交至 Git。

## 頻道品牌與內容立場

- [`CHANNEL_STANCE.md`](CHANNEL_STANCE.md)：頻道支持比特幣長期發展與長期持有的正式立場，並規範熊市、量子威脅等危機議題如何以信念與證據並重的方式呈現。
- [`HOST_PERSONA_BIBLE.md`](HOST_PERSONA_BIBLE.md)：以太喵與比特汪的角色聖經，定義個性、分工、互動、情緒、聲音與視覺演出。
- Daily、Mini Story、Special Topic 與常青教學的寫稿提示共用上述品牌準則；比特幣為核心主題的 Mini Story 另有前置檢查，未自然表達頻道長期立場會在 TTS／渲染前停止。
- 頻道立場不等於價格保證；所有危機、技術風險與市場判斷仍需保留證據、反方與未知。

## 好書深潛（Book Deep Dive）

- **視覺素材網頁編輯器**：[操作說明](docs/BOOK_DEEP_DIVE_ASSET_EDITOR.md)；部署後入口為 `https://mohjj0206.github.io/daily-crypto-podcast/book-deep-dive-editor/`。每集可獨立管理圖片、旁白錨點、顯示秒數與版面設定，不必手動編輯 JSON。

- 獨立 Workflow：`.github/workflows/book_deep_dive.yml`。新集數完整逐字稿提交後會自動觸發 `.github/workflows/book_deep_dive_asset_curation.yml`，逐段搜尋／驗證素材並寫入該集 manifest；編輯器亦提供「自動補齊缺少素材」按鈕，可手動補跑。
- 全系列書籍目錄：`episodes/catalog.json`；每本書的研究、企劃與雙主持人逐字稿統一存放於 `episodes/<episode_id>/`。Episode ID 由書名自動產生，Workflow 與素材編輯器均依書名選集。
- 前置驗證會檢查來源 URL、主張來源對應、六幕完整性、雙主持人互動與 4,500～6,500 字元口播。
- 渲染時將腳本與預製分鏡放進暫存工作目錄，呼叫既有 Mini Story 媒體引擎；不覆寫 `CHATGPT.TXT`、`CHATGPT_MINI_STORY.json` 或 Mini Story Release。
- 影片、字幕、縮圖、章節時間戳與 QA 輸出至 `book_deep_dive_output/<episode_id>/`，不會覆蓋其他書籍。預設 TEST_MODE=true、YouTube 上傳關閉；正式上傳必須另外關閉測試模式並明確啟用。
- 詳細規格見 [好書深潛製片規格](docs/BOOK_DEEP_DIVE_PRODUCTION.md)。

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

使用 Python 3.11。一般製片核心相依套件集中於 `requirements.txt`；NotebookLM 問答／Studio 與 PDF 轉換的選用相依套件獨立放在 `requirements-notebooklm.txt`；獨立 YouTube 發布流程使用較精簡的 `requirements-youtube.txt`。

本機驗證：

```bash
python -m pip install -r requirements.txt
python -m py_compile build_and_upload.py build_minimal_story.py build_special_topic.py
python -m unittest discover -s tests -v
```

需要瀏覽器錄製時，依環境安裝 Playwright Chromium；需要輸出影片時，需另備 FFmpeg 與 CJK 字型。渲染期間產生的頭像合成 PNG 與本機測試快取已列入 `.gitignore`，不應當作來源素材提交。

## 使用技術與執行環境

本專案以 **GitHub Actions 為自動化執行平台**，使用 Python 串接市場資料、AI 腳本生成、語音／字幕、動態投影片、影片合成及 YouTube 發布。正式製片工作統一使用 GitHub Container Registry（GHCR）中的共用 Docker 執行環境，避免每次工作重複安裝大型依賴。

### 核心語言、平台與工具

| 類別 | 技術／軟體 | 在本專案中的用途 |
|---|---|---|
| 程式語言 | Python 3.11 | 製片流程、資料整理、AI 串接、影片處理與自動化 |
| 自動化／CI | GitHub Actions | 排程製片、手動工作流程、測試、發布及快取 |
| 版本控制 | Git、GitHub CLI（gh） | 程式版本管理、Release／素材流程及 CI 操作 |
| 容器 | Docker、Docker Buildx | 建置一致的正式製片環境 |
| 容器映像倉庫 | GitHub Container Registry（GHCR） | 保存 production 執行映像 |
| 瀏覽器自動化 | Playwright、Chromium | 投影片瀏覽器渲染、動畫與畫面擷取 |
| 影片／音訊處理 | FFmpeg | 影片編碼、剪接、音訊混合及輸出 |
| 圖像處理 | Pillow、Matplotlib | 圖片、圖表與視覺素材產生 |
| 中文文字處理 | OpenCC（opencc-python-reimplemented）、Noto CJK Fonts | 繁簡中文轉換及中日韓字型顯示 |
| 機器學習／視覺 | PyTorch、torchvision、OpenCLIP | 視覺模型與素材相關處理 |
| 語音辨識 | faster-whisper | 語音辨識／逐字稿相關處理 |
| JavaScript 執行環境 | Node.js 22 | GitHub Copilot CLI 等工具執行環境 |
| AI CLI 備援 | GitHub Copilot CLI（選用） | AI 文字生成備援，不是每次製片的必要服務 |

### Python 套件

一般製片核心工作使用 `requirements.txt`：

- `feedparser`：RSS 新聞來源解析。
- `Pillow`：圖片處理。
- `matplotlib`：圖表繪製。
- `opencc-python-reimplemented`：中文簡繁轉換。
- `playwright`：瀏覽器自動化與 Chromium 控制。

NotebookLM 自動問答與 Studio 簡報是選用功能，正式 Production image 另外安裝 `requirements-notebooklm.txt`（`notebooklm-py`、`PyMuPDF`）。單元測試不安裝這組額外套件，避免把非必要的 NotebookLM SDK 與 PDF 工具帶進一般驗證環境。
- `google-api-python-client`、`google-auth-oauthlib`：Google／YouTube API 與 OAuth。

正式 production image 另外安裝以下固定版本的運算與語音／視覺套件：

- `torch==2.5.1`（CPU 版本）
- `torchvision==0.20.1`
- `open_clip_torch==2.32.0`
- `faster-whisper==1.1.1`

獨立 YouTube 發布工作使用 `requirements-youtube.txt`，包含 YouTube API 所需的 Google API／OAuth 套件，避免為單純發布流程安裝整套大型製片依賴。

### AI、資料來源與外部服務

| 服務／技術 | 用途 | 備註 |
|---|---|---|
| Google Gemini API | 主要 AI 腳本與內容生成服務 | 受 API 額度及服務狀態影響 |
| OpenRouter | AI 模型備援路由 | 需設定對應 API Key；可用模型依供應商而異 |
| GitHub Copilot CLI | 選用的 AI 備援方案 | 需設定 `COPILOT_GITHUB_TOKEN`；未設定時不會使用 |
| RSS | 新聞與資訊來源 | 由程式訂閱及解析各來源 Feed |
| Alternative.me | Crypto Fear & Greed Index | 作為市場情緒資料來源 |
| Binance Public Market Data API | 加密貨幣行情／K 線資料 | 使用公開市場資料端點 |
| Pixabay API | B-roll 影片／圖片素材搜尋 | 需設定 `PIXABAY_API_KEY` |
| YouTube Data API／YouTube Analytics API | 影片上傳、頻道資料及成效分析 | 透過 OAuth 授權；分析功能使用唯讀權限 |

外部服務的可用性、API 額度及免費方案可能變動；實際啟用項目以 GitHub Actions Secrets 與 Workflow 設定為準。未設定選用服務的金鑰時，對應功能可能停用或改走備援，不代表需要把所有服務全部安裝在個人電腦。

### 正式執行環境（Docker）

正式製片映像定義於根目錄的 `Dockerfile`，目前以 `python:3.11-slim-bookworm` 為基礎，包含：

- Python 3.11 與專案 Python 套件。
- CPU 版 PyTorch、torchvision、OpenCLIP、faster-whisper。
- Playwright Chromium 與必要 Linux 瀏覽器執行函式庫。
- FFmpeg、Noto CJK 字型。
- Git、GitHub CLI、OpenSSL。
- Node.js 22、GitHub Copilot CLI。

映像由 `.github/workflows/build-production-image.yml` 建置並發布至 GHCR。每日晨報、Mini Story、單幣／教學專題等正式製片 Workflow 使用：

`ghcr.io/mohjj0206/daily-crypto-podcast:production`

映像只保存執行環境與依賴，不包含專案原始碼、API 金鑰、YouTube Token、DCA 帳本、製片學習紀錄或媒體素材；Workflow 會在執行時 checkout 指定版本的程式碼，並安全注入所需 Secrets。

### 本機開發需要安裝什麼？

若只要閱讀程式、修改 Python、執行一般單元測試，建議安裝：

1. Git
2. Python 3.11
3. 專案 Python 套件（`python -m pip install -r requirements.txt`）

若要在本機完整測試影片製作，再額外準備：

- FFmpeg
- Playwright Chromium（`python -m playwright install chromium`）
- Noto CJK 或其他支援繁體中文的字型
- PyTorch／torchvision、OpenCLIP、faster-whisper（正式 Docker 環境已包含）

若只執行 GitHub Actions 正式製片，不必在個人電腦另外安裝 Docker、Node.js、FFmpeg、Chromium 或上述機器學習套件；這些執行依賴已由 production container 提供。若要自行建置或測試 production image，才需要 Docker 與 Buildx。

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
