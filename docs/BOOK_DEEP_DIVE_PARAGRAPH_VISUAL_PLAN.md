# Book Deep Dive 逐段視覺製片規格

本文件以逐字稿每一個「主持人 A/B」口播區塊為一個段落。每段都必須有視覺處理，不代表每段都必須使用一支不同的 stock video。技術解釋、數據、流程、比較與風險判斷優先採原創簡報圖卡；適合建立情境的段落才使用 B-roll。

## 覆蓋盤點

| 集數 | 口播段落 | 已有素材錨點覆蓋段落 | 尚無實際素材錨點 |
|---|---:|---:|---:|
| EP01《加密貨幣之王》 | 54 | 14 | 40 |
| EP02《比特幣從頭學》 | 109 | 9 | 100 |

## 規範

1. 每個口播段落都有獨立 ID、旁白錨點、版型、圖卡標題、要點與 B-roll 搜尋方向。
2. existing_anchor_match 只代表 manifest 有對應錨點，不代表素材已下載、可播放或通過 QA。
3. visual_plan_only 代表已完成視覺規劃，尚無已核准媒體檔；正式影片應以原創圖卡補位，不能出現空白畫面。
4. 影片素材必須確認實際畫面、解析度、片長、來源頁及授權；搜尋頁不是素材檔。
5. 同一支 stock clip 不可連續重複充數；真實人物、公司、政府機關不得用概念 B-roll 冒充。
6. 圖卡使用 evidence、timeline、process flow、comparison、risk matrix、stakeholder map、decision framework 等不同版型。
7. 所有數據必須有研究檔來源；沒有來源就用不帶數字的概念示意。

## 檔案

- EP01：assets/book_deep_dive/crypto_king/paragraph_visual_plan.json
- EP02：assets/book_deep_dive/crypto_politics/paragraph_visual_plan.json
- EP02 素材策展：assets/book_deep_dive/crypto_politics/VISUAL_ASSET_RESEARCH.md

## 狀態定義

- existing_anchor_match：manifest 已有錨點，待媒體下載、預覽與驗收。
- visual_plan_only：已完成視覺設計，尚未取得已驗收素材。
- acquired_and_approved：下載、預覽、授權及相關性檢查全部通過後才能設定。
