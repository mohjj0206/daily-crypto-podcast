# 幣看深潛共用品牌影音素材

此目錄存放製片流程共用的品牌影音素材快取；Daily 主片與 Mini Story 主片共用主片片頭、片尾，所有 Shorts 共用獨立直式片尾。

## 來源素材（已納入專案版本管理）

- 根目錄 `info.mp4`：品牌識別動畫。
- 根目錄 `info.mp3`：主片片頭主題音訊。
- 根目錄 `outro.mp3`：既有片尾音樂來源（實際混音由共用音訊流程管理）。
- 根目錄 `cat_single.png`、`dog_single.png`：Shorts 片尾雙主持人圖像。

## 製片時產生／更新的共用 MP4

- `main_intro.mp4`：由 `info.mp4` 疊加節目識別卡製作。
- `main_intro_theme.mp3`：由 `info.mp3` 裁切、淡出及統一規格。
- `main_outro.mp4`：由共用品牌片尾畫面製作。
- `main_outro_music.mp3`：由共用片尾音訊流程製作。
- `short_outro.mp4`：直式 3 秒雙主持人片尾，**不含音樂**；僅帶靜音音軌以維持影音串接規格。

製片程式會在每次工作流程中確認並重建這些衍生檔，避免沿用不完整或過期的快取。片頭只套用主片；Shorts 不加片頭，只在旁白結束後追加獨立短片尾。

## Book Deep Dive 專屬固定片頭／片尾

Book Deep Dive 會使用獨立於 Mini Story 的系列品牌畫面；正文仍由共用 Mini Story 引擎製作。每集製片時都會重建並套用同一組固定片頭、片尾，不依單集書名改變品牌視覺。

- `book_deep_dive_intro.mp4`：19.5 秒、16:9，既有以太喵／比特汪角色素材搭配「好書拆解室」識別、書本與金融網絡視覺。
- `book_deep_dive_outro.mp4`：12 秒、16:9，系列識別、雙主持人與訂閱提示。
- 設計底圖 PNG 會隨影片一併輸出，供檢查與調整。
- 兩支獨立 MP4 都含音樂音軌：片頭使用 `info.mp3`，沿用 Mini Story `prepare_intro_audio` 的 19.5 秒、24 kHz 單聲道、64 kbps 與 1.5 秒淡出規格；片尾使用 `outro.mp3`，沿用 Mini Story `create_outro_audio` 的音量、淡入淡出、10.5 秒音樂＋1.5 秒靜音前導規格。
- 主片合成時只取原始 Mini Story 混音音軌，不取兩支品牌 MP4 的音軌，因此不會把同一首音樂重複疊加。
