# Mini Story 人工指定視覺素材操作說明

編輯器網址：

https://mohjj0206.github.io/daily-crypto-podcast/book-deep-dive-editor/

這個編輯器現在同時支援 **Book Deep Dive** 與 **Mini Story**。Mini Story 可以針對每一張分鏡指定圖片或影片；未指定人工素材的分鏡，仍照原本流程自動搜尋及驗證 Pixabay B-roll，並保留 NotebookLM／原生視覺備援。

## 1. 連線與載入 Mini Story

1. 開啟編輯器。
2. 「製片類型」選擇 **Mini Story**。
3. 輸入有此 Repository Contents 讀寫權限的 Fine-grained GitHub Token。
4. 按「連線並載入」。
5. 編輯器會讀取根目錄的 `CHATGPT_MINI_STORY.json`，列出 `story.slides` 的分鏡及主持人口播。
6. Episode ID 會依 JSON 的 `source.sha256` 自動產生並鎖定，避免素材錯套到另一版原稿。

Mini Story 必須先有已核准的 `CHATGPT_MINI_STORY.json`，而且其中的 `source.sha256` 必須是有效的 64 位十六進位字串。製片時也會再次核對它與 `CHATGPT.TXT` 的來源版本。

## 2. 指定素材

1. 在中間時間軸選擇要指定素材的分鏡。
2. 按左側「＋ 新增素材」。
3. 填入唯一素材 ID，例如 `coinbase_founder`。
4. 影片建議貼上 Pixabay 影片頁面網址；圖片可上傳 JPG、PNG、WebP，自備影片可上傳 MP4。
5. 在章節／分鏡選單確認素材要對應的分鏡。
6. 從中間主持人口播清單點選一句，帶入旁白錨點；可縮短成更獨特的連續片語。
7. 設定顯示秒數、章節開始後秒數、左右位置及影片來源裁切時間。
8. 按「套用設定」加入素材庫。
9. 要在同一幕加入第二筆、第三筆素材，重複以上步驟，並選擇不同旁白錨點或不同起始秒數。
10. 全部完成後按「保存本集至 GitHub」。

### 多素材時間安排

同一幕可指定多筆素材，每筆素材都會依自己的旁白錨點估算出現時間，或使用「章節開始後秒數」明確指定時間。素材會依時間順序輪流出現在同一個側邊視覺區，不會同時堆疊遮住彼此。

- 同一幕的素材顯示區間不可重疊；若重疊，製片會在該幕渲染時明確報錯，不會任意覆蓋。
- 同一幕的多筆素材必須使用相同的左右位置。
- 每集最多 30 筆人工素材。
- 同一幕可使用不同圖片、影片，也可混合使用。
- 旁白錨點必須存在於所選分鏡的主持人口播；同一幕的每筆素材不可重複使用相同錨點。
- 若想精確控制出現時間，請填「章節開始後秒數」；它是該幕內的相對秒數，不是整支影片時間。

## 3. 素材優先順序

Mini Story 依以下規則處理：

1. **有人工指定素材的分鏡**：優先使用你指定的素材；該幕略過自動 Pixabay 搜尋，避免系統素材覆蓋人工選擇。
2. **沒有人工指定素材的分鏡**：維持原本自動 Pixabay 搜尋、素材相關性驗證、NotebookLM／原生視覺備援。
3. **整集沒有人工素材設定**：Mini Story 完全沿用既有自動製片流程。

人工素材不會關閉整集 B-roll，也不會讓未指定的分鏡變成空白畫面。人工指定的影片會先靜音並裁切，再進入 Revideo；素材缺失、時間重疊或輸出驗收失敗時會明確報錯，不會悄悄改用不相關的影片。

## 4. Pixabay 與自備檔案

### Pixabay 網址（推薦）

- 貼上 Pixabay 的影片頁面網址。
- GitHub 只保存網址、素材 ID、分鏡、錨點及時間設定。
- GitHub Actions 透過專案的 `PIXABAY_API_KEY` 取得 MP4，下載到暫存目錄供渲染。
- MP4 不會提交到 Repository；執行結束後暫存目錄清除。

### 自備檔案

- 圖片：JPG／PNG／WebP，每張最多 10 MB。
- 影片：MP4，每段最多 25 MB。
- 自備檔案會上傳到本集素材目錄；如果希望避免 Repository 增大，影片請優先使用 Pixabay 網址。

## 5. 素材如何綁定版本

Mini Story 素材資料夾會依目前原稿的 SHA-256 產生，例如：

```text
assets/mini_story/mini_story_<source_sha256前16碼>/
  assets.json
  coinbase_founder.jpg
```

這樣更新 `CHATGPT.TXT` 並重新產生預製片 JSON 後，會得到新的素材命名空間，不會把舊集數的人工素材誤套到新稿。若原稿版本不一致，製片前置檢查會停止並指出原因。

## 6. 製片與檢查

保存素材後，照原本方式執行 **Minimal Story** GitHub Actions。建議第一次先使用：

- Test mode：開啟
- Enable YouTube upload：關閉

完成後檢查 Artifact 中的 `mini_story_manual_asset_audit.json` 與 `manual_visual_schedule_audit.json`，確認人工素材數量、分鏡索引、來源網址、實際排程起訖時間與驗證狀態，再預覽影片。時間重疊會在 TTS 完成後、B-roll 搜尋及逐幕渲染前先行攔截。也要檢查未指定人工素材的分鏡是否仍有正常自動 B-roll。

注意：編輯器的「套用設定」只更新瀏覽器中的暫存素材清單；一定要再按「保存本集至 GitHub」，製片流程才會讀到新設定。
