# TTS Voice Audition — 第二輪（語速＋音色）

本輪以使用者已接受的 **1.2 倍最終語速** 為基準，重點從「不同語速」轉為「不同音色的自然度與主持人辨識度」。使用既有 `GOOGLE_TTS_KEY`，不需要 Azure 憑證。

## 執行方式

GitHub Actions → TTS Voice Audition → Run workflow。完成後下載 Artifact：`tts-voice-audition-<run number>`。每組 MP3 都先播比特汪，再播以太喵；另附男女聲獨立音檔、JSON 與 Markdown 報告。

## 六組比較

1. A｜現行台灣 WaveNet，Google 原生 1.2 倍：正式基準。
2. B｜現行台灣 WaveNet，Google 原生 1.0 倍：只作為原生語速差異參照。
3. C｜現行台灣 WaveNet，1.0 倍合成後以 FFmpeg atempo 1.2 倍加速：檢查保留音高加速的偽影。
4. D｜現行台灣 WaveNet，1.0 倍加語意停頓：只作停頓效果參照。
5. E｜Chirp 3 HD Orus（男）／Kore（女）：新一代音色；1.0 倍合成後保留音高加速至 1.2 倍。
6. F｜Chirp 3 HD Puck（男）／Zephyr（女）：另一組 Chirp 3 HD 音色；同樣以保留音高方式達到 1.2 倍。

## 口音與技術限制

Google 官方目前將 Chirp 3 HD 中文列為 `cmn-CN`（中國普通話），並未列出 `cmn-TW` 台灣國語。因此 E/F 是「自然度探索組」，不能預設適合頻道。即使音色更自然，只要口音、用詞聲調不符合台灣觀眾習慣，就不應採用。

Chirp 3 HD 組不傳送傳統 WaveNet 的 `speakingRate` 參數；先以原速合成，再以 FFmpeg `atempo=1.2` 做保留音高加速。請特別注意是否有金屬感、顫動、尾音破碎或節奏不自然。

## 評分重點

- 自然度：像真人主持，是否仍有明顯機械感。
- 台灣口音：聲調、咬字、慣用詞是否適合台灣觀眾。
- 比特汪：沉穩、可信、有分析感，不要過度播音腔。
- 以太喵：活潑、有親和力、有表情，但不要尖銳或過度卡通。
- 專有名詞：BTC、RSI、MVRV Z-Score、ETF 與數字是否清楚。
- 1.2 倍播放後，是否仍有呼吸感、停頓層次與清晰度。

## 正式流程隔離

本流程只生成試聽檔與比較報告，不會修改正式 TTS 設定、Daily／Mini Story 製片流程、字幕或時間軸，也不會上傳 YouTube。只有在聽完並選定音色後，才另行評估正式導入。
