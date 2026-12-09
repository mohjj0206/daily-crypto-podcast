# 好書深潛視覺素材編輯器

## 功能入口

編輯器位於 `docs/book-deep-dive-editor/index.html`，部署 GitHub Pages 後可透過：

`https://mohjj0206.github.io/daily-crypto-podcast/book-deep-dive-editor/`

第一次啟用 Pages 時，到 Repository Settings → Pages → Build and deployment，將 Source 設為 **GitHub Actions**。後續更新會由 `.github/workflows/deploy-book-deep-dive-editor.yml` 自動部署。

## 第一次使用

1. 建立 Fine-grained Personal Access Token，Repository access 只選 `daily-crypto-podcast`。
2. Repository permissions 設定 **Contents: Read and write**。不需要 Actions、Secrets、Administration 權限。
3. 開啟編輯器，輸入 Token 與 Episode ID（第一集為 `crypto_king`），按「連線並載入」。
4. 編輯器會讀取該集逐字稿，解析章節與主持人口播，建立可選的旁白錨點。
5. 上傳 JPG、PNG、WebP 圖片（單張最多 10 MB），設定素材 ID、分類、章節、旁白錨點、顯示秒數、位置、填滿方式及動態效果。
6. 按「套用設定」後可繼續編輯其他素材。最後按「保存本集至 GitHub」，確認後才會上傳圖片與提交設定。

## 每集資料結構

每集獨立保存，不再共用根目錄單一 JSON：

```text
assets/book_deep_dive/
  crypto_king/
    assets.json
    book_cover.jpg
    coinbase_founder.png
  crypto_king_ep02/
    assets.json
    ...
```

`assets.json` 包含 `schema_version`、`episode_id` 與 `assets[]`。每筆素材包含：

- `id`、`type`、`file`
- `chapter`、`anchor_text`
- `duration_seconds`、可選 `start_seconds`
- `position`、`fit`、`motion`

編輯器在保存時先提交圖片，再提交設定檔；設定檔最後提交，避免製片流程讀到尚未完成的素材。每個檔案會形成一筆 Git commit。中途失敗可能留下尚未被設定引用的圖片，但不會讓素材設定指向不存在的圖片；可在下一次保存時重試。

## 安全設計

- Token 只保存在目前分頁的 JavaScript 記憶體，不使用 LocalStorage、SessionStorage、Cookie 或 URL。
- 不會把 Token 傳到第三方服務；瀏覽器直接連線 GitHub API。
- 建議使用單一 Repository 的 Fine-grained Token，並定期撤銷／輪替。
- 保存前會顯示確認視窗；未確認不會寫入 GitHub。
- 不要在公用電腦使用 Token；完成後關閉分頁。

## 章節與錨點規則

- `anchor_text` 必須存在於選定章節的主持人口播文字中。
- 有錨點時，既有渲染器依錨點在該幕文字中的位置估算出現時機；`start_seconds` 可覆寫為該幕開始後的秒數。
- 沒有錨點時，必須填入 `start_seconds`。
- 既有 renderer 每幕目前只支援一張手動圖片；編輯器會阻止同一章節加入第二張，避免後者覆蓋前者。
- 手動圖片仍以側邊面板呈現，不覆蓋底部字幕與主持人區域。

## 新增集數注意事項

素材管理已按 Episode ID 隔離。新集仍需先建立該集的研究資料與逐字稿，並放在：

`episodes/<episode_id>/BOOK_DEEP_DIVE_SCRIPT.TXT`

編輯器才能載入正確章節與錨點。現有 Book Deep Dive 製片 Workflow 的研究／腳本入口目前仍以根目錄 EP01 檔案為主；這次編輯器不會擅自更動製片入口或將其他節目接入，新增集數的製片入口需另行擴充後才能渲染。第一集既有根目錄檔案與舊版 `BOOK_DEEP_DIVE_ASSETS.json` 仍可讀取；新保存設定會寫入每集目錄。

## 故障排除

- **連線失敗**：確認 Token 未過期，且 Contents 權限為 Read and write。
- **找不到逐字稿**：確認 Episode ID 與 `episodes/<episode_id>/BOOK_DEEP_DIVE_SCRIPT.TXT` 路徑一致；第一集使用 `crypto_king`。
- **錨點驗證失敗**：複製該幕主持人實際口播中的連續片語，不要使用標題或旁白以外的文字。
- **圖片上傳中斷**：重新連線並重新上傳未完成的圖片，再保存設定。
- **圖片未進入影片**：先確認製片使用的研究資料 `episode_id` 與素材目錄一致，再查看 `BOOK_DEEP_DIVE_PRECHECK.json` 的 `manual_image_audit`。
