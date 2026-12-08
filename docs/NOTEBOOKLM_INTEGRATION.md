# NotebookLM（Gemini Notebook）整合

本專案以 Google 官方 **Gemini Notebook API（NotebookLM）Public Preview** 同步當集研究包與來源，再以 `notebooklm-py==0.8.7` 的 NotebookLM Web 介面取得引用式問答與 Studio Slide Deck。自動製片目前接入 Daily 與 Mini Story；Special Topic 不應被視為已完成同等的自動問答／Studio 視覺交接。

## 目前整合範圍

- GitHub Actions 手動流程：**NotebookLM Research Sync**
- 自動讀取：
  - Daily / Special Topic：`CHATGPT.TXT`
  - Mini Story：`CHATGPT_MINI_STORY.json`
- 從研究稿中擷取最多 25 個唯一網址。
- 可在 Actions 執行時額外輸入網址（每行一個）。
- 將整份研究稿包裝成 Markdown 來源，並將參考網址逐一加入 NotebookLM。
- 依既有來源網址與研究包 SHA-256 名稱去重，避免每次重複灌入。
- 匯出同步報告，記錄新增、略過、失敗及來源處理狀態，並在 Actions 執行摘要附上可直接貼入 NotebookLM 的研究指令。

**重要能力邊界：** NotebookLM 公開預覽 API 目前提供 Notebook／Source 管理，尚不能透過 API 自動提問或讀取 NotebookLM 的回答。因此正式製片不會假稱 Gemini 報告是 NotebookLM 的回答。

## Daily 與 Mini Story 正式製片整合

採用雙軌設計：

1. **官方 Notebook API**：使用既有 OAuth Secrets 將當集研究包及最多 25 個參考網址同步至指定筆記本，並輪詢來源狀態。只將當集研究包及其參考來源的 source IDs 傳給問答模組，避免把其他集數的舊來源混入本集研究。
2. **NotebookLM 問答**：以固定版本 `notebooklm-py==0.8.7` 透過非官方、未文件化的 NotebookLM Web 介面提問，取回回答與來源引用。這是實驗性整合，Google 可隨時變更內部介面；遇到登入失效、限流或介面變更時會標示失敗，不會假裝已取得 NotebookLM 答案。

- **Daily**：先同步當集資料，待來源可用後向 NotebookLM 提問，取得有引用的研究報告；若 NotebookLM 未設定或失敗，才回退到既有 Gemini Provider。報告會清楚標示實際使用的提供者。
- **Mini Story**：以 `CHATGPT.TXT` 作為唯一原稿來源，將當集研究資料同步後向 NotebookLM 提問；結果只作旁證、引用及編輯核對，另保留數字／日期確定性比對。Mini Story 不使用 Gemini 改寫旁白；NotebookLM 不得改寫、縮短、覆蓋已核准的 JSON 旁白。
- **影片不中斷**：來源處理輪詢有時間上限；NotebookLM 或 Gemini 研究服務失敗只會產生降級報告，不會阻止 TTS、字幕、簡報、B-roll、影片合成或 YouTube 上傳。
- **可稽核輸出**：正式製片的研究 JSON/Markdown 報告記錄來源同步狀態、問答提供者、NotebookLM 回答、來源引用及失敗原因（不含認證內容）。獨立連線檢查 Artifact 僅保存脫敏的狀態、引用數及 Research Contract 品質檢查結果，不保存完整回答或任何 Cookie。Mini Story 另記錄原稿比對結果；Daily 與 Mini Story 都會輸出 `notebooklm_visual_usage_*.json`，區分 Studio 頁「已配對」與「實際被最終場景選用」。
- **獨立驗證**：新增 GitHub Actions → **NotebookLM Connection Check**，不需要製作影片即可同時驗證官方 Notebook API OAuth／來源讀取，以及 NotebookLM Web 問答與引用回傳；只通過其中一條認證路徑，不代表正式製片已可使用 NotebookLM。

### 必要的新增 GitHub Secret：`NOTEBOOKLM_AUTH_JSON`

