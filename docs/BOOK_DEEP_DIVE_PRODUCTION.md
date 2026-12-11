# 好書深潛｜Book Deep Dive 製片規格

## 目標

好書深潛是一條獨立節目產線，以一本書作為入口，結合作者觀點、可查證的歷史資料、人物故事與今日產業延伸。它不是逐章朗讀，也不是把書籍摘要拉長。

第一集：
- 中文書名：《加密貨幣之王：從矽谷到華爾街，虛擬貨幣如何顛覆金融秩序》
- 原文書名：Kings of Crypto: One Startup's Quest to Take Cryptocurrency out of Silicon Valley and Onto Wall Street
- 作者：Jeff John Roberts
- 出版社：Harvard Business Review Press
- 出版日期：2020-12-15
- 主要敘事主線：Coinbase 的創業與成長，以及加密貨幣產業和主流金融的磨合。


## 新增書籍的強制自動化作業入口

**每次新增一本書或建立新的 Book Deep Dive 集數前，必須先閱讀並依照 [《幣看深潛》Book Deep Dive 自動化製作作業規範](BOOK_DEEP_DIVE_AUTOMATION_PLAYBOOK.md) 執行。** 該文件定義從原始企劃、頻道化雙主持人腳本、段落級自動素材策展、Repository 寫入、編輯器載入、人工修改保護，到正式 Workflow 與 QA 的完整流程及驗收清單。不可只提供手動搜尋關鍵字就宣稱已完成自動匹配；每次開始前也必須核對實際程式功能，清楚揭露尚未實作的環節。

## 檔案契約

| 檔案 | 用途 |
|---|---|
| `episodes/catalog.json` | 全系列書籍目錄、EP 編號與 Episode ID 對照 |\n| `episodes/<episode_id>/BOOK_DEEP_DIVE_SUBJECT.TXT` | 本集企劃指示 |
| `episodes/<episode_id>/BOOK_DEEP_DIVE_RESEARCH.json` | 書籍資料、可追溯來源、主張及事實界線 |
| `episodes/<episode_id>/BOOK_DEEP_DIVE_SCRIPT.TXT` | 完整雙主持人口播逐字稿 |
| `episodes/<episode_id>/BOOK_DEEP_DIVE_PACKAGE.json` | 由 preflight 依逐字稿確定性產生的 renderer package |
| `episodes/<episode_id>/BOOK_DEEP_DIVE_PRECHECK.json` | 口播字數、章節、來源及角色互動驗收 |
| `book_deep_dive_output/<episode_id>/` | 本集影片、字幕、縮圖、章節 metadata 與 QA 報告 |

研究資料與口播稿分離。研究附錄不會自動念出；只有腳本中的主持人對白會進入 TTS。

## 編輯規則

1. 先確認書名、作者、版本、出版社、出版日期及可取得的目錄資訊。
2. 區分「作者在出版時寫下的觀點」、「可查證的歷史事實」與「出版後的更新」。
3. 每個重要事實主張必須連到研究來源；來源不足時標記未知，不自行補造。
4. 以摘要、轉述、評論和延伸分析為主，不大量複製書籍原文或逐章重述。
5. 以太喵與比特汪都要有實質分析、質疑與互動；角色梗服務於內容，不可犧牲研究密度。
6. 「書本簡介」至少 300 字元、4 段主持人口播；六個主章節每幕至少有 500 字元實際口播。
7. 口播字元範圍由每集 `BOOK_DEEP_DIVE_RESEARCH.json` 的 `editorial_policy.narration_target_chars` 決定；該欄位可作目標，不得當成片長上限。實際片長以 TTS 合成秒數及 FFprobe 成片秒數驗收，僅檢查是否達 10 分鐘下限。
8. 不得以重複台詞、靜音、空白畫面或無意義停頓填滿片長。

## 統一集數資料架構

