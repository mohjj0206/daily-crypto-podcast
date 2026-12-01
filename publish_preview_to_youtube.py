"""一鍵把所選節目專屬 GitHub Release 的預覽成片發佈至 YouTube。

讀取同目錄下的 publish_bundle.json 與對應的 .mp4／.jpg 檔，依序：
  1. 上傳主片並套用標題、說明、標籤與隱私狀態；
  2. 上傳自訂封面縮圖；
  3. 加入播放清單（若頻道內有「幣看趨勢」清單或設定 YOUTUBE_PLAYLIST_ID）；
  4. 發佈置頂第一則留言（含帳本短網址 https://is.gd/2JOYTF）；
  5. 若存在 Shorts 成片，上傳並在說明欄回填主片連結 https://youtu.be/<id>。

授權沿用 youtube_uploader 的 OAuth（YT_CLIENT_ID／YT_CLIENT_SECRET／YT_REFRESH_TOKEN）。
隱私狀態由環境變數 YT_PRIVACY_STATUS 控制（public／unlisted／private，預設 unlisted）。
"""

import json
import os
import subprocess

import youtube_uploader

LEDGER_URL = "https://is.gd/2JOYTF"
VALID_PRIVACY = ("public", "unlisted", "private")


def _load_bundle(path="publish_bundle.json"):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _privacy_status():
    value = (os.environ.get("YT_PRIVACY_STATUS") or "unlisted").strip().lower()
    return value if value in VALID_PRIVACY else "unlisted"


def _upload_shorts_enabled():
    return (os.environ.get("UPLOAD_SHORTS", "true").strip().lower() == "true")


def _require_file(path, label):
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"{label}不存在或不是檔案：{path!r}")
    if os.path.getsize(path) <= 0:
        raise ValueError(f"{label}是空檔案：{path!r}")
    return path


def _probe_video(path, label):
    """上傳前以 ffprobe 確認影片同時具有影像、音訊及有效時長。"""
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries",
                "format=duration:stream=codec_type", "-of", "json", path,
            ],
            check=True, capture_output=True, text=True,
        )
    except FileNotFoundError as error:
        raise RuntimeError("找不到 ffprobe；請先安裝 FFmpeg，再執行 YouTube 發布。") from error
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or str(error)).strip()
        raise ValueError(f"{label}無法通過 ffprobe：{detail}") from error
    try:
        probe = json.loads(result.stdout or "{}")
        stream_types = {item.get("codec_type") for item in probe.get("streams", [])}
        duration = float((probe.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise ValueError(f"{label}的 ffprobe 結果無效。") from error
    missing = {"video", "audio"} - stream_types
    if missing or duration <= 0:
        raise ValueError(
            f"{label}影音結構不完整：missing_streams={sorted(missing)}, duration={duration}"
        )
    return duration


def _validate_bundle(bundle):
    """在建立 YouTube 用戶端前，驗證發布清單與所有待上傳檔案。"""
    if not isinstance(bundle, dict):
        raise ValueError("publish_bundle.json 必須是 JSON 物件。")
    pipeline = str(bundle.get("pipeline_type") or "").strip().lower()
    if pipeline not in {"daily", "story", "tutorial"}:
        raise ValueError(f"不支援或缺少 pipeline_type：{pipeline!r}")
    if not str(bundle.get("main_title") or "").strip():
        raise ValueError("發布清單缺少 main_title。")
    if not isinstance(bundle.get("tags", []), list):
        raise ValueError("發布清單 tags 必須是陣列。")
    main_path = _require_file(bundle.get("main_video_path"), "主片")
    _probe_video(main_path, "主片")
    short_path = bundle.get("short_video_path")
    if short_path:
        _probe_video(_require_file(short_path, "Shorts"), "Shorts")
    thumb_path = bundle.get("thumb_path")
    if thumb_path:
        _require_file(thumb_path, "封面縮圖")
    return bundle


def _insert_video(youtube, path, title, description, tags, privacy, asset):
    """相容包裝：所有節目實際共用 youtube_uploader 的上傳與狀態驗證。"""
    return youtube_uploader._insert_video(
        youtube, path, title, description, tags, asset=asset, privacy_status=privacy
    )


def _set_thumbnail(youtube, video_id, thumb_path):
    return youtube_uploader.upload_thumbnail(youtube, video_id, thumb_path, asset="封面縮圖")


def _add_to_playlist(youtube, video_id):
    return youtube_uploader.add_video_to_playlist(youtube, video_id)


def _publish_comment(youtube, video_id, first_comment):
    return youtube_uploader.publish_comment(
        youtube, video_id, first_comment, append_ledger_url=True
    )


def _upload_short(youtube, bundle, main_video_id, privacy):
    short_path = bundle.get("short_video_path")
    if not short_path or not os.path.exists(short_path):
        print(f"沒有 Shorts 成片，略過：{short_path!r}")
        return None
    main_url = f"https://youtu.be/{main_video_id}"
    short_description = bundle.get("short_description") or ""
    if main_url not in short_description:
        short_description = f"{short_description}\n\n▶️ 完整主片：{main_url}".strip()
    short_id = _insert_video(
        youtube,
        short_path,
        bundle.get("short_title") or "精華 Shorts #Shorts",
        short_description,
        bundle.get("tags") or ["Shorts", "比特幣", "幣看趨勢"],
        privacy,
        "Shorts",
    )
    print("Uploaded YouTube Short:", short_id)
    youtube_uploader._print_studio_links(short_id)
    return short_id


def main():
    bundle = _validate_bundle(_load_bundle())
    privacy = _privacy_status()
    print(f"=== 一鍵發佈預覽成片至 YouTube（隱私：{privacy}）===")

    youtube = youtube_uploader.build_youtube_client()
    if youtube is None:
        raise RuntimeError(
            "YouTube 用戶端建立失敗：請確認 ENABLE_YOUTUBE_UPLOAD=true 且已設定 "
            "YT_CLIENT_ID／YT_CLIENT_SECRET／YT_REFRESH_TOKEN。"
        )

    main_path = _require_file(bundle.get("main_video_path"), "主片")
    video_id = _insert_video(
        youtube,
        main_path,
        bundle.get("main_title") or "加密貨幣分析",
        bundle.get("main_description") or "",
        bundle.get("tags") or [],
        privacy,
        "主片",
    )
    print("Uploaded Main Video ID:", video_id)
    youtube_uploader._print_studio_links(video_id)

    _set_thumbnail(youtube, video_id, bundle.get("thumb_path"))
    _add_to_playlist(youtube, video_id)
    _publish_comment(youtube, video_id, bundle.get("first_comment"))

    if bundle.get("short_video_path") and _upload_shorts_enabled():
        _upload_short(youtube, bundle, video_id, privacy)

    print("=== 發佈完成 ===")
    print(f"主片網址：https://www.youtube.com/watch?v={video_id}")


if __name__ == "__main__":
    main()