既有的 Google OAuth refresh token 只能供官方 Notebook API 使用，不能直接當成 `notebooklm-py` 的 Web 登入憑證。問答模組另外需要 NotebookLM 登入後的 browser storage-state JSON。

1. 在自己的電腦安裝：`python -m pip install "notebooklm-py[browser]==0.8.7"`。
2. 執行：`notebooklm login`，在開啟的瀏覽器登入存放該筆記本的 Google 帳號。
3. 登入完成後，找到 `storage_state.json`。Windows 預設位置通常是 `%USERPROFILE%\\.notebooklm\\profiles\\default\\storage_state.json`；其他作業系統通常是 `~/.notebooklm/profiles/default/storage_state.json`。
4. 將該檔案的**完整 JSON 內容**存入 GitHub Repository → Settings → Secrets and variables → Actions → New repository secret，名稱為 `NOTEBOOKLM_AUTH_JSON`。
5. 執行 Actions → **NotebookLM Connection Check**。成功回傳結構化回答與引用後，Daily／Mini Story 才會啟用 NotebookLM 問答；未設定時仍維持官方來源同步與原有 fallback。

**重要安全限制：** `storage_state.json` 含有可登入 Google 帳號的 session cookies，必須視同帳號憑證。只能放在 GitHub Actions Secret；不可貼到 ChatGPT、Issue、PR、日誌、Artifact 或程式碼。不要使用 `master_token.json`，它的權限更高，可能等同帳號級憑證。Browser session 可能在數天至數週後失效；失效時請在本機重新登入並更新 Secret。程式不會輸出或保存 Secret 內容。

**誠實標示：** 只有 `notebooklm_query.status=success` 且 `research_provider=notebooklm_py` 才代表該集確實取得 NotebookLM 結構化回答；Gemini fallback、原稿字串比對及來源同步都不會被冒稱為 NotebookLM 問答。

## 研究整理規格與影片實際取用（Research Contract 3.0）

NotebookLM 不會只收到「幫我摘要」這種泛用指令。正式問答會帶入固定的《幣看深潛》研究規格，要求依序完成：

1. **來源盤點**：來源類型、發布日期、涵蓋期間、是否為同一原始稿的轉載。
2. **事件重建**：依時間排序事件，整理背景、參與者及事件關係。
3. **證據核對**：重要數字附單位、日期／期間、統計口徑與來源；列出來源衝突及資料缺口。
4. **深度分析**：發生什麼、為何重要、影響傳導路徑、替代解釋與結論限制。
5. **編輯轉譯**：提出 3～5 個可用於節目的角度，並標示適合轉成數據、比較、時間線、流程或引言的視覺形式。
6. **反方檢查**：列出反證、不能當成事實的主張、替代情境及後續追蹤指標。

研究輸出採 Research Contract 3.0 JSON，包括 `source_inventory`、`event_timeline`、`evidence_facts`、`analysis`、`source_conflicts`、`claims_to_verify`、`editorial_recommendations`、`alternative_scenarios`、`do_not_state_as_fact` 與 `watchlist`。資料不足時必須回傳空陣列或「無法確認」，不可補造內容。

### 研究成果如何進入影片

- **Daily**：`build_and_upload.py` 將研究結果、實際提供者、引用與品質診斷一起交給 `script_writer.py`。總編輯提示會把研究成果用於選題、事件脈絡、數據比較、反方解釋、後續觀察及視覺證據規劃；每項重要主張仍須回到當日原始資料或可辨識引用核對。研究報告不是直接貼上投影片，也不會覆蓋行情即時數據。
- **Mini Story**：研究結果只保存為研究旁證與核對報告，並與既有口播數字／日期的確定性比對並列。**不會改寫、縮短、重排或覆蓋核准旁白**，也不會因 NotebookLM 回答而改變原有角色對話。這不是 Gemini fallback 遺漏，而是刻意保持核准稿不被執行期模型改寫。
- **失效降級**：NotebookLM 不可用時，Daily 可回退既有 Gemini 研究輔助；Mini Story 保留確定性來源比對。研究服務不作為影片渲染、字幕、TTS、B-roll 或上傳的硬性依賴。

