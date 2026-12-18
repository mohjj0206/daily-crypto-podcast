# 素材系統（Mo 2026-12-18 重整）

## 原則
- 唯一素材資料庫 = 加密 `media_library`（Actions cache 保存，收集流程累積）。
  `scene_library`（37 項種子）與 `pinned_photos` 只當備援種子。
- 製片優先從自有收集庫依內容意義挑素材；即時網路找只補缺，
  補到的素材註冊入收集庫，下次直接用庫存。
- 無意義泛配不上片：相關性門檻、具名實體守衛（點名央行/機構/
  人物時只准該實體素材）、授權白名單外不上片。
- 跨集去重硬排除近集用過素材；驗收量測素材/版型重疊率，
  太像擋公開（素材 >25%、版型 combo >60%，近 3 集）。
- 禁止固定簡報版型：34 種技巧依數據性質輪流，各線分線記錄
  版型歷史（`assets/presentation_history_<line>.json`），
  Shorts 直式版型同樣輪替。

## 收集流程
- `pixabay_asset_collector.yml`：每天 4 次（台灣 01/07/13/19 時），
  橫式/直式交替（`--orientation auto`），每次最多 6 組關鍵字、
  收 4 支影片 + Commons 照片 8 張。
- 主題：比特幣/以太坊/山寨/穩定幣/交易所/衍生品/基礎設施/
  ETF 監管/宏觀/轉場 + 各國央行機構建築、台灣場景、交易所
  冷錢包實作、鏈上礦場能源、宏觀市場、生活比喻、直式 9:16；
  Commons 另收具名人物授權照、央行建築、台灣地標、冷錢包。
- 品質閘門：CLIP 相關性、解析度下限（橫寬/直高/照片寬 ≥1280）、
  授權白名單（Pixabay/CC0/CC BY/Public Domain）、近似主題去重。

## 各線取材路徑（盤點 2026-12-18）
| 線 | 取材 | 版型 |
|---|---|---|
| 日報 | scene_engine 合併收集庫+種子庫，收集庫加分優先；缺口才即時抓並入庫 | 34 種輪替+歷史+重疊閘門 |
| 好書深潛 | book_deep_dive_assets/curation 讀收集庫；broll_engine 庫存優先 | book 子集 28 種，分線歷史 |
| 喵懂幣圈/story | broll_engine 收集庫優先，網路補缺入庫 | story 子集 34 種，分線歷史 |
| Shorts | broll_engine 直式收集庫優先；資訊卡 shorts 子集 | 直式版型變體+技巧輪替，分線歷史 |
| 教學 | broll_engine + tutorial_assets；真實截圖另備 | tutorial 子集，分線歷史 |
| 老莫 | 電視卡技巧子集；素材 broll_engine | laomo 子集 25 種，分線歷史 |

## 庫存量（2026-12-18 實測盤點）
- 總計 291 項：Pixabay 影片 164 + 圖片 74 = 238 項；
  Wikimedia Commons 照片 52 項；CoinGecko 圖 1 項。
- 方向：橫式 255、直式 35（Shorts 直式偏少，收集已橫直交替補）。
- 關鍵字：291 項全有英文 keywords/tags/search_query
  （136 種查詢）；中文標籤僅 6 項，中文語意比對靠
  scene_engine 中文展開層（英文查詢/tags → 中文語意）。
- 盤點 workflow `media_library_inventory.yml` 每日台灣 06:30
  自動跑，annotation 回報分類數量；也可手動 dispatch。
- 日報 planner stats 另印 `library_size/collected_asset_count/
  asset_overlap_rate/presentation_overlap_rate`。
