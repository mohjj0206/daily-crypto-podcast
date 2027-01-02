"""驗證本地/GitHub 一致：技巧素材規則 builder 全在 repo（Hub §34）。
在 repo 根目錄執行；缺檔 exit 1。素材目錄 count=0 只警告（下次收集填入）。"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
 "docs/CHANNEL_SOUL_RULES_HUB.md", "docs/UNIFIED_BUILDER.md", "docs/MATERIAL_SYSTEM.md",
 "docs/custom-skills/broll-precision/SKILL.md", "docs/custom-skills/broll-precision/skill.yaml",
 "scripts/broll_skill.py", "scripts/broll_gate.py", "scripts/layout_occlusion_gate.py",
 "scripts/quality_gate.py", "scripts/material_pool.py", "scripts/sync_material_catalog.py",
 "video_engine_v2/unified_builder.py", "video_engine_v2/build_shorts_grok.py",
 "video_engine_v2/series_video_builder.py", ".github/workflows/pixabay_asset_collector.yml",
 "assets/material_catalog_index.json", "assets/material_pool_ledger.json",
]
def main():
    missing = [p for p in REQUIRED if not (ROOT/p).exists()]
    skills = sorted(p.name for p in (ROOT/"docs/custom-skills").iterdir() if p.is_dir()) if (ROOT/"docs/custom-skills").exists() else []
    gates = sorted(p.name for p in (ROOT/"scripts").glob("*_gate.py"))
    cat = json.loads((ROOT/"assets/material_catalog_index.json").read_text(encoding="utf-8"))
    print(f"skills({len(skills)}): {skills}")
    print(f"gates({len(gates)}): {gates}")
    print(f"material_catalog count={cat.get('count')}")
    if cat.get("count", 0) == 0:
        print("WARN: 素材目錄尚空，下次 pixabay workflow run 同步填入；填入前不得宣稱池內精確挑選")
    if missing:
        print("MISSING:", missing); return 1
    print("repo unification ok"); return 0
if __name__ == "__main__":
    sys.exit(main())