### 可量化的研究品質診斷

新增 `scripts/notebooklm_quality.py`，以程式檢查研究報告是否具備必要欄位、核心問題、證據項目、證據來源標示及 NotebookLM 引用物件。輸出 `research_quality.score`（0–100）、`status`（pass／review）、檢查明細與待改善項目。

**分數只衡量結構完整度與可追溯性，不代表內容已被證實為真，也不是投資判斷。** 缺少引用或 evidence source 的報告會標示 review；不會因分數低而阻止影片製作。Daily 的研究品質、實際研究提供者及引用數會交給腳本編輯並寫入報告，方便事後追查。

## NotebookLM Studio 簡報素材（Daily／Mini Story）

當且僅當本集 NotebookLM 問答成功（結構化 JSON 且有來源引用）時，正式製片會再嘗試使用既有 `notebooklm-py==0.8.7` 產生 Studio Slide Deck，等待生成完成並下載 PDF。這是獨立的可選素材支線，不會取代研究報告或既有投影片引擎。

處理步驟：
1. 使用本集同步後的 source IDs 產生繁體中文 Studio 簡報，避免混入其他集數的來源。
2. 以 PyMuPDF 將 PDF 每頁轉成 PNG，並擷取每頁文字。
3. 將每頁文字與 Daily 的各張 `visual_slides`，或 Mini Story 的各幕標題、畫面重點及口播內容做確定性文字比對。
4. 只有達到最低相似度、且頁面圖片存在的配對才會附加到該幕；每張 Studio 頁最多使用一次。
5. 相容版型以側邊視覺面板呈現，保留原本標題、資訊、字幕與主持人角色。真實 B-roll 仍優先；Studio 頁只作為沒有適合 B-roll 時的圖片備援。
6. PDF、頁面 PNG、頁面／場景配對分數與 Studio 狀態會保存到 Actions Artifact，供事後檢查。

**重要保護：**
- 不會把 NotebookLM 的整份簡報直接當成影片，也不會把 Studio 頁覆蓋在原有字幕、角色或動畫上。
- Mini Story 的核准旁白、對話順序、角色梗與情緒標記完全不交給 NotebookLM 改寫。
- Daily 的既有數據圖表與專用版型不會被 Studio 圖片取代。
- B-roll 命中時仍由原本的 B-roll 流程優先使用；沒有高相關 Studio 頁時維持原有畫面。
- Studio 生成、PDF 解析或圖片轉換失敗只記錄降級狀態，不阻止原本影片製作與上傳。
- Studio 生成只在 NotebookLM 問答真正成功時啟動；Gemini fallback 不會冒稱為 NotebookLM Studio 成果。

### Studio 實際畫面選用規則

**實際畫面選用規則（2026-12-07 修正）：**
- Mini Story 的 Studio 配對資訊必須從 `story["slides"]` 傳遞到 `build_pages()` 的實際渲染頁；中間轉換不得丟棄圖片路徑、頁碼、配對分數或 SHA-256。
- Daily／Mini Story 均採「已驗證且相關的 Pixabay B-roll 優先；沒有 B-roll 才選用已配對的 NotebookLM Studio 頁；否則使用原生動態簡報」。原生圖表不會被 Studio 頁取代。
- Studio 頁的 SHA-256 會納入場景快取識別，避免同一路徑的新簡報被舊場景快取遮蔽。
- `notebooklm_visual_usage_daily.json` 與 `notebooklm_visual_usage_mini_story.json` 會列出配對幕數、實際使用幕數及未使用原因；它們才是檢查 Studio 是否進入影片場景的依據。只有 Studio PDF 或 `matched_scene_count`，不能宣稱最終影片已使用 Studio 頁。

### Studio 執行控制

