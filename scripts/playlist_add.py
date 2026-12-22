#!/usr/bin/env python3
import os, sys
sys.path.insert(0, '.')
import youtube_uploader
yt = youtube_uploader.build_youtube_client()
pid = os.environ['YT_PLAYLIST_ID']; vid = os.environ['YT_VIDEO_ID']
pos = int(os.environ.get('YT_POSITION', '4'))
items = []
req = yt.playlistItems().list(part='snippet', playlistId=pid, maxResults=50)
while req:
    r = req.execute(); items += r.get('items', []); req = yt.playlistItems().list_next(req, r)
print('before:', [(i['snippet']['position'], i['snippet']['resourceId']['videoId']) for i in items])
for i in items:
    if i['snippet']['resourceId']['videoId'] == vid:
        if i['snippet']['position'] == pos:
            print('already at position', pos); sys.exit(0)
        yt.playlistItems().delete(id=i['id']).execute(); print('removed old entry')
yt.playlistItems().insert(part='snippet', body={'snippet': {'playlistId': pid, 'position': pos, 'resourceId': {'kind': 'youtube#video', 'videoId': vid}}}).execute()
items = yt.playlistItems().list(part='snippet', playlistId=pid, maxResults=50).execute().get('items', [])
print('after:', [(i['snippet']['position'], i['snippet']['resourceId']['videoId'], i['snippet']['title']) for i in items])
assert any(i['snippet']['resourceId']['videoId'] == vid and i['snippet']['position'] == pos for i in items)
