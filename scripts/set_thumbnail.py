"""為已上傳影片換自訂縮圖（env: VIDEO_ID、THUMB_PATH）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader
from googleapiclient.http import MediaFileUpload

def main():
    video_id = os.environ["VIDEO_ID"]
    thumb = os.environ["THUMB_PATH"]
    youtube = youtube_uploader.build_youtube_client()
    resp = youtube.thumbnails().set(
        videoId=video_id,
        media_body=MediaFileUpload(thumb, mimetype="image/jpeg"),
    ).execute()
    print(f"Thumbnail set for {video_id}: {resp}")

if __name__ == "__main__":
    main()