- `NOTEBOOKLM_STUDIO_SLIDES_ENABLED`：預設啟用；設為 `false` 可暫停 Studio 生成，既有 NotebookLM 研究問答仍可使用。
- `NOTEBOOKLM_STUDIO_SLIDES_TIMEOUT`：Studio 生成等待秒數，預設 480 秒，允許範圍 90～900 秒。
- 需要有效的 `NOTEBOOKLM_AUTH_JSON`、`NOTEBOOKLM_NOTEBOOK_ID`，以及本集成功同步的 source IDs。
- 若 NotebookLM 尚未完成真實帳號連線驗證，程式不會偽造 Studio 成功；Studio 狀態會明確標記 skipped／unavailable。

Studio 仍透過 notebooklm-py 的非官方、未文件化 Web API 操作；Google 可能變更介面或限制使用。這條支線採 bounded wait 與 fallback，不能視為 Google 官方 API 的穩定承諾。


#### 免費優先的紀錄片式視覺驗證

第一階段不呼叫付費圖片生成 API，也不把靜態 AI 圖片當成視覺升級的主要驗證。Visual Director 會依整段分鏡安排 hook、context、tension、mechanism、evidence、counterpoint、payoff 等敘事角色，為每幕選擇適合的原生版型與鏡頭運動。Daily 與 Mini Story 的渲染根節點會攜帶敘事角色及視覺節拍，交由共用動態引擎執行差異化的標題、流程、數據及對照揭露。

素材選用採情境式優先：一般敘事幕先用通過相關性驗證的免費 B-roll，沒有合格 B-roll 時才使用配對的 NotebookLM Studio 頁作側邊視覺，最後才回到原生動態版型；原生圖表與需要精確呈現的數據幕仍由原生圖表優先，不會被 Studio 圖片覆蓋。不得要求付費圖片 API。視覺導演報告額外記錄版型多樣性、敘事角色分布、鏡頭運動分布及相鄰版型重複警告。這些指標是診斷資訊，不取代實際影片的可讀性、聲畫同步及畫面品質檢查。

### 視覺導演與動態呈現

Daily 與 Mini Story 在核准腳本／分幕完成後，會執行 `scripts/visual_director.py`。此模組只為每幕附加 `visual_direction` 與 `notebooklm_motion` 中繼資料，描述敘事角色、核心訊息、視覺類型與動態意圖；不修改旁白、對話順序、數字、字幕或角色提示。

目前完整的 Studio 視覺頁與 Visual Director 敘事角色／節拍交接，已接入 Daily Main 與 Mini Story Main。Daily Shorts 和 Mini Story Shorts 使用獨立直式渲染器，並未宣稱使用 NotebookLM Studio 頁或完整主片 Visual Director 契約。

- 時間線：畫面由左至右揭露。
- 流程：由上至下揭露。
- 比較：由中央向兩側展開。
- 數據：由下而上揭露。
- 證據：清晰淡入。
- 核心觀點：聚焦揭露。

NotebookLM 頁面只在成功配對且原始 B-roll 不優先顯示時作為輔助面板。動畫作用在面板遮罩，不對整張簡報做無意義放大，也不裁切投影片上的數據與文字。既有口播重點、原生圖表與逐句 reveal 繼續由影片引擎依 TTS 時間軸控制。

場景配對採頁面文字覆蓋率、場景標題覆蓋率與場景上下文覆蓋率的加權分數；報告會保留分項分數，方便追查錯配。每張 Studio 頁最多使用一次。每日與 Mini Story 的 Actions Artifact 另保存 `visual_direction_daily.json` 或 `visual_direction_mini_story.json`。

**輸出範圍說明：** 上述 NotebookLM Studio 頁與 Visual Director 敘事角色／節拍目前接入 Daily Main 與 Mini Story Main。Daily Shorts 使用獨立短影音渲染器，Mini Story Shorts 使用直式精華版型；兩者不宣稱使用 NotebookLM Studio 頁或完整的主片 Visual Director 分鏡。


## Google 帳號與 OAuth 設定

目前 API 為 Public Preview，官方文件指出此預覽支援個人 Google 帳號；Google Workspace 帳號尚未支援。

