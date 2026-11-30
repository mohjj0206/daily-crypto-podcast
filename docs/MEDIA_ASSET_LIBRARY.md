# 可重複使用的免費素材資料庫

## 目的

讓每日主影片、Mini Story、Shorts 與 Special Topic 共用同一套素材庫。素材不再只存在單次 Actions runner 的暫存目錄；每次成功取得的合格素材會建立索引，之後依關鍵字、素材類型與畫面方向找回，從多筆候選中隨機輪替。

## 運作順序

0. 共用 `media.broll_query` 先把旁白／分鏡轉成最多 6 組短而具體的畫面查詢（例如交易員情緒、金融圖表、央行會議、投資組合、資安與伺服器機房），不再把整段抽象描述直接丟給 Pixabay。素材標籤可用場景概念匹配，不強制必須包含 BTC／ETH 等幣種代碼；OpenCLIP 仍是最後一道視覺驗證，不相關畫面不會因為搜尋命中就採用。

1. 先以英文關鍵字搜尋本地素材庫。
2. 只取關鍵字相似度達門檻、方向符合、授權狀態允許自動使用的素材。
3. 同一集已用過的素材不再重複。
4. 候選素材有多筆時，優先挑相似度接近的素材池，再隨機抽選；避免每次都固定使用同一支。
5. 本地素材不足時，才呼叫 Pixabay 搜尋補足。
6. 新下載影片會另外轉成約 4 秒、對應橫式或直式的精簡版本，再放入素材庫；不保存整支原始長片。
7. 新圖片可透過 `media_asset_library.fetch_pixabay_image()` 走相同流程，支援 Pixabay 的 photo、illustration、vector 三種 image_type。
8. 每筆素材都保存來源、作者、原始頁面、搜尋關鍵字、標籤、素材方向、長度、SHA-256、授權名稱與授權網址。
9. 素材庫上限約 250 MB，超過時優先清除最久未使用的素材。

## 儲存與版權安全

此 GitHub repository 是公開的，因此**不會把 Pixabay 影片或圖片原檔直接 commit 到 Git**。GitHub 官方文件提醒，能對公開 repository 開 PR 的人可能讀取 base branch 的 Actions cache；所以本專案把素材庫壓縮後以 AES-256-CBC + PBKDF2 加密，再用同一把 Secret 計算 HMAC-SHA256 驗證完整性，最後存入 Actions Cache。加密金鑰只放在 GitHub Actions Secret，不會寫進程式碼或 cache。

GitHub Actions Cache 是有保留期限與容量管理的快取，不是永久雲端硬碟；預設保留期限為 7 天。每日工作流程持續還原並建立新版本，能讓活躍素材庫持續累積；若超過保留期限沒有工作流程讀取，快取仍可能被清除。因此重要素材若未來需要永久保存，應另規劃私人儲存空間。

### 一次性設定：建立加密金鑰

1. 在自己的電腦終端機執行：`openssl rand -hex 32`，產生一組 64 位元十六進位亂數。
2. 開啟 GitHub 專案 Settings → Secrets and variables → Actions。
3. 新增 Repository secret：
   - Name：`ASSET_LIBRARY_KEY`
   - Secret：貼上剛才產生的完整亂數。
4. 不要把金鑰貼到程式碼、Issue、PR、一般檔案或影片說明欄。

若尚未設定這個 Secret，影片製作仍可正常下載與使用素材，但跨次素材庫不會保存；workflow 會留下警告，不會因此中斷製片。

## 授權政策

- Pixabay Content License 可免費使用並允許改作，但禁止把素材以近似原始形式單獨重新散布；因此素材只存於加密快取，並用於整合旁白、字幕、圖表、簡報等元素的完整影片作品。官方條款仍須以來源當下版本為準。
- Pixabay 素材會保留作者、來源頁面及授權資料，即使平台不強制標示，也保留稽核線索。
- CoinGecko 幣種圖示會記錄來源，但因圖示的第三方權利不等同於已確認的免費素材授權，標記為 `review_required`，不會被當成一般免費素材自動重複利用。
- Gemini／Imagen 生成的專題圖也會記錄模型來源，但在未確認相應模型條款前標記為 `review_required`，不會混入免費素材自動輪替池。
- 自製幣種代碼徽章標記為 `original`，可自動重複使用。
- 來源或授權無法確認的素材不得標記成免費；未經審核不會自動進入可重用素材池。

## 程式介面

- `media_asset_library.register_asset_file()`：保存素材檔案與授權紀錄。
- `media_asset_library.register_asset_bytes()`：保存圖片 bytes 與授權紀錄。
- `media_asset_library.find_assets()`：依關鍵字、類型、方向找出相關素材。
- `media_asset_library.pick_assets()`：從相近候選中隨機輪替，並排除本集已用素材。
- `media_asset_library.fetch_pixabay_image()`：本地優先，素材不足時依序搜尋 Pixabay photo／illustration／vector；候選先過標籤關聯，再以 OpenCLIP 圖像語意相似度篩選，模型不可用或分數不足就拒絕使用。
- `broll_engine.fetch_pixabay_image_reel()`：將通過語意驗證的靜態圖轉成緩慢推鏡影片，沿用既有投影片背景接口。
- `broll_engine.fetch_pixabay_broll_reel()`：底層負責本地素材優先、Pixabay 補足、語意與視覺篩選、片內去重及素材串接。
- `media.broll_policy.fetch_broll_reel()`：各節目統一使用的請求入口，負責目標長度／搜尋詞檢查、例外處理與輸出檔驗證；無素材時交由節目版型採用動態備援。
- `media.broll_policy.write_broll_report()`：輸出統一 schema 的來源 manifest、搜尋稽核、品質摘要與素材統計；另會統計查詢組數、API 搜尋、候選數、metadata 淘汰、OpenCLIP 通過／淘汰、下載失敗及最終採用數，方便定位素材在哪一關流失。
- `media.broll_policy.format_broll_attribution()`：共用來源去重與授權標註，供 YouTube 說明欄使用。

## 目前邊界

- Pixabay 影片使用標籤關聯與抽樣影格 OpenCLIP 雙重驗證；圖片／插畫／向量圖同樣使用標籤關聯與 OpenCLIP 單張圖像驗證。
- 目前自動化影片來源是 Pixabay；其他圖庫要先確認 API 條款及商用授權再接入。
- 同一素材不會在同一集重複；跨集可再次使用，但會在多個候選間隨機輪替。
- 本地素材不足時仍會保留動態背景備援，不拿不相關素材硬湊。
