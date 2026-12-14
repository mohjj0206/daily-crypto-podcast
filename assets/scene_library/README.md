# scene_library — 事前備好的真實素材庫

Daily 視覺組裝層重構（見 `daily-rebuild/DESIGN.md`）的素材庫。
**鐵則：素材事前備好，render 只組裝。** render 當下不呼叫外部搜尋
（Pixabay / Pexels / Wikimedia 都不行），只讀本目錄的 `manifest.json`
做關鍵字匹配後組裝本機檔案。

## 結構

```
assets/scene_library/
├── manifest.json        # schema_version 1，全部素材的唯一索引
├── videos/*.mp4         # 真實影片片段（已裁切到可用區間、無音軌、1080p，曼哈頓空拍 720p）
├── photos/*.jpg         # 真實照片（最長邊 ≤1920px）
├── validate_manifest.py # 檢查腳本（檔案存在 / sha256 / ffprobe / 關鍵字非空）
├── PREP_REPORT.md       # 本次 prep 清單、總大小、淘汰紀錄
└── README.md
```

## manifest 欄位

每筆素材（`assets[]`）含：

| 欄位 | 說明 |
|---|---|
| `id` / `type` / `file` | 唯一 id；`video` 或 `photo`；相對本目錄的路徑 |
| `title_zh` | 中文標題（3D 動畫等非實拍會在此標明） |
| `keywords` | 中英關鍵字＋同義詞，給 planner 關鍵字匹配（門檻偏嚴：需兩個以上命中或實體命中，所以常用旁白詞彙要掛滿，但只掛與主題真的相關的詞） |
| `entities` | 人名／機構名中英文別名（實體精確命中權重最高） |
| `source_url` / `creator` | 原始來源頁與作者 |
| `license` / `license_url` | 授權名稱與條款連結 |
| `attribution_required` / `credit_line` | 是否需署名；署名文字（見下） |
| `width` / `height` | 像素尺寸 |
| `duration_sec` / `usable_range_sec` | 影片時長與可用區間（檔案本身已裁切，區間即全長；照片為 null） |
| `source_range_sec` | 影片在原始來源中的裁切區間（追溯用，照片無此欄） |
| `subject_box` | 主體／臉在畫面的相對座標 `[x0,y0,x1,y1]`（0–1，依代表幀估計；無明確主體為 null） |
| `text_safe_side` | 文字建議放哪側避開主體（`left`/`right`/`top`/`bottom`） |
| `sha256` | 檔案雜湊，validate 會核對 |
| `verified_frames` | 事前抽幀目視確認紀錄簡述 |

## 署名如何進說明欄

組裝時收集本集實際用到的素材，凡 `attribution_required=true` 者，
把其 `credit_line` 逐行附加到 YouTube 說明欄尾端的「素材來源」段落。
Pexels / Coverr 素材授權不要求署名（`attribution_required=false`），
但 `credit_line` 仍保留作者資訊，可選擇一併列出。
CC BY / CC BY-SA 素材（Wikimedia Commons 來源）**必須**署名，不可省略。

## 如何新增素材（prep 流程）

prep 是獨立階段，不在 render 內發生。新增一筆素材：

1. **找來源**：只用授權清楚的免費來源——Wikimedia Commons（API 可查
   `extmetadata` 授權）、Pexels、Coverr、Pixabay（prep 階段下載可以）。
   避免：浮水印預覽版、premium 付費素材、AI 生成片段冒充實拍
   （3D 動畫若要用，`title_zh` 必須標明）。
2. **下載原始檔**到工作區外暫存，不要直接丟進本目錄。
3. **抽幀目視確認**：ffmpeg 抽至少 3 幀（15% / 50% / 85%）自己看圖——
   與主題真的相關、無浮水印、無黑畫面、亮度正常；不合格就淘汰換一個，
   不要充數。記錄可用時間區間（避開片頭字卡／浮水印段）。
4. **裁切重編碼**：影片裁到可用區間，`libx264 -crf 20–23`、無音軌
   （`-an`）、1080p（來源只有 720p 就保留 720p，不要硬拉）；
   照片最長邊 ≤1920px。總庫大小盡量 <250MB（要進 GitHub repo）。
5. **寫 manifest**：補齊上表所有欄位。`keywords` 掛旁白常用詞與同義詞
   （如聯準會／美聯儲／Federal Reserve），`entities` 掛機構／人名別名；
   通用金融影片（城市空拍、交易螢幕、圖表牆）要能命中一般市場段落，
   但不要亂掛無關詞。`subject_box` 依代表幀估計，文字不可蓋住人臉／主體。
6. **驗證**：跑 `python3 validate_manifest.py`，全綠才算完成；
   並在 `PREP_REPORT.md` 補記新增與淘汰紀錄。

## 驗證

```bash
cd assets/scene_library
python3 validate_manifest.py
```

檢查：manifest 可解析、每筆檔案存在、sha256 相符、影片 ffprobe 可讀
且時長／尺寸與 manifest 一致、照片可開啟、keywords／entities 型別正確
且 keywords 非空、subject_box 合法、總大小。