1. 使用預計存放筆記本的個人 Google 帳號，先登入 [NotebookLM](https://notebooklm.google.com/) 並建立一個專用筆記本，例如「幣看深潛｜加密貨幣研究資料庫」。
2. 在 [Google Cloud Console](https://console.cloud.google.com/) 建立或選擇一個 Google Cloud Project。
3. 啟用 **Gemini Notebook API / Notebook API**（服務名稱 `notebook.googleapis.com`）。
4. 設定 OAuth consent screen，建立 OAuth Client ID（Desktop app 或適合本機授權流程的 OAuth client）。
5. 以筆記本擁有者的個人 Google 帳號完成 OAuth 授權，要求 scope：
   `https://www.googleapis.com/auth/notebook`
   並取得可用於 refresh 的 refresh token（OAuth 授權需取得 offline access；若使用 OAuth Playground，請使用自己的 OAuth client，並依 Google 官方政策設定）。
6. 從 NotebookLM API 的 notebook list/get 回應取得筆記本 resource ID。Workflow 可接受完整 `notebooks/...` resource name 或單純 ID。

## GitHub Repository Secrets

在 GitHub Repository → Settings → Secrets and variables → Actions 新增：

| Secret | 內容 |
|---|---|
| `NOTEBOOKLM_CLIENT_ID` | Google OAuth Client ID |
| `NOTEBOOKLM_CLIENT_SECRET` | Google OAuth Client Secret |
| `NOTEBOOKLM_REFRESH_TOKEN` | NotebookLM 授權的 OAuth refresh token |
| `NOTEBOOKLM_PROJECT_ID` | Google Cloud Project ID（字串 ID，不是數字 Project Number） |
| `NOTEBOOKLM_NOTEBOOK_ID` | Notebook ID 或 `notebooks/{id}` resource name |

OAuth refresh token 與 client secret 僅存 GitHub Secrets，不可放入程式碼、Workflow input、Artifact 或日誌。若 Workflow 手動輸入 notebook_id，該欄位會顯示於執行記錄；請優先使用 Secret。

## 執行方式

### 第一次啟用（不需要製作影片）

1. 先依上方步驟新增 `NOTEBOOKLM_AUTH_JSON` Secret。
2. 到 GitHub → Actions → **NotebookLM Connection Check** → Run workflow。
3. 檢查執行摘要是否成功；必須同時通過 JSON 結構解析、Research Contract 3.0 必要欄位、至少一項具來源標示的 evidence_fact、NotebookLM 引用及研究品質檢查。Artifact 只保存脫敏驗證摘要，不包含完整回答或 Cookie。
4. 若登入失效，重新登入並更新 Secret；不要把 Cookie 貼到對話或 Issue。

### Daily／Mini Story 自動製片

- 不需要額外操作。正式製片會先使用官方 API 同步當集研究包與來源，再以 NotebookLM 問答模組取得引用式研究結果。
- 來源尚未完成處理時，系統會在限定時間內輪詢；超時則標示原因並使用 Daily 既有 Gemini fallback，Mini Story 則保留確定性原稿比對。
- 研究結果會隨該次影片 Workflow Artifact 保存，且不會覆蓋原始稿件。
- 原有 **NotebookLM Research Sync** 手動流程仍可單獨用於測試官方來源同步；它只負責匯入，不代表已完成 NotebookLM 問答。

## 免費額度與成本注意

NotebookLM 網頁版免費額度與 Notebook API 的 Cloud quota / preview access 是不同的概念。API 呼叫可能受 Google Cloud 專案配額、預覽資格及帳號支援狀態限制；請在 Cloud Console 與官方文件確認目前配額。本流程不使用 n8n，也不增加 n8n 訂閱費用。GitHub Actions 執行仍依帳號方案與用量計算。

## 官方文件

- [Gemini Notebook API Overview](https://developers.google.com/notebook/docs)
- [Sources API](https://developers.google.com/notebook/docs/sources)
- [REST Reference](https://developers.google.com/notebook/reference/rest)
