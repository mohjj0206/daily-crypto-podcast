import sys; sys.path.insert(0,"scripts"); sys.path.insert(0,".")
from sync_material_catalog import build
def test_build_broad_tags_and_pool_subset():
    recs=[{"asset_key":"a1","media_type":"video","duration_seconds":4,"provider":"Pixabay","license_name":"Pixabay Content License","tags_zh":["手機","登入"],"keywords":["smartphone","login"],"search_query":"phone login","relative_path":"v/a1.mp4"},
          {"asset_key":"b2","media_type":"video","duration_seconds":20,"provider":"Pixabay","license_name":"L","tags_en":["bitcoin","mining"],"relative_path":"v/b2.mp4"},
          {"media_type":"video"}]
    entries,pool=build(recs)
    assert len(entries)==2 and "手機" in entries[0]["semantic_tags"] and "smartphone" in entries[0]["semantic_tags"]
    assert [e["id"] for e in pool]==["b2"]  # 4s 短片不進長片段池，但進統一目錄
if __name__=="__main__": test_build_broad_tags_and_pool_subset(); print("ok")
