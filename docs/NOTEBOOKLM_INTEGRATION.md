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

**重要能力邊界：** 目前公開預覽 API 文件支援建立/管理 Notebook 與來源，不代表支援透過 API 對 NotebookLM 提問、讀取回答或產生 Audio Overview。本整合不會假稱這些功能已自動化。匯入完成後，請在 NotebookLM 介面使用來源進行研究與交叉比對，再將確認過的研究成果用於節目腳本。

這是獨立的研究匯入流程，不會阻塞或改寫 Daily、Mini Story 的正式渲染與 YouTube 上傳工作。待實際驗證 API 與來源處理穩定後，再評估是否將同步步驟接到正式製片流程。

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

1. 到 GitHub → Actions → **NotebookLM Research Sync** → Run workflow。
2. 選擇 `daily`、`mini_story` 或 `special_topic`。
3. 可選擇輸入額外參考網址，每行一個。
4. 執行成功後，開啟 NotebookLM 對應筆記本，等待來源狀態由 PROCESSING 變成 ACTIVE。
5. 在該次 Actions 執行摘要複製「NotebookLM 研究指令」，貼入 NotebookLM 對話框，要求它只根據匯入來源整理事件時間線、來源矛盾、已證實事實、推論與未證實消息。
6. 將 NotebookLM 的研究報告交回腳本編輯流程，逐項核對引用後再更新 `CHATGPT.TXT` 與 `CHATGPT_MINI_STORY.json`；不要將未查證的分析直接當作口播事實。

## 免費額度與成本注意

NotebookLM 網頁版免費額度與 Notebook API 的 Cloud quota / preview access 是不同的概念。API 呼叫可能受 Google Cloud 專案配額、預覽資格及帳號支援狀態限制；請在 Cloud Console 與官方文件確認目前配額。本流程不使用 n8n，也不增加 n8n 訂閱費用。GitHub Actions 執行仍依帳號方案與用量計算。

## 官方文件

- [Gemini Notebook API Overview](https://developers.google.com/notebook/docs)
- [Sources API](https://developers.google.com/notebook/docs/sources)
- [REST Reference](https://developers.google.com/notebook/reference/rest)
