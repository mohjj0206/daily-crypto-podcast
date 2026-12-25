# 嚴格審查鐵則與 QA 閘門（Mo 2026-12-22 12:28 CST 明令）

適用所有產線：日報、喵懂幣圈、好書深潛、新手10堂課、引流／獨立
Shorts、日常生活 Shorts、老莫段。寫好不要明天後天就忘。

## 鐵則原文要點

- 交付／公開前必須整片逐幕親眼看完、聽完；抽幀、量測、QA 分數、
  程式 log 都不算驗證，不得代替眼睛與耳朵。
- 逐幕核對「宣稱 vs 畫面」：旁白／字幕／圖卡說是真實截圖、官方
  畫面、某數據／某技巧，該幕畫面就必須真的出現且可辨識；stock
  素材、示意圖、自製圖卡不得冒充真實截圖。宣稱與畫面不符即
  不合格，屬說謊等級錯誤。
- 每支成品附逐幕證據清單（幕號／時間、宣稱、實際畫面、截圖證據、
  通過與否）；沒有證據清單不得宣稱自檢 OK、不得交付、不得公開。
- 不合格一律擋交付／擋公開，自己重做或修復後重新整片逐幕審查；
  不得因趕時間、排程、自主公開而降低門檻。Mo 明令暫停／交他
  檢查者，審查通過也不得自行公開。
- 教訓：2026-12-22 新手第 4 堂重做版字幕寫「畫面這張是 MAX 官網
  交易頁的真實截圖」，畫面卻是筆電咖啡 stock 圖，多處如此；
  Mo 批驗證門檻太低、根本沒自己驗證。

## 程式閘門（media/strict_review_gate.py + scripts/orchestrator.py）

程式閘門擋不住的人眼項目由執行者逐幕完成並留證據；程式負責
fail-closed，不讓缺證據／宣稱不符的成品被標 publish_ready 或公開。

### 1. 宣稱 vs 畫面（claim_vs_visual_mismatch）

- 旁白／字幕／標題宣稱「真實截圖／官方…截圖／官網…截圖／官方
  畫面／真實畫面」的幕，素材來源類別必須是 `official_screenshot`，
  否則硬擋交付與公開（含 test_mode 預覽）。
- 類別欄位（擇一，值正規化後須等於 `official_screenshot`）：
  `source_category`、`asset_category`、`material_category`、
  `category`、`source_kind`、`asset_source`。
- `media_source=library`、provider=Pixabay/Pexels 等 stock 來源、
  示意圖、自製圖卡一律不算官方截圖；未標記類別同樣擋下。
- 真截圖素材入庫時必須標 `source_category: "official_screenshot"`，
  並在 research_notes 記來源頁與擷取方式（既有第 3 堂素材只有
  文字註記、無類別欄位，沿用前須補標，不得只靠文字宣稱）。
- 只掃對觀眾的旁白／字幕／標題欄位；research_notes／source_note
  裡的規則文字（「不得冒充真實截圖」）不算宣稱。否定句
  （「不是真實截圖」）不算宣稱。
- 逐幕清單傳入路徑：manifest 的 `scene_claims`／`scenes`／`assets`
  （assets.json 形狀即可：anchor_text + 來源欄位），或 publish
  bundle 的 `scene_claims`。

### 2. 逐幕證據清單（缺失擋 publish_ready）

manifest 帶 `strict_review_evidence`（dict 或 JSON 檔路徑），或
publish bundle 帶同名字段。格式：

```json
{
  "schema_version": 1,
  "reviewer": "執行者",
  "review_method": "full_watch_listen",
  "watched_entire_video": true,
  "listened_entire_video": true,
  "scenes": [
    {"scene": 1, "time": "00:00-00:12", "claim": "旁白宣稱什麼",
     "actual_visual": "畫面實際出現什麼",
     "screenshot_evidence": "截圖檔路徑或連結", "passed": true}
  ]
}
```

- 缺清單、scenes 為空、任一幕缺幕號／時間／宣稱／實際畫面／截圖
  證據、任一幕 `passed` 不是 true，一律擋 publish_ready 與公開。
- `review_method` 必須是 `full_watch_listen`（整片逐幕看完聽完）；
  寫 `frame_sampling`／`measurement`／`qa_score`／`log` 等抽幀
  量測方式直接不合格。
- test_mode 預覽是做審查用的片：`require_publish_ready` 在
  TEST_MODE 下只豁免證據缺失類理由，宣稱不符與逐幕未通過照擋。
  正式發布（非 test_mode）無豁免。

### 3. QA not_checked 不得 publish

- 主片 `production_quality_audit` 核心證據維度（字幕／旁白對齊／
  結尾 CTA／ASR／素材多樣性）`not_checked` 永遠硬擋
  （`qa_dimensions_not_checked`），證據清單也不能替代。
- 非核心量測維度（motion/effect/design/occupancy 等）
  `not_checked` 且沒有合格逐幕證據清單時同樣硬擋，未查不得裸
  publish；有整片看完聽完的證據清單時由人眼審查覆蓋量測缺口，
  但仍列報告追蹤，不得宣稱量測通過。
