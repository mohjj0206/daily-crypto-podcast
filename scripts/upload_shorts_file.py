
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader
yt = youtube_uploader.build_youtube_client()
out = {}
for vid in ["MsuuojL_6MI", "Mc1qfxCOUuM"]:
    r = yt.videos().list(part="snippet,status", id=vid).execute()
    it = r.get("items", [])
    out[vid] = {"title": it[0]["snippet"]["title"], "privacy": it[0]["status"]["privacyStatus"]} if it else "NOT_FOUND"
print(out)
assert out["MsuuojL_6MI"]["privacy"] == "public", out
yt.videos().delete(id="Mc1qfxCOUuM").execute()
r = yt.videos().list(part="snippet,status", id="Mc1qfxCOUuM").execute()
out["Mc1qfxCOUuM_after_delete"] = "NOT_FOUND" if not r.get("items") else r["items"][0]["status"]
os.makedirs("shorts_upload", exist_ok=True)
open("shorts_upload/delete_result.json","w").write(json.dumps(out, ensure_ascii=False, indent=1))
print(out)
