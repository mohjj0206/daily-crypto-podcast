# 多來源素材採集：Wikimedia Commons

本採集器與 Pixabay 共用 `media_asset_library`，只把授權可自動重用且通過 OpenCLIP 圖像語意檢查的照片寫入素材庫。素材原檔只留在加密 Actions Cache，不提交公開 Git repository。既有 `broll_engine.fetch_pixabay_image_reel` 的照片備援會先查詢這個共用素材庫，因此採集到的 Commons 照片可在日常、Mini Story、Special Topic 及 Book Deep Dive 共用的 B-roll 引擎中自動被挑選，不必手動逐筆匯入。

## 授權範圍
- 自動採用 CC0、CC BY、CC BY-SA 與 Public Domain。
- 不自動採用 CC BY-NC、CC BY-ND、未知授權或無法讀取授權 metadata 的檔案。
- 每筆紀錄保存 Commons 原始頁面、作者、授權名稱／說明頁、搜尋詞及視覺評分。
- CC BY／CC BY-SA 素材在影片說明欄仍應列出作者、素材頁與授權；採用 ShareAlike 時應留意改作素材的授權相容性。
- Commons 顯示可重用不等於肖像權、商標權或第三方權利均已清除。人物照片應再做人物／事件／時間核對；敏感或商業代言語境不得自動推定。

## 使用
執行既有「Collect Pixabay B-roll Assets」workflow 時，新增 Commons 採集步驟會依 `assets/commons_photo_keywords.json` 少量搜尋。Commons 圖片會進入同一素材庫，Book Deep Dive Editor 可透過既有索引搜尋與加入段落；每日／Mini Story／Special Topic 可由共用素材庫的圖片備援使用。

## 自動製片使用方式
- 既有素材採集 workflow 每週執行，並把更新後的素材庫加密保存到共用 Actions Cache；正式製片 workflow 透過既有 production environment 還原同一素材庫。
- B-roll 先找符合語意的影片；沒有足夠影片時，照片備援才從 Pixabay／Commons 的已審核照片中挑選，並保留實際 provider、作者、授權及來源網址到 episode manifest。
- 此階段不會自動把每張照片硬塞進所有口播段落；必須通過關鍵字與 OpenCLIP 相關性檢查才會使用，避免為了「每段有素材」而放入錯誤畫面。

## 限制
目前此來源先接入靜態照片，不抓取 Commons 影片或外部新聞影片。Internet Archive、Pexels 等來源需各自驗證 API 條款、單項授權及下載條件後再接入，不把「可公開觀看」當作「可下載重製」。
