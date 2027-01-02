# 統一 builder 與本地/GitHub 一致（Hub §34，Mo 2027-01-02）
- 唯一入口：`video_engine_v2/unified_builder.py --mode sample|formal`。小樣與正式同一 render 路徑、同一版面參數，只差 beats 數量；禁止本地另寫組裝腳本做小樣。
- 版面：素材全幅、關鍵字卡右上小卡（覆蓋<=25%、不蓋中央主體/字幕區）、字幕底部保留區、標示照 §29。閘門 `scripts/layout_occlusion_gate.py`，quality_gate 宣告 `checks.layout_occlusion` 必附 `layout_evidence`。
- 技巧/素材/規則唯一真相在 repo：Hub、docs/custom-skills、scripts/*_gate.py、scripts/broll_skill.py、assets/material_catalog_index.json（Pixabay workflow 同步）。本地只是鏡像/觸發。
- 驗證：`python3 scripts/verify_repo_unification.py`（查 repo 內檔案齊全＋閘門自測）。
