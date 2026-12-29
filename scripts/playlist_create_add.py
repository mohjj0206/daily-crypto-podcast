#!/usr/bin/env python3
"""建立（或找到同名）播放清單並加入一支影片（參數化，2026-12-25）。

環境變數：
  YT_PLAYLIST_TITLE        清單標題（必填；同名清單已存在就沿用、不重建）
  YT_VIDEO_ID              要加入的影片 id（必填；已在清單內不重複加）
  YT_PLAYLIST_DESCRIPTION  新建清單的說明（選填；未給 = 空說明，
                           不再寫死任何系列的說明文字。既有清單不改說明）
  YT_PLAYLIST_PRIVACY      新建清單隱私：public（預設，維持既有行為）/
                           unlisted / private；非法值直接報錯擋下。

既有呼叫相容：只給 YT_PLAYLIST_TITLE + YT_VIDEO_ID 的舊呼叫行為不變
（找同名清單、沒有才建 public 清單、加入影片、寫 playlist_result.json），
差別只在新建清單說明不再寫死二創文字。
結果寫 playlist_result.json 並印出；失敗也寫 error/trace 後 raise。
YouTube 授權只讀 Secrets 注入的 YT_* 環境變數，本程式不印出。
"""
import json
import os
import sys
import traceback
from pathlib import Path

VALID_PRIVACY = ("public", "unlisted", "private")


def playlist_config(env=None):
    """讀參數（不碰網路，可單元測試）。"""
    env = os.environ if env is None else env
    title = (env.get("YT_PLAYLIST_TITLE") or "").strip()
    video_id = (env.get("YT_VIDEO_ID") or "").strip()
    if not title:
        raise SystemExit("缺 YT_PLAYLIST_TITLE")
    if not video_id:
        raise SystemExit("缺 YT_VIDEO_ID")
    description = env.get("YT_PLAYLIST_DESCRIPTION") or ""
    privacy = (env.get("YT_PLAYLIST_PRIVACY") or "public").strip().lower()
    if privacy not in VALID_PRIVACY:
        raise SystemExit(f"YT_PLAYLIST_PRIVACY 非法值：{privacy!r}（只准 {VALID_PRIVACY}）")
    return {
        "title": title,
        "video_id": video_id,
        "description": description,
        "privacy": privacy,
    }


def find_playlist_id(youtube, title):
    req = youtube.playlists().list(part="snippet,status", mine=True, maxResults=50)
    while req:
        resp = req.execute()
        for item in resp.get("items", []):
            if item["snippet"]["title"] == title:
                return item["id"]
        req = youtube.playlists().list_next(req, resp)
    return None


def main():
    cfg = playlist_config()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import youtube_uploader

    youtube = youtube_uploader.build_youtube_client()
    if youtube is None:
        raise SystemExit("YouTube client 未建立（ENABLE_YOUTUBE_UPLOAD/TEST_MODE 設定）")
    try:
        playlist_id = find_playlist_id(youtube, cfg["title"])
        created = False
        if playlist_id:
            print("existing playlist", playlist_id)
        else:
            resp = youtube.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {"title": cfg["title"],
                                "description": cfg["description"]},
                    "status": {"privacyStatus": cfg["privacy"]},
                },
            ).execute()
            playlist_id = resp["id"]
            created = True
            print("created playlist", playlist_id)

        def list_items():
            # A just-created playlist can 404 on playlistItems for a few
            # seconds (eventual consistency, 2026-12-28 weekly playlist).
            import time
            from googleapiclient.errors import HttpError
            for attempt in range(7):
                try:
                    return youtube.playlistItems().list(
                        part="snippet", playlistId=playlist_id, maxResults=50
                    ).execute().get("items", [])
                except HttpError as exc:
                    if exc.resp.status != 404 or attempt == 6:
                        raise
                    time.sleep(5)
            return []

        if not any(i["snippet"]["resourceId"]["videoId"] == cfg["video_id"]
                   for i in list_items()):
            youtube.playlistItems().insert(
                part="snippet",
                body={"snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video",
                                   "videoId": cfg["video_id"]},
                }},
            ).execute()
            print("added", cfg["video_id"])
        items = list_items()
        print("items:", [(i["snippet"]["position"],
                          i["snippet"]["resourceId"]["videoId"],
                          i["snippet"]["title"]) for i in items])
        video = youtube.videos().list(
            part="status,snippet", id=cfg["video_id"]).execute()["items"][0]
        print("video privacy:", video["status"]["privacyStatus"],
              video["snippet"]["title"])
        result = {
            "playlist_id": playlist_id,
            "playlist_url": f"https://www.youtube.com/playlist?list={playlist_id}",
            "playlist_title": cfg["title"],
            "playlist_created": created,
            "video_id": cfg["video_id"],
            "privacy": video["status"]["privacyStatus"],
        }
        Path("playlist_result.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write(f"## 播放清單結果\n\n- playlist: {result['playlist_url']}\n"
                         f"- video_id: `{cfg['video_id']}`\n"
                         f"- created: `{created}`\n")
        return result
    except Exception as exc:
        Path("playlist_result.json").write_text(
            json.dumps({"error": str(exc), "trace": traceback.format_exc()},
                       ensure_ascii=False), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
