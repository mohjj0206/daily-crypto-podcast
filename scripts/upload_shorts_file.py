import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader
def main():
    youtube = youtube_uploader.build_youtube_client()
    tags = [t.strip() for t in os.environ.get("SHORTS_TAGS","Shorts,比特幣,BTC,加密貨幣,幣圈報報").split(",") if t.strip()]
    video_id = youtube_uploader._insert_video(youtube, os.environ["SHORTS_PATH"], os.environ["SHORTS_TITLE"], os.environ.get("SHORTS_DESCRIPTION") or "", tags, "引流 Shorts", privacy_status=youtube_uploader.env_privacy_status())
    thumb = os.environ.get("SHORTS_THUMBNAIL") or ""
    if thumb and os.path.exists(thumb):
        try: youtube_uploader.upload_thumbnail(youtube, video_id, thumb)
        except Exception as e: print(f"thumbnail failed: {e}")
    print(f"Uploaded funnel Shorts: {video_id}")
    print(f"https://youtube.com/shorts/{video_id}")
if __name__ == "__main__": main()
