# Azure 免費資源盤點與導入（Mo 2026-12-26「免費用得到的全部用」）

原則：只用免費層、絕不付費升級。F0 超額 Azure 端直接拒絕（429）不扣款；
程式閘門更早擋：每月（UTC 自然月，台灣時間每月 1 日 08:00 重置）累計
達 80% 警告、達 95% 停用該服務走既有備援。Key 只放 GitHub Actions
Secrets，不進程式、不印出。統一入口 `scripts/azure_free.py`，
帳本 `data/azure_free_usage.jsonl`（每行一筆 JSON：
`{"ts","service","amount","unit","purpose"}`），`python scripts/azure_free.py usage`
看本月用量與 80% 警告。

## 已導入（同一把 Speech key，不用 Mo 做任何事）

| 服務 | 免費額度/月 | 用途 | 入口 |
|---|---|---|---|
| TTS（既有） | 500,000 字 | 以太喵/比特汪配音 | media/tts.py + media/azure_budget.py（不動） |
| Speech-to-Text | 5 小時 | 二創訪談原聲轉字幕（帶時間軸、可出 SRT） | `azure_free.py stt <audio> --language en-US --srt out.srt` |
| Speech Translation | 5 小時 | 訪談語音直接翻中文（原文+譯文雙字幕） | `azure_free.py speech-translate <audio> --from en-US --to zh-Hant` |

STT 走短音訊 REST（長檔自動切 55 秒段）；Speech Translation 官方只有
SDK（`pip install azure-cognitiveservices-speech`），workflow 已裝。
實測證據：`.github/workflows/azure_free_smoke.yml` 手動觸發，
結果 `docs/azure_free_smoke_result.json`。

二創流程接法：選定訪談片段後，先 `stt` 取得原聲逐句時間軸核對翻譯字幕
對位（句子對齊鐵則），或 `speech-translate` 一次拿原文+中文譯文當字幕
初稿，再人工/程式校對數字與專名；查核段引言以 STT 原文為準。
額度估算：每集原片節錄約 1–3 分鐘，5 小時/月夠 100 集以上。

## 待 Mo 在 Azure Portal 建立（程式已寫好，填 secret 即生效）

共同步驟：portal.azure.com 登入 →「建立資源」→ 搜尋服務名 → 建立 →
訂閱選現有、資源群組選跟 Speech 同一個、區域選 East Asia（或與 Speech
相同區域）、**定價層務必選 Free F0**（Translator/Vision/Language 有些
顯示「免費」字樣）→ 檢閱+建立 → 完成後「前往資源」→ 左側「金鑰和端點」
複製 KEY 1 與端點/區域 → 到 GitHub repo Settings → Secrets and variables
→ Actions 新增對應 secret。**不要選 Standard S0，那是付費層。**

| 服務 | Portal 搜尋 | 免費額度/月 | 要填的 GitHub Secrets | 用途 |
|---|---|---|---|---|
| Translator | Translator | 2,000,000 字 | AZURE_TRANSLATOR_KEY、AZURE_TRANSLATOR_REGION（區域如 eastasia） | 二創字幕翻譯、英文版頻道 |
| Face | Face | 30,000 次（20 次/分） | AZURE_FACE_KEY、AZURE_FACE_ENDPOINT（端點網址） | 日常生活 Shorts 人臉偵測打馬賽克；只偵測位置不辨識身分，免 Limited Access 申請 |
| Vision | Azure AI Vision | 5,000 次（免費 12 個月） | AZURE_VISION_KEY、AZURE_VISION_ENDPOINT | 素材自動標籤、截圖 OCR |
| Language | Language | 5,000 筆 | AZURE_LANGUAGE_KEY、AZURE_LANGUAGE_ENDPOINT | 觀眾留言情緒/關鍵詞分析 |

缺 secret 時程式回 `skipped: missing_secret:...` 不讓管線失敗；
填好後下一次呼叫自動生效，不用改程式。

## 不導入的免費資源（評估後不用）

- Functions（100 萬次/月）/ Container Apps：目前 GitHub Actions 夠用，
  多一層部署與監控成本，管線不需要常駐 API；需要時再開。
- AI Search、Bot Service、Immersive Reader：頻道用不到。
- Azure OpenAI：不在免費清單，會吃付費額度，不碰。

## 用量帳本與警告

- repo 帳本 `data/azure_free_usage.jsonl` 由工具自動 append；
  本機鏡像 `~/workspace/goals/goal/hidden_files/azure-free-usage.md`。
- 每次交付回報附 `usage` 結果；任一服務達 80% 在回報明說，
  達 95% 程式自動停用該服務（影片照出，走備援）。
- TTS 帳本維持既有 `azure-tts-usage.md` 與 media/azure_budget.py，不動。
