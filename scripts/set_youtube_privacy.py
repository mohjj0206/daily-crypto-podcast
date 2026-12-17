"""把已上傳影片的隱私狀態改為指定值（Mo 驗收後公開用）。

環境變數：YT_VIDEO_IDS（逗號分隔）、YT_PRIVACY_STATUS（public/unlisted/private）。
只改 status.privacyStatus，不動標題/說明/其他欄位；改完讀回確認。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import youtube_uploader
from scripts.stale_artifact_gate import assert_existing_video_public_fresh


def main():
    ids = [v.strip() for v in str(os.environ.get("YT_VIDEO_IDS") or "").split(",") if v.strip()]
    privacy = youtube_uploader.env_privacy_status()
    if not ids:
        raise SystemExit("YT_VIDEO_IDS 為空")
    youtube = youtube_uploader.build_youtube_client()
    import time

    for video_id in ids:
        # 先讀現有 status，保留其他欄位（embeddable/license 等）只改隱私，
        # 避免部分更新被 API 拒絕或重置。
        cur = youtube.videos().list(part="status,snippet", id=video_id).execute()
        items = cur.get("items") or []
        if not items:
            raise SystemExit(f"{video_id} 找不到影片")
        assert_existing_video_public_fresh(
            (items[0].get("snippet") or {}).get("publishedAt"), privacy, video_id)
        status = dict(items[0].get("status") or {})
        title = items[0]["snippet"]["title"]
        print(f"{video_id} before={status.get('privacyStatus')} title={title}")
        if status.get("privacyStatus") != privacy:
            status["privacyStatus"] = privacy
            status.pop("publishAt", None)
            resp = youtube.videos().update(
                part="status", body={"id": video_id, "status": status}
            ).execute()
            print(f"{video_id} update_response={resp.get('status')}")
        actual = None
        for _ in range(12):
            resp = youtube.videos().list(part="status", id=video_id).execute()
            items = resp.get("items") or []
            actual = items[0]["status"]["privacyStatus"] if items else "unknown"
            if actual == privacy:
                break
            time.sleep(5)
        print(f"{video_id} privacy={actual} title={title}")
        if actual != privacy:
            raise SystemExit(f"{video_id} 隱私狀態未改為 {privacy}（實際 {actual}）")


if __name__ == "__main__":
    main()
