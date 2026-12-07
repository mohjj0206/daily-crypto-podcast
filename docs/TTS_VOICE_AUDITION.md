# TTS Voice Audition

手動執行 GitHub Actions 的 **TTS Voice Audition**，即可生成三組相同稿件的雙主持人 MP3：

1. Google WaveNet A/B（現行正式配音基準）
2. Azure YunJhe + HsiaoChen
3. Azure YunJhe + HsiaoYu

## 必要與選用 Secrets

- 必要：`GOOGLE_TTS_KEY`（既有正式流程使用的 Google Cloud TTS API key）
- 選用：`AZURE_SPEECH_KEY`、`AZURE_SPEECH_REGION`（Azure Speech resource 的 Key 與 Region）

若未設定 Azure Secrets，Google 基準組仍會生成；Azure 組會在報告中標示 skipped。設定 Azure 前，請先確認 Azure Speech resource 的 F0 免費方案及所在區域可用性。

## 取得音檔

執行完成後，到該次 Actions run 的 Artifacts 下載 `tts-voice-audition-<run number>`。每組主 MP3 先播比特汪，再播以太喵；同資料夾另有各主持人的獨立音檔與 JSON/Markdown 報告。

此工作流程完全獨立，不會執行 Daily、Mini Story、影片渲染或 YouTube 上傳，也不會更動正式 TTS 設定。
