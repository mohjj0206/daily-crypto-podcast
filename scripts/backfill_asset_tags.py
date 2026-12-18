#!/usr/bin/env python3
"""既有素材補中英文標籤 + 素材ID，並實測中文旁白命中率。

在收集/盤點 workflow 還原加密庫後執行：逐筆 enrich catalog record
（tags_en/tags_zh/asset_id）寫回，再以一組中文旁白句實測命中。
"""
import collections, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import media_asset_library
from media.asset_tags import enrich_record, chinese_hit

PROBES = ["比特幣挖礦成本上升", "歐洲央行升息", "冷錢包助記詞保管",
          "華爾街股市下跌", "台灣半導體工廠", "交易所清算爆倉",
          "穩定幣泰達幣市值", "聯準會利率決策", "大戶巨鯨增持",
          "存錢筒儲蓄習慣", "港口貿易油價", "手機支付櫃檯"]

def main():
    records = media_asset_library._read_records()
    before_zh = sum(1 for r in records if r.get("tags_zh"))
    orient = collections.Counter(); providers = collections.Counter()
    for r in records:
        enrich_record(r)
        media_asset_library._write_record(r)
        orient[str(r.get("orientation") or "?")] += 1
        providers[str(r.get("provider") or "?")] += 1
    after_zh = sum(1 for r in records if r.get("tags_zh"))
    with_id = sum(1 for r in records if r.get("asset_id"))
    print(f"::notice title=ASSET_TAGS::total={len(records)} zh_before={before_zh} "
          f"zh_after={after_zh} with_asset_id={with_id} "
          f"orient={dict(orient)} providers={dict(providers)}")
    for probe in PROBES:
        hits = [r["asset_id"] for r in records if chinese_hit(r, probe)]
        print(f"::notice title=ZH_HIT::{probe} -> {len(hits)} 項 {hits[:3]}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