唯一目錄為 `episodes/catalog.json`。EP01、EP02 已統一位於 `episodes/crypto_king/`、`episodes/crypto_politics/`；新集數透過 `python scripts/book_deep_dive_catalog.py --register-title "書名" --original-title "Original Title" --author "作者"` 建立。程式依書名產生穩定 Episode ID：英文書名轉小寫 slug；純中文書名使用書名 SHA-256 指紋。並自動建立本集腳本、研究資料與素材目錄。

每集固定資料位置：
- `episodes/<episode_id>/BOOK_DEEP_DIVE_SUBJECT.TXT`
- `episodes/<episode_id>/BOOK_DEEP_DIVE_RESEARCH.json`
- `episodes/<episode_id>/BOOK_DEEP_DIVE_SCRIPT.TXT`
- `episodes/<episode_id>/BOOK_DEEP_DIVE_PACKAGE.json`（自動產生）
- `episodes/<episode_id>/BOOK_DEEP_DIVE_PRECHECK.json`（自動產生）
- `assets/book_deep_dive/<episode_id>/assets.json` 與本集素材
- `book_deep_dive_output/<episode_id>/`（影片、字幕、QA、metadata）

EP 編號、書名與 Episode ID 只由 catalog 管理。製片器不得再為 EP01／EP02 寫特殊路徑分支；所有輸出與清理只作用於目前集數目錄。根目錄舊版 EP01 腳本／研究檔保留作歷史副本，不再作為製片輸入。

## Workflow

入口：`.github/workflows/book_deep_dive.yml`

1. 研究與腳本 preflight：來源 URL、主張來源對應、章節、角色互動、字數及 SHA-256。
2. 使用暫存工作目錄，將本集腳本轉成 Mini Story 相容的預製分鏡資料。
3. 呼叫既有 `build_minimal_story.py`，共用 TTS、雙主持人、B-roll、Revideo、字幕、FFmpeg 與既有場景 QA。
4. 把產物複製到 `book_deep_dive_output/<episode_id>/`，不覆寫 Mini Story 原稿、JSON、Release 或根目錄產物。
5. TTS 全部合成後先檢查實際語音秒數（扣除品牌片頭片尾預留時間）；未達本集研究資料設定的語音範圍時，在昂貴的 Revideo／Playwright 場景渲染前停止。
6. FFprobe 檢查影音串流及成片時間；正式成片只設 10 分鐘最低下限。`editorial_policy.target_minutes` 是 15–20 分鐘的製作目標：超過 20 分鐘不直接失敗，改走拆集邏輯（見下方片長與拆集政策）。TTS 實測與 FFprobe 都必須通過最低時長、音畫與視覺 QA。
6. 執行 Visual Quality 2.0；失敗不得發布。
7. YouTube 上傳預設關閉。必須同時關閉 TEST_MODE、明確開啟上傳，並通過影片與視覺 QA；上傳隱私預設 unlisted。

## 片長與拆集政策（2026-12-11 起）

- 每集目標片長 15–20 分鐘（`editorial_policy.target_minutes` 為 20，範圍 `[15, 20]`）。
- 腳本超過 20 分鐘目標時，`scripts/book_deep_dive.py` 的 `split_book_episode()` 依六幕結構在幕與幕之間拆成上下集：上集保留原開場與【書本簡介】、以下集預告收尾；下集以【上集回顧】開場、原結尾收尾；各集標題加（上）／（下）後綴，章節各自完整，下集不直接從中間開始。`--split-plan` 可只印拆集計畫。
- 集數解析走 `resolve_workflow_episode_label()`（episode_id／EP 編號標籤／書名皆可）；Workflow 選項含 EP01、EP02、EP03，EP03 以後不再選不到。

## 發佈間隔政策（2026-12-11 起）

- 每月 1 集：做完先存預覽 Release，隔週再發下一集，不要同一天連發。
- `scripts/book_deep_dive.py` 的 `check_publish_interval()` 讀取 `book_deep_dive_publish_log.json`（輕量記錄檔，不寫進 history_db）；7 天內已有 Book Deep Dive 發佈時，`publish()` 改存預覽標記（`BOOK_DEEP_DIVE_PREVIEW_ONLY.json`）、不上傳 YouTube，並印出原因；成功發佈後由 `record_publish()` 寫入記錄。

