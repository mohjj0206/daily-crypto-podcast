# 多來源素材採集：Wikimedia Commons

本採集器與 Pixabay 共用 `media_asset_library`，只把授權可自動重用且通過 OpenCLIP 圖像語意檢查的照片寫入素材庫。素材原檔只留在加密 Actions Cache，不提交公開 Git repository。

## 授權範圍
- 自動採用 CC0、CC BY、CC BY-SA 與 Public Domain。
- 不自動採用 CC BY-NC、CC BY-ND、未知授權或無法讀取授權 metadata 的檔案。
- 每筆紀錄保存 Commons 原始頁面、作者、授權名稱／說明頁、搜尋詞及視覺評分。
- CC BY／CC BY-SA 素材在影片說明欄仍應列出作者、素材頁與授權；採用 ShareAlike 時應留意改作素材的授權相容性。
- Commons 顯示可重用不等於肖像權、商標權或第三方權利均已清除。人物照片應再做人物／事件／時間核對；敏感或商業代言語境不得自動推定。

## 使用
執行既有「Collect Pixabay B-roll Assets」workflow 時，新增 Commons 採集步驟會依 `assets/commons_photo_keywords.json` 少量搜尋。Commons 圖片會進入同一素材庫，Book Deep Dive Editor 可透過既有索引搜尋與加入段落；每日／Mini Story／Special Topic 可由共用素材庫的圖片備援使用。

## 限制
目前此來源先接入靜態照片，不抓取 Commons 影片或外部新聞影片。Internet Archive、Pexels 等來源需各自驗證 API 條款、單項授權及下載條件後再接入，不把「可公開觀看」當作「可下載重製」。