- 依設計不查的項目必須在審計端標 `not_applicable`（如 Shorts
  ASR 停用），不得用 `not_checked` 混過去。
- 舊 QA 報告寫著 `publish_ready=true` 也沒用：
  `require_publish_ready` 從報告內容重算全部硬性理由。

### 4. Publish bundle 公開複核

`publish_preview_to_youtube.py` 公開前以 bundle 複核：證據清單
缺失／不完整、宣稱不符都擋公開；舊 bundle 無證據紀錄同樣
fail-closed。不公開驗收版（unlisted／private）不擋，方便先看片
做審查；轉公開前必須補齊證據並重新複核。

### 5. 新手課官方截圖專用閘門（既有，互補）

`scripts/claim_screenshot_gate.py`（book_deep_dive workflow 於
beginner_btc_03／04 渲染前執行）逐幕檢查 assets.json：宣稱真實
截圖的幕必須指向官方截圖檔（存在、>20KB、research_notes 標真實
截圖、非 library stock）。本文件的全產線閘門在此之上再擋
publish_ready／公開與證據清單，兩者不得互相取代。

### 6. 字幕完整呈現閘門（Mo 2026-12-25 14:21-14:24 明令）

`media/subtitle_gate.py`（純函數）。規則：所有影片全程旁白字幕
燒入同步；字幕最上層、專屬保留區，不被 logo／Credit／火焰字／
主播／圖卡擋住，也不擋臉與圖卡內容；火焰大字等強調字只在
關鍵幕短暫出現，不得取代全程字幕；每 10 秒截圖逐張核對字幕
存在、完整可讀、零遮擋。教訓：比特汪 EP01 火焰字全幕、字幕
被擠掉，公開後被 Mo 抓。

- 證據 `subtitle_evidence`（dict 或 JSON 檔路徑）：放 publish
  bundle 同名字段（`youtube_uploader.write_publish_bundle(
  subtitle_evidence=...)`，或公開時 `SUBTITLE_EVIDENCE_PATH`
  環境變數指向審查後產生的 JSON），或內嵌逐幕證據清單的
  `subtitle_evidence` 欄。格式見 `media/subtitle_gate.py`
  docstring：`duration_seconds`、畫面尺寸、逐幕
  `narration_text`／`subtitle_text`／`emphasis`／
  `subtitle_bbox`／`font_size_px`／`line_count`／`occluders`
  （logo/credit/host/card bbox），與 `frame_checks`。
- 逐幕檢查：字幕非空、與旁白對位（濃縮短句可，貼錯幕擋）、
  強調字幕數占比 ≤25% 且時長占比 ≤20%、字幕 bbox 在專屬
  保留區內（預設底部帶，各線以 `reserved_zone` 覆寫）、與
  logo/Credit/主播/圖卡 bbox 不重疊、字級下限（相對畫面高
  2.6% 且 ≥24px）、行數 ≤2。
- 每 10 秒抽幀：`scripts/frame_check_10s.py` 產 checklist
  （含字幕存在/可讀/遮擋欄）與 `subtitle_frame_checks.json`
  骨架；執行者逐張親眼核對後填 `subtitle_visible`／
  `subtitle_readable`／`subtitle_occluded` 併入
  `subtitle_evidence.frame_checks`。未填（null）、任一張
  不通過、時間覆蓋有缺口（首張 >10s、間隔 >10.5s、末張未到
  片尾前 10 秒內）一律擋。抽幀證據不代替整片看完聽完。
- 接線：`strict_review_reasons` 納入字幕理由（證據內嵌全查；
  一般 scene 清單只查明確帶字幕/幾何欄位的幕的實際缺陷）；
  字幕實際缺陷比照宣稱不符硬擋含不公開驗收版。bundle 公開
  複核字幕證據：未傳證據（舊產物）公開 fail-closed，不公開
  驗收版放行先看片補證據。好書深潛 publish、引流 Shorts
  上傳已接同一閘門（`SUBTITLE_EVIDENCE_PATH`）；比特汪管線
  有自有更嚴的字幕引擎閘門（覆蓋率／火焰字 ≤15%／bbox／
  overlay 像素檢查），但尚未產出 subtitle_evidence 供公開
  複核。其餘產線生產端尚未產出 subtitle_evidence 前，公開
  會被本閘門擋下，須補證據不得繞過。

## 執行者流程（程式擋不住的部分）

1. 成片產出後，整片逐幕親眼看完、聽完（不是抽幀、不是看 log）。
2. 逐幕填證據清單：宣稱、實際畫面、截圖證據、通過與否。
3. 任一幕不合格：擋交付／公開，重做或修復後重新整片逐幕審查，
   證據清單重寫，不得沿用舊清單。
4. 證據清單隨 manifest／publish bundle 帶入閘門，通過才公開；
   回報附證據清單與自檢結論。
