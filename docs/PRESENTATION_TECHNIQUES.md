# 簡報技巧登錄表（Mo 2026-12-15）

24 種技巧全保留＋擴充至 34 種，全部程式繪製（PIL）、GitHub 可重現。
依數據性質自動選（KIND_PRESENTATIONS），同集組合不重複、跨集輪替避呆板；
驚艷五手法依情境提示進正式流程（開場數字衝擊、段落標題、結尾清單卡）。

| 程式名 | 技巧 | 適用情境 |
|---|---|---|
| line_trend | 走勢折線圖 | 走勢 |
| pie_chart | 圓餅圖 | 佔比 |
| donut_share | 甜甜圈佔比圖 | 佔比 |
| bar_compare | 水平長條圖 | 走勢、比較、排名、價格、單一數字 |
| column_compare | 直欄比較圖 | 走勢、比較、排名 |
| share_bar | 佔比條 | 佔比 |
| ranking_list | 排行榜條列 | 比較、排名、事件、文字重點 |
| heatmap_tiles | 漲跌熱力格 | 比較、排名、價格 |
| vs_cards | 雙幣 VS 卡 | 比較、價格 |
| progress_ring | 百分比進度環 | 佔比、指數、單一數字 |
| milestone_steps | 階梯里程碑 | 走勢、排名 |
| flow_arrows | 資金流向箭頭 | 比較 |
| mini_bars_array | 小圖陣列 | 走勢 |
| timeline_events | 時間軸事件 | 事件、文字重點 |
| news_card | 新聞事件卡 | 事件、單一數字、文字重點 |
| gauge_arc | 恐懼貪婪弧形儀表 | 指數 |
| index_gauge | 指數儀表 | 指數 |
| price_change | 價格漲跌卡 | 價格 |
| bignum_cards | 大數字卡 | 比較、佔比、指數、價格、單一數字、文字重點 |
| number_impact | 數字衝擊幕 | 價格、單一數字 |
| section_title | 段落標題幕 | 事件、文字重點 |
| translucent_card | 圖表半透明卡疊真實背景 | 比較、佔比 |
| full_bigtext | 全幅照片巨字 | 價格、單一數字 |
| checklist_card | 可截圖清單卡 | 事件、文字重點 |
| candlestick | K線蠟燭圖 | 走勢、價格 |
| waterfall | 價格階梯瀑布圖 | 走勢、比較 |
| area_stack | 面積堆疊圖 | 走勢、佔比 |
| radar | 雷達圖 | 比較 |
| funnel | 漏斗圖 | 比較、排名 |
| scatter | 散點關係圖 | 比較、排名 |
| thermometer | 溫度計目標進度 | 指數、單一數字 |
| countdown_card | 倒數計時卡 | 事件 |
| quote_card | 對話氣泡引用卡 | 事件、文字重點 |
| headline_card | 報紙頭條卡 | 事件、價格、單一數字、文字重點 |

## 各線能力盤查（Mo 2026-12-16 18:40 定版）

方向：每個能生成影片的程式都要有能力使用技巧庫（依型態取適合
子集），不是只排除無意義縮放。共用介面
`media/presentation_capability.py`（`LINE_TECHNIQUES` /
`choose_for_line` / `render_technique` / `technique_frames_html` /
`count_up_text`），繪製實作只有一份
（`media/scene_engine/presentation.py`）。

| 產線 | 程式 | 接通前 | 接通後 |
|---|---|---|---|
| 日報 | scene_engine | 34 | 34 |
| 好書深潛/story | media/story_slides.py | 0（HTML 長條） | 28（book）/34（story） |
| Shorts | media/short_renderer.py | 0 | 22（直式子集） |
| 喵懂教學 | media/tutorial_cards.py | 0（外部圖） | 30 |
| 老莫段 | scripts/build_laomo_segment.py | 0（自有卡） | 25（電視卡子集） |

正式產出三斷言（`media/scene_engine/verify.py`
`presentation_gate_reasons`，build_and_upload publish gate 裁決）：
presentation 覆蓋率 100%、照片幕時長佔比 ≤45%、planner
violations 非空擋公開；test mode 只警告。小樣腳本標
`SAMPLE_ONLY`，禁止產正式片。
