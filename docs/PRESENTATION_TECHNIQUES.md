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

## 2026-12-18 新增定版（學自「一起學投資」量子集，Mo 指示套用到所有版型）

程式定版：`presentation_techniques.py`（含 `validate_scene`），測試 `tests/test_presentation_techniques.py`。不改已公開影片，之後新片一律套用，與上方 34 技巧庫並用（選技巧時先物件化）。

1. **數字物件化**：比例=100格方格圖、篩選=兩疊、競賽=雙賽道、流程=步驟列高亮、對比=左右物件隱喻、佔比=物件堆疊。數字先變畫面再講結論，裸座標圖非預設。
2. **逐步揭露同步**：先給框架、答案留空，旁白/字幕講到才揭露；流程模板不換頁只移高亮。視覺節拍每5–12秒新元素，字幕每2–4秒。
3. **三層文字**：左上眉標（章節）→中央結論大標→標籤＋來源日期小字。
4. **色彩語意固定**：青=主體/資產、橘=對方/目前步驟、粉紅紅=警告笑點、綠=通過完成，全頻道一致。
5. **素材無填空**：每幕素材跟當句旁白息息相關，口白字幕動畫同步；對不上的素材不用。
6. **動態克制**：硬切為主；強調=背景壓暗+超大字同步旁白；無花俏轉場、無逐字打字機。
7. **主持縮小錨點**：開頭可置中，進簡報後縮右下角約≤18%寬（老莫例外，人物即主體）。

避開參考影片缺點：字幕不遮步驟列/來源小字；主持不遮內容；文件小字不密（標籤字≥28px，過密改物件化或拆幕）；裝飾插圖無資訊增量不用；同一圖解靠內部高亮推進不停留過久。

各版型套用：日報數據幕物件化+雙主持縮角落；好書深潛條列逐步揭露同步聽書旁白；喵懂幣圈春聯邊框/A版窗式、框內簡報主體、貓小隻右下角動畫零去背；短影音 hook 壓暗大字+單一物件化數字；新手課程四步流程高亮+截圖逐步揭露；老莫 TV 卡物件化逐步揭露、字幕不遮步驟列。

## 2026-12-19 輪替修真（Mo：全部技巧輪流用，學新不得忘舊）

盤點：圖表技巧 34 種（ALL_TECHNIQUES）＋2026-12-18 七項定版
規則（常駐）＋2026-12-19 新增疊加技巧 10 項
（presentation_techniques.LEARNED_TECHNIQUES，只增不刪）。
各線歷史檔盤點（2026-12-19）：日報僅 1 集紀錄（2026-12-14，
bar_compare/price_change/index_gauge/amount_compare），
book/shorts/story/tutorial/laomo 歷史檔皆空——歷史只存
Actions cache 不回 repo，cache 過期即歸零，決定性排序便
每次選同幾項，這是「固定那幾項」根因。

機制：choose_presentation 類型層級歷史罰分＋長期未用加權
（從未用/越久未用罰分越低）＋總次數拉平分布；歷史保留
14→40 集；新手（beginner=book 子集）/喵懂（miaodong=
tutorial 子集）各有獨立歷史檔；疊加技巧
choose_overlay_techniques 同樣依歷史輪替。成效差只降頻，
技巧永不移除。模擬證據：tests/
test_presentation_rotation_all_lines.py（8 版型各連跑 6 集，
日報 10 集覆蓋 34/34，相鄰同 combo ≤1/8，單一技巧 ≤4 次；
疊加 10 項 4 集內全輪到）。

## 2026-12-20 自學進化 10 輪新增技巧
Mo 指令：自己找當紅財經/幣圈影片學習、實戰小樣、看片檢討、修硬傷，迭代 10 輪。
紀錄：~/workspace/goals/goal/hidden_files/self-evolution-10-rounds-2026-12-20.md
新增疊加技巧（只增不刪，choose_overlay_techniques 輪替）：無框全幅視覺、
30fps 平滑滾動數字、頭條螢光筆、資金流向粒子、衝突數字對開場、主持說話聲波環錨點。
鐵則不變：數據查證不編造、來源日期上畫面、主持不遮字幕、品牌資產不換臉。

## 2026-12-20 自學進化 R11-R15 新增技巧
新增疊加技巧 5 項（只增不刪，choose_overlay_techniques 輪替，
LEARNED_TECHNIQUES 合計 21 項）：電影感滿版素材
（實景/生成素材滿版打底）、慢推調色（慢推 8-12%＋統一調色
顆粒 vignette）、主播窗 punch-in（主播庫片段整幅圓角窗＋
說話者 punch-in，整幅使用不去背）、音效設計落點
（whoosh 換場/impact 數字落點/riser 揭曉）、數字落地儀式
（easeOutExpo 滾動 1.6s＋落點停留＋標籤後出）。

## 合理性檢查與匹配順序（Mo 2026-12-24 11:04-11:05）

