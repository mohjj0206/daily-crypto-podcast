# 生成資產可重用庫（generated assets library）

依 2026-12-12 Mo 定調：模型生成圖片每集最多 5 張，只用於關鍵數據圖或
明顯加分處；一般 B-roll 仍用 stock／Pixabay；AI 影片不用；生成資產存入
本庫重複使用，不要浪費；真人照片、真書封不能生成，仍用真實圖片。
程式繪製的圖（code-drawn charts）不限量，不進本庫（產生器程式碼可重用）。

## MANIFEST.json 欄位

- `asset_id`：庫內唯一 ID（檔名去副檔名）
- `path`：相對本倉庫根目錄的路徑
- `kind`：`reaction_clip`（3 秒主持人表情微動畫）／`image`
- `source_static`：生成來源靜態圖（貓／狗 mascot）
- `generated_from`：生成方式（模型／工具）
- `verified`：像真度是否已逐幀驗證通過
- `used_in`：已使用的集數／情境
- `notes`：備註

## 現有資產

- `cat_laugh_react`：以太喵大笑 3 秒（cat_single.png 生成，2026-12-12
  逐幀驗證通過：同隻橘貓、藍色 ETH 耳機、電路連帽衫、霓虹圓圈、麥克風
  皆保留，自然大笑、頭部傾斜＋縮放動態；合成音已移除）。
  用於 joke／excited 情境的貓主持人反應（media/host_expressions.py）。
