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

- Daily：抓取當集行情與新聞後，先將當集資料包及參考網址同步至 NotebookLM（若已設定 OAuth Secrets），並使用專案既有 AI Provider 對同一份輸入資料產生結構化研究核對摘要。摘要會加入 Daily 總編輯提示，協助腳本辨識事實、分析、反方解釋、資料缺口及待查證主張。
- Mini Story：讀取 `CHATGPT.TXT` 與已核准的 `CHATGPT_MINI_STORY.json` 後，同步研究資料至 NotebookLM，並以確定性程式比對口播中的數字／日期是否能回到原稿定位。此路徑不呼叫 Gemini／OpenRouter，也不改寫、縮短或覆蓋使用者原稿；SHA-256、章節覆蓋與既有口播驗證維持不變。
- 研究整理失敗或 NotebookLM API 暫時不可用時，會留下狀態報告並繼續原本製片流程，不會因為研究輔助服務中斷而阻止影片產出。
- 每次影片工作會輸出 `daily_research_assist.json/.md` 或 `mini_story_research_assist.json/.md` 報告；不需要登入 NotebookLM 或手動貼研究指令。

**誠實標示：** Daily 的研究摘要由專案既有 AI Provider 根據當集輸入資料產生；Mini Story 的報告是數字／日期可追溯性檢查，不是生成式研究結論。NotebookLM 負責保存當集來源。除非 Google 未來公開支援問答 API，否則不能宣稱報告是 NotebookLM 直接生成或已讀取 NotebookLM 的回答。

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
