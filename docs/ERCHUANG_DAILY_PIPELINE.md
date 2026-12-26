# 二創每日一篇管線（Mo 2026-12-24 20:18）
分工：Muse 每日找題、寫稿、備素材參數與事實護欄 spec；程式照固定版型組裝。
版型：I 真實訪談節錄（原片全幅、左黃關鍵詞、來源標籤、原片白字翻譯、底部評論黃字+評論聲穿插）；
E 以太喵大隻 VTuber 評論（庫片段整幅不去背、左資訊右主播、底字幕）；C 數字圖表（非得用才用、合理性匹配）。
比例：以太喵評論絕大多數 > 訪談 > 圖卡最少（scaffold 閘門 C<=1/3、I>=1）。
縮圖公式：左 2 行超大粗字白/黃/紅高對比、紅/黃橫幅疑問句、右單一主體半幅、黃箭頭、深色圖表底。
流程：spec.json -> scripts/erchuang_scaffold.py -> episode build（Azure HsiaoChen、3.2s 節流防 429）-> 逐幕證據幀 -> unlisted 上傳（Mo 同意才公開）。
事實護欄必填：數字歸屬、日期時區、因果未證明標示、rough notes 等定性。

## 選題與影響分析（Mo 20:21）
只做加密貨幣與總經相關主題。找到訪談目標後理性分析對加密貨幣的好處/壞處/實際影響，
影響當縮圖內容，評論與影片講實際影響。spec 必填 impact: {benefit, harm, actual_impact,
verified_numbers, timeline_coincidence, causality_proven: false 標示}；因果未證明不得宣稱。
## Azure 免費 STT / 語音翻譯接法（Mo 2026-12-26）
訪談原聲字幕改用 Azure Speech 免費額度（同一把 key，STT 5 小時/月、
Speech Translation 5 小時/月，見 docs/AZURE_FREE_RESOURCES.md）：
選定節錄後跑 `python scripts/azure_free.py stt <clip> --language en-US --srt out.srt`
拿逐句時間軸核對翻譯字幕對位；或 `speech-translate <clip> --from en-US --to zh-Hant`
一次拿原文+中文譯文當字幕初稿，數字與專名再校對。查核段引言以 STT 原文為準。
用量自動寫 data/azure_free_usage.jsonl，80% 警告、95% 停用走原流程。
