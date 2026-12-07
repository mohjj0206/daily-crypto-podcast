# NotebookLM（Gemini Notebook）整合

本專案透過 Google 官方 **Gemini Notebook API（NotebookLM）Public Preview**，將 Daily、Mini Story、Special Topic 的研究稿與參考網址同步到指定筆記本。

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
- **Mini Story**：同步當集研究資料並向 NotebookLM 提問，結果只作為旁證、引用及編輯核對；原有數字／日期確定性比對仍保留。NotebookLM 不得改寫、縮短、覆蓋已核准的 `CHATGPT_MINI_STORY.json` 旁白。
- **影片不中斷**：來源處理輪詢有時間上限；NotebookLM 或 Gemini 研究服務失敗只會產生降級報告，不會阻止 TTS、字幕、簡報、B-roll、影片合成或 YouTube 上傳。
- **可稽核輸出**：Daily 與 Mini Story 的研究 JSON/Markdown 報告會記錄來源同步狀態、問答提供者、NotebookLM 原始回答、來源引用、失敗原因（不含認證內容）及 Mini Story 原稿比對結果。
- **獨立驗證**：新增 GitHub Actions → **NotebookLM Connection Check**，不需要製作影片即可驗證登入、問答及引用回傳。

### 必要的新增 GitHub Secret：`NOTEBOOKLM_AUTH_JSON`

既有的 Google OAuth refresh token 只能供官方 Notebook API 使用，不能直接當成 `notebooklm-py` 的 Web 登入憑證。問答模組另外需要 NotebookLM 登入後的 browser storage-state JSON。

1. 在自己的電腦安裝：`python -m pip install "notebooklm-py[browser]==0.8.7"`。
2. 執行：`notebooklm login`，在開啟的瀏覽器登入存放該筆記本的 Google 帳號。
3. 登入完成後，找到 `storage_state.json`。Windows 預設位置通常是 `%USERPROFILE%\\.notebooklm\\profiles\\default\\storage_state.json`；其他作業系統通常是 `~/.notebooklm/profiles/default/storage_state.json`。
4. 將該檔案的**完整 JSON 內容**存入 GitHub Repository → Settings → Secrets and variables → Actions → New repository secret，名稱為 `NOTEBOOKLM_AUTH_JSON`。
5. 執行 Actions → **NotebookLM Connection Check**。成功回傳結構化回答與引用後，Daily／Mini Story 才會啟用 NotebookLM 問答；未設定時仍維持官方來源同步與原有 fallback。

**重要安全限制：** `storage_state.json` 含有可登入 Google 帳號的 session cookies，必須視同帳號憑證。只能放在 GitHub Actions Secret；不可貼到 ChatGPT、Issue、PR、日誌、Artifact 或程式碼。不要使用 `master_token.json`，它的權限更高，可能等同帳號級憑證。Browser session 可能在數天至數週後失效；失效時請在本機重新登入並更新 Secret。程式不會輸出或保存 Secret 內容。

**誠實標示：** 只有 `notebooklm_query.status=success` 且 `research_provider=notebooklm_py` 才代表該集確實取得 NotebookLM 結構化回答；Gemini fallback、原稿字串比對及來源同步都不會被冒稱為 NotebookLM 問答。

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
3. 檢查執行摘要是否為成功，並確認 Artifact 中有 NotebookLM 回答及來源引用。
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
