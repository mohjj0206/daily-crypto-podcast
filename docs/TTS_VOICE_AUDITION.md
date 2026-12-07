# TTS Voice Audition — 第二輪

使用既有 GOOGLE_TTS_KEY，以目前正式使用的台灣國語 Google WaveNet 男／女聲做四組公平比較，不需要 Azure 憑證。

## 執行方式

到 GitHub Actions → TTS Voice Audition → Run workflow。完成後下載該次 run 的 Artifact：tts-voice-audition-<run number>。每組 MP3 都先播比特汪，再播以太喵；另附男女聲獨立音檔、JSON 與 Markdown 報告。

## 四組比較

1. A｜原生 1.2 倍：Google API 直接以 speakingRate=1.2 合成。
2. B｜原生 1.0 倍：Google API 以 speakingRate=1.0 合成，作為自然語速參照。
3. C｜保留音高 1.2 倍：先以 1.0 倍合成，再用 FFmpeg atempo=1.2 加速，避免單純提高播放速度造成音高上升。
4. D｜語意停頓：維持 1.0 倍，使用 Google SSML 在逗號、分號、句號及問號後加入不同長度的停頓；口播文字不變。

## 如何判斷

- A vs B：1.2 倍是否明顯加重機械感。
- B vs C：保留音高加速是否自然，留意金屬感、顫動及尾音。
- B vs D：停頓是否讓句子更有呼吸感、層次及語意。
- 四組都檢查台灣口音、數字清晰度、RSI／MVRV Z-Score／ETF 等術語，以及比特汪和以太喵的角色辨識度。

## 安全邊界

此流程只生成試聽檔與比較報告，不會修改正式 TTS 設定、Daily／Mini Story 製片流程、字幕或時間軸，也不會上傳 YouTube。只有在聽完並選定方案後，才另行評估正式導入。
