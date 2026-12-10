# Book Deep Dive 逐段視覺製片規格

本文件以逐字稿每一個「主持人 A/B」口播區塊為一個段落。每段都必須有視覺處理，不代表每段都必須使用一支不同的 stock video。技術解釋、數據、流程、比較與風險判斷優先採原創簡報圖卡；適合建立情境的段落才使用 B-roll。

## 覆蓋盤點

| 集數 | 口播段落 | 已有素材錨點 | 尚需製作視覺的段落 |
|---|---:|---:|---:|
| EP01《加密貨幣之王》 | 54 | 14 | 40 |
| EP02《比特幣從頭學》 | 109 | 0 | 109 |

## 製作規範

1. 每個口播段落在 paragraph_visual_plan.json 有獨立 ID、旁白錨點、版型、圖卡標題、內容要點與 B-roll 搜尋方向。
2. existing_anchor_match 只代表素材錨點已存在，不代表素材已下載、可播放或已通過視覺 QA。
3. visual_plan_only 代表已完成視覺設計，但媒體檔尚未取得；正式輸出應先以原創圖卡補足，不能放黑畫面或空白畫面。
4. 影片素材需逐筆確認實際畫面、解析度、時長、來源頁與授權；搜尋結果頁不是素材檔。
5. 同一支 stock clip 不可連續重複充數；史實人物、公司、政府機關不得用一般概念 B-roll 冒充。
6. 圖卡採 evidence、timeline、process flow、comparison、risk matrix、stakeholder map、decision framework 等多種版型，避免整集只有同一種模板。
7. 所有圖卡數據必須來自 BOOK_DEEP_DIVE_RESEARCH.json 的可追溯來源；無法核實的數字不顯示。

## 集數檔案

- EP01：assets/book_deep_dive/crypto_king/paragraph_visual_plan.json
- EP02：assets/book_deep_dive/crypto_politics/paragraph_visual_plan.json

## 狀態定義

- existing_anchor_match：manifest 已有錨點，待實際媒體取得及驗收。
- visual_plan_only：有完整視覺規劃，尚無已驗收媒體檔；原創簡報圖卡為首選補位。
- acquired_and_approved：只有完成下載、預覽、授權與相關性檢查後才能設定，不能人工預先宣告。