## 共用引擎與隔離

- 共用：TTS、主持人動畫、字幕、B-roll、分鏡渲染、FFmpeg 合成、ASR／視覺 QA。
- 獨立：書籍研究格式、腳本格式、節目 metadata、輸出資料夾與 Workflow。
- Mini Story 既有輸入檔及 Release 不會被 Book Deep Dive 取代。
- 渲染工作目錄使用暫存資料夾；資產、快取與歷史資料複製到隔離工作區，避免本集製作回寫既有節目資料。

## 固定章節：書本簡介

每集片頭／開場結束後，必須先出現獨立的「書本簡介」章節，再進入第一幕。這不是片頭口播的重複，也不可併入第一幕。內容至少包含：中文書名與原文書名、作者、出版社、出版日期（以研究資料核實）、作品類型、核心主題與內容範圍、適合讀者及不涵蓋的內容。出版後事件要明確標示為延伸更新。

逐字稿必須使用獨立標記「【書本簡介】」，至少 4 段雙主持人口播、300 字元。此段會成為正式分鏡／章節，方便後續放入作者照片、書籍封面和出版資訊。缺少此段時 preflight 必須直接失敗，不能默默略過。

## 第一集內容架構

0. 書本簡介（片頭後、第一幕前，固定必備）
1. 金融危機之後，為什麼矽谷開始重新想像貨幣？
2. Brian Armstrong 與 Coinbase，讓一般人也能買到比特幣
3. 草莽時代的代價：安全、託管與信任危機
4. 從比特幣到 ICO 熱潮：市場繁榮如何變成泡沫？
5. 華爾街與監管走進來：Coinbase 如何成為金融入口？
6. 讀完這本書，我們今天應該帶走什麼？

## 發布前必須確認

- 成片時間符合 Workflow 選定的範圍。
- 主片、音軌、字幕及縮圖均存在且非空。
- Visual Quality 2.0 通過。
- 章節時間戳取自實際播報視覺時間軸，不以企劃預估時間冒充實際時間。
- 描述欄保留書籍資料與研究來源。
- Shorts 為可選輸出；Shorts 失敗不應推翻已通過的主片。


## 自訂圖片素材與旁白時間軸

每集可透過[視覺素材網頁編輯器](BOOK_DEEP_DIVE_ASSET_EDITOR.md)管理圖片與 MP4 影片。素材與設定依 `assets/book_deep_dive/<episode_id>/` 分集保存；EP01、EP02 與未來集數均使用相同的分集素材結構。支援 JPG/JPEG、PNG、WebP 圖片（每張最多 10 MB）及 MP4 影片（每段最多 25 MB）；每集最多 30 筆視覺素材。建議圖片寬度至少 1280px，影片採用 H.264 MP4。

範例：

```json
{
  "schema_version": 1,
  "episode_id": "crypto_king",
  "assets": [
    {
      "id": "coinbase_clip",
      "file": "assets/book_deep_dive/crypto_king/coinbase_clip.mp4",
      "anchor_text": "加密貨幣之王",
      "chapter": 1,
      "duration_seconds": 8,
      "media_type": "video",
      "source_start_seconds": 3,
      "source_end_seconds": 11,
      "position": "right",
      "fit": "contain",
      "motion": "evidence"
    }
  ]
}
```

欄位：`id` 是本集唯一識別碼；`file` 必須位於 `assets/book_deep_dive/`；圖片依副檔名辨識，影片限 MP4；`anchor_text` 是逐字稿中的唯一旁白片語；`chapter` 以 0 代表書本簡介、1～6 代表六個主章節；`duration_seconds` 預設 8 秒、允許 0.5～180 秒；影片另可用 `source_start_seconds`／`source_end_seconds` 指定原始 MP4 的取用區間；`start_seconds` 可選，指定該幕開始後幾秒顯示；`position` 支援 right/left；`fit` 支援 contain/cover；`motion` 支援 timeline、process、comparison、data、evidence、focus。

