# TTS Voice Audition — 第二輪（音色比較）

本輪採用使用者已確認可接受的 **1.2 倍最終語速**，主要比較聲音本身的自然度、口音與主持人角色辨識度。使用既有 `GOOGLE_TTS_KEY`，不需要 Azure 憑證。

## 執行方式

GitHub Actions → TTS Voice Audition → Run workflow。完成後下載 Artifact：`tts-voice-audition-<run number>`。每組 MP3 都先播比特汪，再播以太喵；另附男女聲獨立音檔、JSON 與 Markdown 報告。

## 四組音色

1. A｜台灣國語 WaveNet B（男）／A（女）：目前使用的基準音色，Google 原生 1.2 倍。
2. B｜台灣國語 WaveNet C（男）／A（女）：只替換比特汪男聲，女聲固定，確認台灣口音下是否有更合適的男聲。
3. C｜Chirp 3 HD Orus（男）／Kore（女）：新一代音色，原速合成後以保留音高方式加速至 1.2 倍。
4. D｜Chirp 3 HD Puck（男）／Zephyr（女）：另一組新一代音色，同樣加速至 1.2 倍。

**所有最終音檔均以 1.2 倍語速播放。** A/B 使用 Google 原生 speakingRate=1.2；C/D 因 Chirp 3 HD 不使用傳統 speakingRate 參數，先以原速合成，再以 FFmpeg atempo=1.2 做保留音高加速。

## 口音注意

Google 官方目前將 Chirp 3 HD 中文列為 `cmn-CN`（中國普通話），並未列出 `cmn-TW` 台灣國語。因此 C/D 只是自然度探索組，不能預設適合頻道。即使聲音更自然，只要口音、聲調或用詞不符合台灣觀眾習慣，就不應採用。

## 評分重點

- 自然度：是否像真人主持，機械感是否明顯降低。
- 台灣口音：聲調、咬字與慣用詞是否適合台灣觀眾。
- 比特汪：沉穩、可信、有分析感，不要過度播音腔。
- 以太喵：活潑、有親和力、有表情，但不要尖銳或過度卡通。
- 專有名詞：BTC、RSI、MVRV Z-Score、ETF 與數字是否清楚。
- 1.2 倍播放後，是否仍有呼吸感、停頓層次與清晰度。

## 正式流程隔離

試音 workflow 本身只生成試聽檔與比較報告，不會直接修改正式製片流程或上傳 YouTube。正式採用規格與後續正式整合狀態，請以下方「正式採用規格」為準。


## 正式採用規格（2026-12-07）

第二輪試音已選定 A 組作為頻道固定聲線。正式節目不採用 B/C/D 候選音色：

- 比特汪：Google Cloud `cmn-TW-Wavenet-B`。
- 以太喵：Google Cloud `cmn-TW-Wavenet-A`。
- Daily、Mini Story、Special Topic：Google 原生 `speakingRate=1.2`。
- 正式節目一律使用 SSML；情緒只調整音高、停頓及重點強調，不覆蓋全節目 1.2 倍語速。
- Mini Story、Special Topic 與 Evergreen Tutorial 主片／Shorts 會輸出逐句語音交付報告，記錄情緒分類、主持角色、設定聲線及 ffprobe 實測音檔秒數；Daily 保留既有報告。
- 報告會隨各節目的 production diagnostics artifact 一併保存。

這次正式導入會保留既有逐句實測音檔秒數作為字幕、主持人動畫及投影片時間軸依據；不使用 1/1.2 推算時間，也不改動節目內容與視覺製作規則。
