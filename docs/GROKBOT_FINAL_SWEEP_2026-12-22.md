# GROK BOT 最終全面盤點與移植清單（2026-12-22）

Mo 2026-12-22 授權：GROK BOT 已無可用額度，其專案新增素材與製片技巧全部 copy 到本專案。

## 分支盤點（GitHub API 唯讀，2026-12-22 17:51 CST 後）
- `feat/vtuber-30fps-engine-v2` @4f78787（1119 檔）— 與上次同步基準相同，無新 commit。
- `main` @f23239f（768 檔）、`cursor/copy-daily-crypto-podcast-99de` @c5aaccc（713 檔）— 均為舊分支，無新 commit；其檔案為 feat 子集。
- PR：僅 #2（closed，2026-12-20），無新增。

## 與本專案 main 比對（feat @4f78787）
- 1011 檔內容完全相同；3 檔本專案缺失；105 檔內容不同。
- 105 檔不同絕大多數為本專案已適配／已改進版本（統一語速無 pitch、workflow manual-only 無 push 上傳、事實/意義/嚴格審查閘門、技巧輪替擴充、歷史紀錄累計），覆蓋回去會倒退，故不覆蓋。分類：media 24、video_engine_v2 20、tests 17、assets 11、workflows 10、scripts 8、docs 5、episodes 3、根目錄 7。

## 本批最終移植（補齊缺口）
1. `episodes/2026-12-20/thumb_20261220.jpg`、`youtube_meta.md` — 原缺失，複製封存。
2. `episodes/2026-12-20/trigger.json` — 原版 push 即上傳，改 inert 封存版（upload_youtube=false），不啟用。
3. `assets/beginner_ep04/max_ui_market_select_pair.png` — 本專案原為 0 bytes 壞檔，恢復 grokbot 原圖；隱私檢查：MAX 交易頁公開行情、餘額空白、無帳號/推薦碼，可用。
4. `docs/YOUTUBE_CRAFT_PLAYBOOK.md` — 補齊 Cycle 8 全文（10 支研究影片、expectation_flip/stablecoin_ebb_tide/老莫數據台），加頻道規則適配補記。
5. `assets/book_deep_dive/beginner_btc_03/grokbot_assets_reference.json` — grokbot 版第3堂素材計畫封存參考，不覆蓋重做版 assets.json。
6. `assets/thumbnails/beginner_ep03_thumbnail_grokbot.jpg` — grokbot 版縮圖封存參考，不覆蓋現行縮圖。

## 刻意不覆蓋（理由）
- workflows：grokbot 版含 push trigger／自動上傳，違反 manual-only 與嚴格審查先行規則。
- cache_last_script.json／presentation_history*.json：grokbot 為舊日期快取，覆蓋會污染現行管線。
- MAX 推薦碼圖等含帳號資訊素材：依隱私鐵則不得上片（先前批次已查）。
- 主播片段耳位未符一前一後者：opt-in 封存，不換正式主播；禁止去背不變。

## 接線狀態
- 技巧：v2_overlay 輪替池 54 項（含 Cycle 8 兩項），日報/新手/好書/Shorts 共用，內容資格判定＋歷史罰分真輪替。
- 素材：ASSET_CATALOG 502 檔、grok_asset_catalog 挑選器在線。
- 驗證：本批 push 後 validate 須綠燈（run 連結記於同步狀態檔）。
