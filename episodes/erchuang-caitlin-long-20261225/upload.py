#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Upload long.mp4 as UNLISTED (never public) + set thumbnail."""
import json, os, sys
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
assert os.environ.get("ENABLE_YOUTUBE_UPLOAD") == "true"
meta = json.load(open("meta.json", encoding="utf-8"))
desc = open("description.txt", encoding="utf-8").read()
creds = Credentials(
    token=None,
    refresh_token=os.environ["YT_REFRESH_TOKEN"],
    client_id=os.environ["YT_CLIENT_ID"],
    client_secret=os.environ["YT_CLIENT_SECRET"],
    token_uri="https://oauth2.googleapis.com/token")
yt = build("youtube", "v3", credentials=creds)
body = {"snippet": {"title": meta["title"], "description": desc,
                    "tags": ["比特幣", "穩定幣", "代幣化存款", "Caitlin Long",
                             "Custodia Bank", "財政主導", "GENIUS Act", "幣圈報報"],
                    "categoryId": "25", "defaultLanguage": "zh-TW"},
        "status": {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False}}
media = MediaFileUpload("long.mp4", mimetype="video/mp4", resumable=True,
                        chunksize=8 * 1024 * 1024)
req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
resp = None
while resp is None:
    status, resp = req.next_chunk()
    if status:
        print("upload", int(status.progress() * 100), "%", flush=True)
vid = resp["id"]
print("VIDEO_ID", vid, "privacy", resp["status"]["privacyStatus"])
assert resp["status"]["privacyStatus"] == "unlisted"
yt.thumbnails().set(videoId=vid,
                    media_body=MediaFileUpload("thumbnail.jpg",
                                               mimetype="image/jpeg")).execute()
print("thumbnail set")
json.dump({"video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}",
           "privacy": "unlisted", "title": meta["title"],
           "duration_sec": meta["duration_sec"]},
          open("upload_result.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
