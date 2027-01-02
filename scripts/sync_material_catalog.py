"""素材池統一帳本同步（Mo 2027-01-02）：Pixabay/Commons 收集進加密
media_library vault 後，把 metadata 目錄寫回 repo
assets/material_catalog_index.json（廣標籤：tags_zh/en+keywords+
search_query+title+group），製作端（GitHub Actions 或本地）讀同一份
帳本挑選，檔案本體仍在 vault、製片 workflow 還原後以 relative_path
取用。長片段子集（>=12s 動態）同步進 material_pool_ledger.json。
收集 workflow 每 run 執行本腳本並 commit 回寫，帳本不靠本地電腦。"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))

def _tags(r):
    out=[]
    for k in ("tags_zh","tags_en","keywords","semantic_tags"):
        v=r.get(k)
        if isinstance(v,list): out+= [str(x) for x in v]
        elif v: out+= re.split(r"[,，、\s]+",str(v))
    for k in ("search_query","title","editorial_group","group"):
        if r.get(k): out+= re.split(r"[,，、\s]+",str(r[k]))
    seen=[]
    for t in out:
        t=t.strip().lower()
        if t and t not in seen: seen.append(t)
    return seen

def catalog_entry(r):
    return {
      "id": str(r.get("asset_key") or r.get("source_id") or r.get("id") or ""),
      "source_id": str(r.get("source_id") or ""),
      "media_type": str(r.get("media_type") or ""),
      "dynamic": r.get("media_type")=="video",
      "duration_s": float(r.get("duration_seconds") or r.get("duration_s") or 0),
      "orientation": str(r.get("orientation") or ""),
      "semantic_tags": _tags(r),
      "source": str(r.get("provider") or r.get("source") or ""),
      "source_url": str(r.get("source_url") or ""),
      "license": str(r.get("license_name") or r.get("license") or ""),
      "relative_path": str(r.get("relative_path") or ""),
      "title": str(r.get("title") or ""),
    }

def build(records):
    entries=[catalog_entry(r) for r in records if isinstance(r,dict)]
    entries=[e for e in entries if e["id"] and e["semantic_tags"]]
    entries.sort(key=lambda e:e["id"])
    pool=[e for e in entries if e["dynamic"] and e["duration_s"]>=12
          and len(e["semantic_tags"])>=2 and e["source"] and e["license"]]
    return entries, pool

def main(root=ROOT):
    import media_asset_library
    entries,pool=build(media_asset_library._read_records())
    (root/"assets/material_catalog_index.json").write_text(json.dumps(
      {"version":1,"note":"統一素材目錄帳本：收集 workflow 同步、製作讀同一份挑選；檔案在加密 vault，relative_path 取用。廣標籤供 B-roll skill 精確匹配。",
       "count":len(entries),"entries":entries},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    (root/"assets/material_pool_ledger.json").write_text(json.dumps(
      {"version":1,"note":"長片段素材池子集（>=12s 動態、標籤>=2、source+license），由 sync_material_catalog.py 從統一目錄同步；短 B-roll 在 material_catalog_index.json。",
       "entries":pool},ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    print(f"catalog={len(entries)} pool_long={len(pool)}")
    return entries,pool
if __name__=="__main__": main()
