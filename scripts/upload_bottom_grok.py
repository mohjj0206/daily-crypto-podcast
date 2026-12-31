import os,json
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
creds=Credentials(token=None,refresh_token=os.environ["YT_REFRESH_TOKEN"],client_id=os.environ["YT_CLIENT_ID"],client_secret=os.environ["YT_CLIENT_SECRET"],token_uri="https://oauth2.googleapis.com/token")
yt=build("youtube","v3",credentials=creds)
ep=json.load(open('assets/bottom_long/btc_bottom_2026-12-31_v5/episode.json'))
body={"snippet":{"title":ep["title"],"description":ep["description"],"tags":ep["tags"],"categoryId":"27"},"status":{"privacyStatus":"public","selfDeclaredMadeForKids":False}}
r=yt.videos().insert(part="snippet,status",body=body,media_body=MediaFileUpload("out_btc_eth_2027_bottom/btc_eth_2027_bottom_20min.mp4",chunksize=-1,resumable=True)).execute()
print("MAIN_ID",r["id"])
# thumbnail v5 1280x720
try:
 yt.thumbnails().set(videoId=r["id"],media_body=MediaFileUpload("assets/bottom_long/btc_bottom_2026-12-31_v5/shots/thumbnail.jpg")).execute()
except Exception as e: print("thumb skip",e)
for old in ["q7sPfTGlvBQ"]:
 v=yt.videos().list(part="status",id=old).execute()["items"][0];v["status"]["privacyStatus"]="unlisted"
 yt.videos().update(part="status",body=v).execute();print("OLD_UNLISTED",old)
json.dump({"main_id":r["id"],"published":True},open("bottom_grok_state.json","w"))