**定位規則：** anchor_text 必須唯一對應一幕，否則 preflight 直接失敗。預設起始時間依錨點在該幕旁白中的字元比例估算；如需精確調整，使用 start_seconds（相對於該幕開始，不是整支影片的絕對秒數）。由於 TTS 語速與停頓不同，字元比例是估算，正式成片仍應預覽確認。

手動素材優先於該幕自動 Pixabay B-roll；影片播放時強制靜音，避免蓋過主持人口播。沒有指定手動素材的場景維持原有素材流程。圖片及手動影片以側邊視覺面板呈現，不覆蓋字幕與底部主持人區域。

### 共用 Cache 素材庫選材

Book Deep Dive Editor 可直接選取已收錄於 `assets/media_library/` 的 Pixabay 影片與照片。每筆設定以 `library_asset_key`（素材 SHA-256 前 32 位）引用素材，不複製原始檔到 Repository，也不把素材原檔提供給 GitHub Pages。素材索引 artifact 只包含授權合格素材的 metadata 與低解析度預覽圖。

製片 preflight 會重新查詢解密後的素材庫 catalog，確認 `auto_reuse`、授權狀態、媒體類型、檔案路徑及 SHA-256；渲染工作區沿用已還原的素材檔案，不重新呼叫 Pixabay、不重新下載。素材不存在、授權狀態不允許或雜湊不符時直接失敗，不會靜默替換素材。

素材清單由 `Collect Pixabay B-roll Assets` workflow 產生 `media-library-index` artifact；編輯器需要 Repository Contents Read/Write 與 Actions Read-only 的 Fine-grained Token。原始素材仍只存於加密 Actions Cache，受既有容量與保留期限限制。

### 影片來源策略：Pixabay URL 優先，自備 MP4 備用

每筆影片素材可擇一使用：
1. `source_url`：Pixabay 影片頁面網址，例如 `https://pixabay.com/videos/reading-list-at-library-library-book-122230/`。只把 URL、影片 ID 與定位設定存入 `assets.json`；不將 MP4 提交至 Git。
2. `file`：自備 MP4 相對路徑，檔案才會存在 Repository，限每段 25 MB。

Pixabay URL 由 `scripts/pixabay_manual_video.py` 驗證網域及影片 ID，再使用 `PIXABAY_API_KEY` 呼叫官方 `/api/videos/?id=<video_id>` 精確取得該影片。metadata cache TTL 為 24 小時；影片本體預設下載 medium MP4 至 Book Deep Dive 暫存 workspace，僅供 FFmpeg／Revideo 本次渲染，Workflow 結束後清除。不得寫入 Repository、Release 或長期資產庫。原始影片下載限制 300 MB，超限或 API 無法取得時應明確失敗，不得靜默改用其他影片。

兩種影片來源共用 `anchor_text`、`chapter`、`duration_seconds`、`source_start_seconds`、`source_end_seconds`、`position`、`fit`。成片一律靜音。Pixabay URL 素材保留 `source_url` 作來源追溯，並將 Pixabay ID、創作者、解析度及授權資訊寫入 precheck audit。

Pixabay manifest 範例：

```json
{
  "id": "library_reading_clip",
  "source_url": "https://pixabay.com/videos/reading-list-at-library-library-book-122230/",
  "media_type": "video",
  "anchor_text": "圖書館的閱讀清單",
  "chapter": 1,
  "duration_seconds": 8,
  "source_start_seconds": 2,
  "source_end_seconds": 10,
  "position": "right",
  "fit": "contain"
}
```

自備 MP4 manifest 則保留原本的 `file` 欄位，不填 `source_url`。

操作步驟：開啟網頁編輯器、連接具 Contents read/write 權限的 Fine-grained Token、選擇 Episode ID、上傳與定位圖片／影片、保存本集設定，再執行安全測試（test_mode=true 且關閉 YouTube upload），查看 `BOOK_DEEP_DIVE_PRECHECK.json` 的 `manual_image_audit` 並預覽成片。未設定圖片時，流程維持原狀。詳見[編輯器操作與安全說明](BOOK_DEEP_DIVE_ASSET_EDITOR.md)。
