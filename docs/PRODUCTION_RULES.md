# 製片規則控制台

本文件整理兩條正式製片 Workflow 會主動中止影片製作的可調整門檻。每次執行都會在 GitHub Actions 的 **Summary** 顯示實際生效值；手動執行時可直接在 Run workflow 表單修改，不需要改 Python 程式。

- 每日晨報：Actions → Render and Upload Podcast → Run workflow
- 深度故事：Actions → Minimal Story → Run workflow

表單值只套用於該次執行。未填寫或排程執行時使用下列預設值。設定不合法或互相矛盾時，會在正式製片前明確中止並指出參數，不會靜默採用其他數值。

## 1. Render and Upload Podcast

| Workflow 表單欄位 | 預設 | 作用／失敗條件 |
|---|---:|---|
| rss_min_articles | 5 | 新鮮、去重後的新聞篇數不足即停止 |
| rss_min_publishers | 3 | 獨立新聞來源數不足即停止 |
| rss_max_articles_per_publisher | 4 | 每個來源可貢獻的新聞上限 |
| rss_candidate_limit | 10 | RSS 事件候選數上限，也控制全文補抓範圍 |
| rss_freshness_hours | 36 | 超出時間窗口的新聞會被排除 |
| rss_min_body_chars | 120 | 新聞正文／摘要的最低字數，標題不計 |
| rss_leading_selection_count | 4 | 正文深度檢查前幾篇候選 |
| rss_min_substantive_articles | 3 | 前段候選中正文達標的最低篇數 |
| rss_min_research_items | 1 | 研究 RSS 最低可用篇數，不足即停止 |
| rss_research_window_days | 7 | 研究 RSS 回溯窗口 |
| job_timeout_minutes | 180 | GitHub Actions 工作最長執行時間 |

參數間有一致性檢查：最低新聞篇數不能大於候選上限；正文檢查篇數不能大於候選上限；深度新聞最低篇數不能大於正文檢查篇數。

## 2. Minimal Story

### 原稿大小分段與目標字數

| Workflow 表單欄位 | 預設 | 作用 |
|---|---:|---|
| source_min_chars | 100 | CHATGPT.TXT 最低字數；不合格即停止，不會改用 RSS |
| target_small_source_max | 8,000 | 小型原稿分段邊界 |
| target_medium_source_max | 16,000 | 中型原稿分段邊界 |
| target_long_source_max | 30,000 | 大型原稿分段邊界；超過為超大型 |
| target_small_min_chars / target_small_max_chars | 3,000 / 10,000 | 小型原稿口播目標 |
| target_medium_min_chars / target_medium_max_chars | 3,000 / 10,000 | 中型原稿口播目標 |
| target_long_min_chars / target_long_max_chars | 3,000 / 10,000 | 大型原稿口播目標 |
| target_very_long_min_chars / target_very_long_max_chars | 3,000 / 10,000 | 超大型原稿口播目標 |

### 會直接阻擋逐幕濃縮或語音合成的門檻

| Workflow 表單欄位 | 預設 | 作用／失敗條件 |
|---|---:|---|
| transcript_min_ratio | 0.85 | 濃縮後口播低於目標下限的此比例即停止 |
| transcript_max_overrun_percent | 0 | 不允許超過本集口播目標上限 |
| pre_tts_max_chars | 10,000 | 開始 TTS 前的口播字數硬上限；超過即停止 |
| max_narration_minutes | 36.5 | 以實際合成語音時長再次檢查 |
| job_timeout_minutes | 120 | GitHub Actions 工作最長執行時間 |

**重要：一般模式統一使用 3,000～10,000 字元。** 四種原稿規模只用來區分原稿長度，不再套用不同的口播字數區間；一般模式不允許超出 10,000 字元，TTS 前也會再做一次 10,000 字元硬上限檢查。實際旁白時間與 Workflow timeout 仍獨立檢查。

## 3. 如何調整

1. 打開 GitHub 專案的 Actions。
2. 選擇 Render and Upload Podcast 或 Minimal Story。
3. 點選 Run workflow。
4. 表單會顯示該產線可調整的數值與說明；只修改本次需要的欄位。
5. 執行後打開該次 Run 的 Summary，確認真正生效的值，再看失敗訊息。

