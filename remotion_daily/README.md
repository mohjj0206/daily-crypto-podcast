# Remotion 日報/週報管線（Mo 2026-12-26 明令：2026-12-27 起日報改用新管線）

- 週一產週報（約 20 分鐘、劇本約 5600-6000 字，章節：上週大事/數據/
  資金流/下週展望），其餘日子日報。劇本 cache 的 cache_date 星期決定
  系列（cache_to_timeline.py），排程依星期寫稿。
- 正式產出用 Azure 語音 HsiaoChen/YunJhe（use_azure=true）並回報估算
  剩餘額度；測試小樣用免費 Edge 樣品音省額度。
- 成品一律 unlisted 等 Mo 同意才公開（日報規則不變，週報同）；舊管線
  render.yml 保留 fallback，新管線失敗自動回舊並明說。
- 版型定版：素材幕素材全幅主體＋簡報半透明小卡靠邊不遮主體；主播
  174px 雙主持同尺寸不縮放等比例；聲紋/音波無意義動畫禁用。
- 比特汪目前無可用 speaking 庫（浮水印+耳機缺陷），誠實用靜態頭像；
  以太喵 speaking 幀序列入庫後以 catFrames 接入。

## 跑法（GitHub Actions，workflow 步驟固定）
dispatch `remotion_daily.yml`：test_mode=true（artifact，不上傳）、
use_azure=true（正式）/false（測試樣品音）、timeline_path=
cache_last_script.json（prepare 自動轉 timeline＋pick 素材＋閘門）、
smoke=false。azure_tts 步內含字幕對齊；evidence 步內含引流 Shorts
渲染＋縮圖，產物在 artifact 的 out/evidence/。
上傳 unlisted 由排程執行者下載 artifact、嚴格審查後以官方 API 上傳
（workflow 無 YouTube secrets env，App 無 workflows 權限改不了）。

## 閘門
鬥嘴≥3、冷笑話≥1 且梗扣相鄰新聞主題（joke_relevance）、訂閱 CTA 2-3、
素材幕動態≥70%、同片素材不重複、credit 齊全、intro 在 hook 後、
內部術語黑名單。素材庫動態 13 支，素材幕上限 18（擴庫中）。