技巧不得為了輪替亂配。匹配順序：先由數據形狀與主題語意決定候選
（單一數字→大數字/比例；兩值對比→對照；時間序列→折線/柱狀；
占比→圓餅/堆疊；流程→步驟；對話→氣泡帶台詞；聲音主題→音波；
網路主題→訊號弧；多框每框完整意義標籤），適配為主排序（資格
過濾），輪替/歷史罰分只在適配候選內次要排序。

- 註冊表 `TECHNIQUE_SHAPES`（presentation_techniques.py）每項宣告
  適用形狀，未宣告預設不合格（fail-closed）。
- planner 每幕 log `[Rationality] shape=… candidates=… chosen=…`。
- 無適配技巧自動降級安全預設（大數字卡/素材全幅+字幕/條列），
  合理性檢查失敗自動換預設並 log，整片照常產出不卡片；只有
  事實錯誤/內部標籤/同文重複等硬錯誤才擋公開。
- 回歸測試 tests/test_rationality_matching_20261224.py（五幕形狀：
  單柱圖、ETF音波、空名牌、WiFi弧、三框碎片＋降級不卡片）。

## 合理性第二批與內部品質門檻（Mo 2026-12-24 13:21-13:22）

Mo 隨便抓十張截圖仍見奇怪畫面，定調：做好的先不要公開；
把關不過的影片不要發給他看，直接繼續修改（品質約 15/100）。
日報取消自主公開（unlisted 等 Mo 同意）之上加內部品質門檻。

程式落實 `media/rationality_gate.py`（渲染前靜幀檢查＋繪製守門
共用，strict_review_gate 接線，理由前綴 rationality_ 硬擋公開）：

1. 雷達圖至少 5 同口徑維度，3 值/混年增月增排除降級橫條。
2. 多框每框 label+value 完整意義，旁白碎片降級單卡。
3. 柱標籤須可區分（現價/最大痛點），衍生百分比不另畫柱。
4. 英文專有名詞換行不斷字（Deribit）。
5. 同值數字同幕只呈現一次（+3.6% 與 3.6 禁止）。
6. 空框/空條/單字條/佔位詞禁止，無內容不畫。
7. VS 兩側須實質內容，空標題框禁止。
8. 框不得壓標題、框框不得重疊（碰撞檢查）。
9. 科學記號禁止（1.21e+10→121 億），零值框禁止。
10. 內部品質門檻 internal_quality_gate：合理性理由 >0 即
    send_to_mo=False、publish=False，執行者降級安全呈現重組
    不合格幕、重新檢查；達標（理由 0）才送 Mo 看 unlisted，
    Mo 同意才公開。排程交接：日報渲染後先跑此門檻，未達標
    不得回報連結給 Mo、不得公開，修到達標才送。

回歸測試 tests/test_rationality_batch2_20261224.py（十張截圖形狀）。

## 敘述／主題突顯技巧 41–48（Mo 2027-01-01，學 mTKxHp2ychA）

只學結構手法、內容自創；程式落點 `scripts/storytelling_presentation_gate.py`
（TECHNIQUES 登錄＋fail-closed 閘門），Hub §19，quality_gate 必含
`storytelling_presentation`。

| 編號 | 技巧 | 用在哪 |
|---|---|---|
| 41 | 標題衝突數字＋反直覺判決＋範圍兌現數 | 全線標題/縮圖 |
| 42 | 三級判決章（先做/先觀察/先跳過） | 週報/底部/防詐/好書/Shorts 每段結尾 |
| 43 | 排名反轉敘事（最熱門反而先跳過） | 長片開頭與段落排序 |
| 44 | 親測標示（親自查證/僅引用） | 全線逐段 |
| 45 | 每段固定節拍（是什麼→場景→代價→注意→判決） | 長片章節 |
| 46 | 成本帳＋負面清單（不用做什麼） | 週報/底部/防詐/Shorts |
| 47 | 一次一個＋重疊只留一個 | 教學/清單型段落 |
| 48 | 只選一個收尾（依觀眾分流一件事） | 全線結尾記憶點 |

## 折線圖呈現技巧 75–81（Mo 2027-01-02，學 mETUNvYJApk 折線靈活度）

查核限制：抓取時 YouTube 429、vidIQ 點數 0，未取得逐字稿畫面，
不宣稱逐幕參數；依 Mo 點明方向落地，根因是我方 charts.py 無折線
型別。程式落點 `media/scene_engine/charts.py` line_trend＋
`scripts/line_chart_gate.py`，Hub §25。

| 編號 | 技巧 | 用在哪 |
|---|---|---|
| 75 | 逐段畫出跟旁白走（線頭＋當前值） | 週報/底部/價格曲線 |
| 76 | 事件標記釘在線上（線到才出現） | 公告/崩盤/政策時間點 |
| 77 | 軸誠實（刻度單位、截斷軸明標） | 全線折線 |
| 78 | 局部放大＋全圖小窗 | 細節區間講解 |
| 79 | 多線對照直接標名 | BTC vs ETH/對照組 |
| 80 | 區間漲跌程式算 | 高點到現在跌幅 |
| 81 | 標註節制≤7、數字只出現一次 | 全線折線 |
