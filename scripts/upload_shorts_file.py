
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader
yt = youtube_uploader.build_youtube_client()
ch = yt.channels().list(part="contentDetails", mine=True).execute()
uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
items = yt.playlistItems().list(part="snippet,contentDetails", playlistId=uploads, maxResults=10).execute()
out = [{"id": i["contentDetails"]["videoId"], "title": i["snippet"]["title"],
        "publishedAt": i["contentDetails"].get("videoPublishedAt")} for i in items["items"]]
os.makedirs("shorts_upload", exist_ok=True)
open("shorts_upload/recent_uploads.json","w").write(json.dumps(out, ensure_ascii=False, indent=1))
print(out)
