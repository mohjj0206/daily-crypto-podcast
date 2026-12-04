# Mini Story 文字、字幕與角色梗 QA 紀錄

## 本次測試基準

- GitHub Actions Run: 46323473454
- 測試模式：TEST_MODE=true；ENABLE_YOUTUBE_UPLOAD=false
- 程式版本：13dad088e0a4e0721ed1cc6455a3b1dc6f336002
- 輸出：story_main.mp4（442.416 秒）、story_short.mp4（32.267 秒）

## 根因

1. `scripts/story_schema.py` 對 `big` 標題做 `[:16]`、對每個 `lines` 做固定字數切片；指標與圖表標籤也有固定字數切片。文字在進入 HTML 前就已被刪除。
2. `build_minimal_story.py` 的開場標題與摘要拆句另有 `[:16]`、`[:MAX_LINE_CHARS]` 與最多四行的硬限制，造成第二層截斷。
3. `media/story_subtitles.py` 把同一個 TTS 事件按像素寬度拆成多個 ASS Dialogue 事件，再按寬度分配不同時間；同一句話因此被分段輪播。舊清理器也刪除了標點，進一步破壞語意線索。
4. `media/story_slides.py` 與 Mini Story Shorts HTML 把已講過的重點設為 opacity 0 / visibility hidden，因此畫面永遠只留下當下的一句，而不是逐步累積。
5. Mini Story 寫稿流程沒有呼叫 `scripts.editorial.sample_host_catchphrases()`；口頭禪資料庫存在，但這條產線沒有接入，所以以太喵、比特汪的招牌冷笑梗逐漸消失。

## 本次修正

- 完整保留標題、重點、KPI、圖表標籤及摘要文字；由 HTML/CSS 按畫面寬度換行，不再以字數裁切。
- 主片及 Shorts 的同一 TTS 口播事件只產生一個字幕時間區間；超寬文字以 ASS 同步換行顯示，保留標點與原始語句順序。
- 已講述的投影片重點改為持續留在畫面，當前重點高亮；KPI 卡片與圖表在揭示後維持可見至本頁結束。
- 恢復資訊圖解層次：主標題、KPI 卡、圖表與重點卡片重新形成分層版面，而不是只有單句浮在背景影片上。
- Mini Story 與自訂深度素材兩條寫稿路徑都會取得貓狗主持人口頭禪候選，要求每集自然選用 1～2 句，不連續堆疊、不犧牲研究資訊。
- 新增 `story_editorial_audit.json`，記錄候選口頭禪、實際命中句、主持人發言數及貓狗語氣表達數。
- Actions 預覽 Artifact 保留 `story_visual_timeline.json`、兩份 ASS 字幕與角色梗稽核 JSON，方便逐項追查。

## Run 47056656508 失敗根因與修正

- Run 47056656508 的直接停止點不是 Actions 時間上限：第 25 頁的 `.insight` 文字超出下方 20% 安全區，版面驗收依設計中止錄影。
- 原診斷分類只識別舊版英文版面錯誤訊息，將這次中文版面失敗錯標成 `stage_timeout`；現在會分類為 `slide_layout_validation_failed`。
- 根因之一是 capture fitter 把標題縮到 70%，卻把其他文字放大到 200%，再限制最多只縮小 30%；分割畫面遇到長句時很容易超出安全區。現在標題維持原始大小、正文採原始大小的 90%，並允許最多縮小 45%，仍保留標題大於正文的層級。
- Pixabay 瀏覽器解碼等待由 8 秒＋4 秒縮短為 3.5 秒＋2 秒；無法播放的素材仍走既有原生動態背景備援，不會中斷旁白或錄影。
- 該次 45 頁分鏡在第 25 頁前已耗盡 40 次下載與 8 次圖片搜尋額度；單集下載上限提高至 60、圖片搜尋上限提高至 12，避免長篇 MINI STORY 太早用盡素材額度。

## 預製 JSON 主持人角色梗驗收補充

- 預製 JSON 路徑必須讀取與 DAILY 共用的 `knowledge_base/host_catchphrases.json` 作為主持人口吻參考。
- 每集至少 3 段實際口播角色梗，且至少 2 組相鄰的男女主持人接梗；完整稽核包含 `mascot_moment_count`、`banter_exchange_count` 與實際台詞。
- 候選口頭禪存在但實際口播為零，或只有單人角色詞而沒有雙人互動，不可視為通過。
- `CHATGPT.TXT` 與 JSON 的 SHA-256 綁定不變；新增笑點時兩份檔案必須同步更新。

## 驗收原則

- 標題與專有名詞不得在 schema 正規化或頁面整理時被截斷。
- 一段 TTS 事件只能對應一個字幕事件；換行不能改變顯示時間。
- 投影片重點必須累積顯示，不能只顯示最新一點。
- 角色梗候選與實際口播需留存稽核記錄；如果候選存在但實際使用為零，應視為寫稿品質警訊，而不是默認通過。
- GitHub Actions 單元測試只能驗證程式規則；合併後仍須用 TEST_MODE 預覽影片逐頁驗收視覺效果，且不得上傳 YouTube。
