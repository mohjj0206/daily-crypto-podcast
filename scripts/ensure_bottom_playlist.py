"""比特幣技術分析播放清單（Mo 2026-12-31）：建清單並加入系列集數，冪等。"""
import os, json
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
TITLE = "比特幣技術分析"
VIDEOS = ["X3KWi-UJkCU", "1Wh4d43bCW0"]  # 上一集＋2026-12-31這集
creds = Credentials(token=None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
    client_id=os.environ["YT_CLIENT_ID"],
    client_secret=os.environ["YT_CLIENT_SECRET"],
    token_uri="https://oauth2.googleapis.com/token")
yt = build("youtube", "v3", credentials=creds)
pls = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
pid = next((p["id"] for p in pls.get("items", [])
            if p["snippet"]["title"] == TITLE), None)
if not pid:
    pid = yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": TITLE,
            "description": "比特幣底部訊號每週追蹤：六燈逐顆對照、價格趨勢與拉回風險。客觀數據，非投資建議。"},
        "status": {"privacyStatus": "public"}}).execute()["id"]
    print("PLAYLIST_CREATED", pid)
else:
    print("PLAYLIST_EXISTS", pid)
existing, token = set(), None
while True:
    r = yt.playlistItems().list(part="contentDetails", playlistId=pid,
        maxResults=50, pageToken=token).execute()
    existing.update(i["contentDetails"]["videoId"] for i in r.get("items", []))
    token = r.get("nextPageToken")
    if not token: break
for vid in VIDEOS:
    if vid in existing:
        print("ALREADY_IN", vid); continue
    yt.playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": pid,
        "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
    print("ADDED", vid)
json.dump({"playlist_id": pid, "title": TITLE, "videos": VIDEOS},
          open("bottom_playlist_state.json", "w"), ensure_ascii=False)
print("PLAYLIST_ID", pid)
