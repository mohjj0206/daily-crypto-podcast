"""上傳 repo 內一支已做好的 Shorts 檔案（引流 Shorts 用）。

環境變數：SHORTS_PATH、SHORTS_TITLE、SHORTS_DESCRIPTION、YT_PRIVACY_STATUS。
說明欄第一行應放主片連結（呼叫端負責組好）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader


def main():
    path = os.environ["SHORTS_PATH"]
    title = os.environ["SHORTS_TITLE"]
    description = os.environ.get("SHORTS_DESCRIPTION") or ""
    youtube = youtube_uploader.build_youtube_client()
    video_id = youtube_uploader._insert_video(
        youtube, path, title, description,
        ["Shorts", "比特幣", "BTC", "加密貨幣", "幣圈晨報"],
        "引流 Shorts", privacy_status=youtube_uploader.env_privacy_status(),
    )
    thumb = os.environ.get("SHORTS_THUMBNAIL")
    if thumb and os.path.exists(thumb):
        youtube_uploader.upload_thumbnail(youtube, video_id, thumb)
        print(f"Thumbnail set: {thumb}")
    print(f"Uploaded funnel Shorts: {video_id}")
    print(f"https://youtube.com/shorts/{video_id}")


if __name__ == "__main__":
    main()