先用 test_mode=true 驗收影片，不要因為放寬字數就同時打開 YouTube 上傳。

### 成片影格品質門檻（兩條產線共用）

| Workflow 表單欄位 | 預設 | 作用／失敗條件 |
|---|---:|---|
| visual_black_mean_threshold | 7 | 抽樣影格平均亮度低於此值，且標準差也低於門檻時標記近乎全黑 |
| visual_black_std_threshold | 5 | 與平均亮度門檻共同判斷近乎全黑影格 |
| visual_duplicate_difference_threshold | 1 | 相鄰影格平均差異低於此值視為近似重複影格 |
| visual_stall_ratio_threshold | 0.85 | 近似重複影格比例達此值時標記疑似停格 |
| visual_still_run_warning_seconds | 24 | 主影片連續停格達此秒數會產生警告，現行發布閘門會阻擋主影片發布 |

這組數值會影響成片影格警告；調低或調高都會改變誤報／漏報風險。每次執行的 Summary 會列出實際值。抽樣間隔與最多抽樣數維持固定，以避免用降低抽查密度來讓品質檢查通過。

## 4. 不提供關閉選項的固定安全檢查

以下檢查不是「篇幅偏好」，而是防止錯誤內容或損壞成品流出的結構性安全條件：

- Mini Story 原始章節必須可辨識；每幕需有獨立且非空的口播，不能靜默遺漏章節或改用其他來源。
- 口播、投影片錨點、字幕及時間軸必須完整且一致。
- 輸出影片必須通過 FFprobe 影音串流與檔案有效性檢查。
- 發布前必須通過既有 Production QA、視覺品質阻擋條件與 publish_bundle.json 安全檢查。
- 嚴格審查鐵則（Mo 2026-12-22 12:28，docs/STRICT_REVIEW_GATE.md）：交付／公開前整片逐幕親眼看完聽完、逐幕核對宣稱 vs 畫面（宣稱真實截圖的幕素材必須 official_screenshot 類別）、附逐幕證據清單、QA not_checked 不得 publish；抽幀量測 QA 分數 log 不算驗證，不合格擋交付／公開，無關閉選項。
- YouTube 發布安全閘門不能透過這個控制台關閉。

這些規則仍可能因原稿缺漏、外部 API／AI 配額、TTS 服務、素材下載、FFmpeg、Chromium 或 GitHub runner 問題而失敗。這些屬於輸入／服務／執行環境故障，不應用放寬內容門檻來掩蓋。每次 Run 的 Summary 與錯誤訊息會分別列出有效規則和失敗原因。

## 5. 調整原則

- 調整門檻只改變「允許的範圍」，不會自動縮寫或補完腳本。
- 放寬字數不代表影片品質必然變好；TTS 時間、製片時間、GitHub runner timeout 仍須一起考量。
- 不要為了讓 Workflow 綠燈而關閉章節完整性、時間軸、影音有效性或發布 QA。


### 長篇旁白模式（本次新增）

Minimal Story 的 Run workflow 表單新增 `long_narration`，預設為 `false)，不影響一般集數。只有長篇專題需要 20,000～22,000 字元口播時才開啟；開啟後本次執行會使用：

| 規則 | 長篇模式設定 |
|---|---:|
| 超大型原稿口播目標 | 20,000～22,000 字元 |
| TTS 前口播硬上限 | 25,000 字元 |
| 實際旁白最長時間 | 90 分鐘 |
| GitHub Actions 工作上限 | 240 分鐘 |

一般模式統一使用 3,000～10,000 字元口播目標、10,000 字元 TTS 前上限、36.5 分鐘旁白及 120 分鐘工作上限。長篇模式仍必須通過來源 SHA-256、章節覆蓋、JSON 結構、角色梗、TTS 與成片品質檢查；它只放寬本次長篇所需的字數與時間，不會略過任何品質閘門。測試時仍使用 `test_mode=true`、`enable_youtube_upload=false`。
