"""一鍵把所選節目專屬 GitHub Release 的預覽成片發佈至 YouTube。

讀取同目錄下的 publish_bundle.json 與對應的 .mp4／.jpg 檔，依序：
  1. 上傳主片並套用標題、說明、標籤與隱私狀態；
  2. 上傳自訂封面縮圖；
  3. 加入播放清單（若頻道內有「幣看深潛」清單或設定 YOUTUBE_PLAYLIST_ID）；
  4. 發佈置頂第一則留言（不含任何連結）；
  5. 若存在 Shorts 成片，上傳並在說明欄回填主片連結 https://youtu.be/<id>。

授權沿用 youtube_uploader 的 OAuth（YT_CLIENT_ID／YT_CLIENT_SECRET／YT_REFRESH_TOKEN）。
隱私狀態由環境變數 YT_PRIVACY_STATUS 控制（public／unlisted／private，預設 unlisted）。
"""

import json
import os
from media.ffmpeg_utils import verify_media_output
from scripts.orchestrator import require_publish_ready

import youtube_uploader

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


def _probe_video(path, label, *, expected_dimensions=None):
    """使用全專案共用 ffprobe 驗收；Shorts 額外強制 9:16 直式尺寸。"""
    try:
        return verify_media_output(
            path, require_audio=True, expected_dimensions=expected_dimensions
        )
    except RuntimeError as error:
        raise ValueError(f"{label}無法通過共用影音驗收：{error}") from error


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
    qa_report_path = str(bundle.get("qa_report_path") or "").strip()
    if not qa_report_path:
        raise ValueError("發布清單缺少 qa_report_path；沒有本次製片 QA 報告不得上傳。")
    require_publish_ready(qa_report_path, pipeline=pipeline,
                          privacy_status=_privacy_status())
    main_path = _require_file(bundle.get("main_video_path"), "主片")
    _probe_video(main_path, "主片")
    short_path = bundle.get("short_video_path")
    if short_path and _upload_shorts_enabled():
        _probe_video(
            _require_file(short_path, "Shorts"), "Shorts",
            expected_dimensions=(1080, 1920),
        )
    thumb_path = bundle.get("thumb_path")
    if thumb_path:
        _require_file(thumb_path, "封面縮圖")
    return bundle



def main():
    _bundle = _load_bundle()
    if os.environ.get("STRICT_REVIEW_EVIDENCE_PATH"):
        _bundle["strict_review_evidence"] = os.environ["STRICT_REVIEW_EVIDENCE_PATH"]
    # 字幕證據（Mo 2026-12-25）：審查後產生的 subtitle_evidence
    # JSON 路徑，公開複核在 strict bundle_block_reasons 內執行；
    # 未提供且 bundle 無紀錄時公開 fail-closed。
    if os.environ.get("SUBTITLE_EVIDENCE_PATH"):
        _bundle["subtitle_evidence"] = os.environ["SUBTITLE_EVIDENCE_PATH"]
    bundle = _validate_bundle(_bundle)
    # 舊產物閘門：bundle 產出戳記傳給上傳入口判定（無戳記的舊 bundle 公開會被擋）
    if bundle.get("produced_at"):
        os.environ["ARTIFACT_PRODUCED_AT"] = str(bundle["produced_at"])
    privacy = _privacy_status()
    print(f"=== 一鍵發佈預覽成片至 YouTube（隱私：{privacy}）===")
    # 圖卡意義閘門（Mo 2026-12-18，所有 GitHub 產線）：裸數字／
    # 泛用標籤擋公開；bundle 無閘門紀錄（舊產物）公開同樣擋下。
    from media.meaning_gate import bundle_block_reasons
    _meaning_blocks = bundle_block_reasons(bundle, privacy)
    if _meaning_blocks:
        raise RuntimeError(
            "[Meaning Gate] 圖卡意義閘門擋公開：" + "；".join(_meaning_blocks))
    # 嚴格審查鐵則（Mo 2026-12-22 12:28）：逐幕證據清單缺失／宣稱
    # 真實截圖但素材非 official_screenshot，擋公開；bundle 無證據
    # 紀錄（舊產物）公開同樣 fail-closed。抽幀量測 QA 分數 log
    # 不算驗證，證據必須是整片逐幕看完聽完的清單。
    from media.strict_review_gate import bundle_block_reasons as _strict_blocks
    _strict_reasons = _strict_blocks(bundle, privacy)
    if _strict_reasons:
        raise RuntimeError(
            "[Strict Review Gate] 嚴格審查閘門擋公開："
            + "；".join(_strict_reasons))

    youtube = youtube_uploader.build_youtube_client()
    if youtube is None:
        raise RuntimeError(
            "YouTube 用戶端建立失敗：請確認 ENABLE_YOUTUBE_UPLOAD=true 且已設定 "
            "YT_CLIENT_ID／YT_CLIENT_SECRET／YT_REFRESH_TOKEN。"
        )

    main_path = _require_file(bundle.get("main_video_path"), "主片")
    short_path = bundle.get("short_video_path") if _upload_shorts_enabled() else None
    short_description = str(bundle.get("short_description") or "").strip()
    if short_path and "{main_video_url}" not in short_description and "{short_main_url}" not in short_description:
        # 說明第一行必須主片連結（2026-12-19 定版），不再附加在尾巴。
        short_description = (
            f"▶️ 完整市場解析（主片）：{{main_video_url}}\n\n{short_description}".strip()
        )

    result = youtube_uploader.upload_episode_outputs(
        youtube,
        main_video_path=main_path,
        thumb_path=bundle.get("thumb_path"),
        main_title=bundle.get("main_title") or "加密貨幣分析",
        main_description=bundle.get("main_description") or "",
        tags=bundle.get("tags") or [],
        show_dca=False,
        cur_p=0,
        btc_pct=0.0,
        fng_num=0,
        is_test=False,
        short_video_path=short_path,
        short_title=bundle.get("short_title") or "精華 Shorts #Shorts",
        short_description=short_description,
        short_tags=bundle.get("tags") or ["Shorts", "比特幣", "幣看深潛"],
        short_asset="Shorts",
        short_upload_asset="Shorts",
        privacy_status=privacy,
        publish_engagement=bool(str(bundle.get("first_comment") or "").strip()),
        engagement_comment=bundle.get("first_comment") or "",
        comment_asset="置頂留言",
        add_to_playlist=True,
        main_asset="主片",
        main_thumbnail_asset="封面縮圖",
    )
    video_id = result["main_video_id"]
    if result.get("short_video_id"):
        print("Uploaded YouTube Short:", result["short_video_id"])
    print("=== 發佈完成 ===")
    print(f"主片網址：https://www.youtube.com/watch?v={video_id}")


if __name__ == "__main__":
    main()