import os, sys, json, urllib.request, urllib.parse
vid, path = sys.argv[1], sys.argv[2]
data = urllib.parse.urlencode({
 "client_id": os.environ["YT_CLIENT_ID"],
 "client_secret": os.environ["YT_CLIENT_SECRET"],
 "refresh_token": os.environ["YT_REFRESH_TOKEN"],
 "grant_type": "refresh_token"}).encode()
tok = json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", data=data))["access_token"]
body = open(path, "rb").read()
req = urllib.request.Request(
 f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}&uploadType=media",
 data=body, method="POST",
 headers={"Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"})
resp = json.load(urllib.request.urlopen(req))
print("thumbnail set:", json.dumps(resp)[:500])
