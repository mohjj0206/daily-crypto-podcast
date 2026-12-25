#!/usr/bin/env python3
import os, sys, json
sys.path.insert(0, '.')
import youtube_uploader
yt = youtube_uploader.build_youtube_client()
try:
    import traceback
    try:
        pass
    except Exception:
        traceback.print_exc()
    title = os.environ['YT_PLAYLIST_TITLE']; vid = os.environ['YT_VIDEO_ID']
    # find existing playlist with same title (mine)
    pid = None
    req = yt.playlists().list(part='snippet,status', mine=True, maxResults=50)
    while req:
        r = req.execute()
        for p in r.get('items', []):
            if p['snippet']['title'] == title:
                pid = p['id']; print('existing playlist', pid)
        req = yt.playlists().list_next(req, r)
    if not pid:
        resp = yt.playlists().insert(part='snippet,status', body={'snippet': {'title': title, 'description': '名人訪談分享與討論，以太喵陪你一起看重點。'}, 'status': {'privacyStatus': 'public'}}).execute()
        pid = resp['id']; print('created playlist', pid)
    items = yt.playlistItems().list(part='snippet', playlistId=pid, maxResults=50).execute().get('items', [])
    if not any(i['snippet']['resourceId']['videoId'] == vid for i in items):
        yt.playlistItems().insert(part='snippet', body={'snippet': {'playlistId': pid, 'resourceId': {'kind': 'youtube#video', 'videoId': vid}}}).execute()
        print('added', vid)
    items = yt.playlistItems().list(part='snippet', playlistId=pid, maxResults=50).execute().get('items', [])
    print('items:', [(i['snippet']['position'], i['snippet']['resourceId']['videoId'], i['snippet']['title']) for i in items])
    # verify video privacy
    v = yt.videos().list(part='status,snippet', id=vid).execute()['items'][0]
    print('video privacy:', v['status']['privacyStatus'], v['snippet']['title'])
    result = {'playlist_id': pid, 'playlist_url': f'https://www.youtube.com/playlist?list={pid}', 'video_id': vid, 'privacy': v['status']['privacyStatus']}
    pathlib = __import__('pathlib'); pathlib.Path('playlist_result.json').write_text(json.dumps(result, ensure_ascii=False))
    print(json.dumps(result, ensure_ascii=False))
except Exception as e:
    import traceback, pathlib, json
    pathlib.Path('playlist_result.json').write_text(json.dumps({'error':str(e),'trace':traceback.format_exc()}))
    raise
