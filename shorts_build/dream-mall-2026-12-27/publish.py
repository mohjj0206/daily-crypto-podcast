import json, os, sys
sys.path.insert(0, os.getcwd())
import youtube_uploader

BASE = os.path.dirname(os.path.abspath(__file__))
pub = json.load(open(os.path.join(BASE, "publish.json"), encoding="utf-8"))
evidence = json.load(open(os.path.join(BASE, "subtitle_evidence.json"), encoding="utf-8"))
assert evidence.get("verified") is True, "subtitle evidence not verified"
yt = youtube_uploader.build_youtube_client()
vid = youtube_uploader._insert_video(
    yt, os.path.join(BASE, "final.mp4"), pub["title"], pub["description"],
    pub["tags"], "日常生活 Shorts", privacy_status="public")
print("NEW_VIDEO_ID", vid)
print(f"https://youtube.com/shorts/{vid}")
# thumbnail
try:
    from googleapiclient.http import MediaFileUpload
    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(os.path.join(BASE, "cover.jpg"), mimetype="image/jpeg")).execute()
    print("THUMBNAIL_SET")
except Exception as e:
    print("thumbnail set skipped/failed:", e)
# playlist: list before, add new, find old dream-mall, delete old, verify
pid = pub["playlist_id"]
def list_items():
    items, req = [], yt.playlistItems().list(part="snippet", playlistId=pid, maxResults=50)
    while req:
        r = req.execute(); items += r.get("items", [])
        req = yt.playlistItems().list_next(req, r)
    return items
before = [(i["snippet"]["title"], i["snippet"]["resourceId"]["videoId"]) for i in list_items()]
print("PLAYLIST_BEFORE", json.dumps(before, ensure_ascii=False))
if vid not in [v for _, v in before]:
    yt.playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
    print("PLAYLIST_ADDED", vid)
old = [(t, v) for t, v in before if "夢時代" in t and v != vid]
print("OLD_CANDIDATES", json.dumps(old, ensure_ascii=False))
deleted = []
for t, v in old:
    yt.videos().delete(id=v).execute()
    deleted.append({"title": t, "video_id": v})
    print("DELETED_OLD", v, t)
after = [(i["snippet"]["title"], i["snippet"]["resourceId"]["videoId"]) for i in list_items()]
print("PLAYLIST_AFTER", json.dumps(after, ensure_ascii=False))
result = {"video_id": vid, "url": f"https://youtube.com/shorts/{vid}", "privacy": "public",
          "playlist_id": pid, "playlist_before": before, "playlist_after": after, "deleted_old": deleted}
json.dump(result, open(os.path.join(BASE, "upload_result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
assert vid in [v for _, v in after], "new video not in playlist after"
for d in deleted:
    assert d["video_id"] not in [v for _, v in after], "old still in playlist"
print("PUBLISH_OK")
