import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
import presentation
from scripts.production import is_test_mode, youtube_upload_enabled
from scripts.stale_artifact_gate import assert_public_fresh, stamp_fields
from scripts.text import clean_slide_title
from scripts.youtube_metadata import (
    REPORTING_POSITIONING, build_funnel_short_description,
    with_reporting_disclaimer)
from media.ffmpeg_utils import verify_media_output
from media.short_strategy import short_topic_headline, shorten_short_beat_text
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


VALID_PRIVACY_STATUSES = ("public", "unlisted", "private")


def env_privacy_status():
    """上傳隱私狀態：YT_PRIVACY_STATUS 環境變數，預設 unlisted。

    正式派送由 workflow_dispatch 的 privacy_status 輸入帶入；排程觸發
    無輸入時維持既有預設 unlisted（Mo 驗收後再決定公開）。非法值
    一律退回 unlisted，絕不誤公開。
    """
    value = str(os.environ.get("YT_PRIVACY_STATUS") or "unlisted").strip().lower()
    return value if value in VALID_PRIVACY_STATUSES else "unlisted"


def probe_media_duration_seconds(path):
    """ffprobe 讀實際媒體長度（秒）；讀不到回 None，呼叫端不得代填數字。"""
    if not path or not os.path.isfile(path):
        return None
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        duration = float((result.stdout or "").strip())
    except ValueError:
        return None
    return duration if duration > 0 else None


def build_short_description_intro(today_str, duration_seconds=None):
    """Shorts 說明欄首句：取實際片長。

    run 49131675876：說明寫「50 秒快訊」，實際僅 10.872s。秒數一律取
    實際成片 ffprobe 長度；量不到時不寫秒數，絕不寫推測數字。
    """
    if duration_seconds and float(duration_seconds) > 0:
        return f"{today_str} 幣圈市場 {int(round(float(duration_seconds)))} 秒快訊。"
    return f"{today_str} 幣圈市場快訊。"


def write_publish_bundle(
    pipeline_type,
    main_video_path,
    short_video_path,
    thumb_path,
    main_title,
    main_description,
    short_title,
    short_description,
    tags,
    first_comment,
    bundle_path="publish_bundle.json",
    qa_report_path="production_qa_report.json",
    chapters=None,
    meaning_gate_reasons=None,
    strict_review_evidence=None,
    scene_claims=None,
    subtitle_evidence=None,
    subtitle_gate_reasons=None,
):
    """輸出標準化的發佈清單，供雲端一鍵發佈腳本（publish_preview_to_youtube.py）讀取。"""
    bundle = {
        "pipeline_type": pipeline_type,
        "main_video_path": main_video_path,
        "short_video_path": short_video_path,
        "thumb_path": thumb_path,
        "main_title": main_title,
        "main_description": main_description,
        "short_title": short_title,
        "short_description": short_description,
        "tags": list(tags or []),
        "first_comment": first_comment,
        "qa_report_path": qa_report_path,
        "chapters": validate_chapters(chapters),
        **stamp_fields(),
        # 圖卡意義閘門紀錄（Mo 2026-12-18）：呼叫端未傳＝不寫此鍵，
        # publish_preview 公開時 fail-closed 擋下，不得假裝通過。
        **({"meaning_gate_reasons": list(meaning_gate_reasons)}
           if meaning_gate_reasons is not None else {}),
        # 嚴格審查鐵則（Mo 2026-12-22 12:28）：逐幕證據清單（dict 或
        # JSON 檔路徑）與逐幕宣稱／素材清單。呼叫端未傳＝不寫此鍵，
        # publish_preview 公開時 fail-closed 擋下，不得假裝審查通過。
        **({"strict_review_evidence": strict_review_evidence}
           if strict_review_evidence is not None else {}),
        **({"scene_claims": list(scene_claims)}
           if scene_claims is not None else {}),
        # 字幕完整呈現閘門（Mo 2026-12-25）：字幕證據（dict 或
        # JSON 檔路徑，media/subtitle_gate.py 格式）與生產端閘門
        # 理由。呼叫端未傳＝不寫此鍵，publish_preview 公開時
        # fail-closed 擋下，不得假裝字幕已核對（照 meaning gate）。
        **({"subtitle_evidence": subtitle_evidence}
           if subtitle_evidence is not None else {}),
        **({"subtitle_gate_reasons": list(subtitle_gate_reasons)}
           if subtitle_gate_reasons is not None else {}),
    }
    with open(bundle_path, "w", encoding="utf-8") as bundle_file:
        json.dump(bundle, bundle_file, ensure_ascii=False, indent=2)
        bundle_file.write("\n")
    print(f"已輸出發佈清單：{bundle_path}")
    return bundle


def _write_metadata(section, title, description, mode):
    """寫 youtube_metadata.txt：本地驗收／手動取用檔，寫完整說明欄。

    run 49108840641 教訓：這裡曾套用 _safe_description 的 5000 位元組
    上限，檔案只剩 4,701／17,422 字（27%），在署名條目中間斷掉，無
    章節／數據／hashtag，無法直接取用。檔案不是上傳 payload（上傳另
    走 _insert_video 的 _safe_description 字數上限），必須寫全文；寫
    完讀回驗證，缺失即大聲失敗。
    """
    description = _clean_description_text(description)
    section_text = f"{section}標題：\n{title}\n\n{section}說明欄與章節時間軸：\n{description}\n\n"
    with open("youtube_metadata.txt", mode, encoding="utf-8") as metadata_file:
        metadata_file.write(section_text)
    with open("youtube_metadata.txt", encoding="utf-8") as metadata_file:
        written = metadata_file.read()
    missing = []
    if f"{section}標題：" not in written:
        missing.append("標題")
    if description and description not in written:
        missing.append("說明欄全文")
    if missing:
        raise RuntimeError(
            f"youtube_metadata.txt 寫入不完整（缺少：{'、'.join(missing)}）:"
            "該檔不可直接取用，請檢查寫入路徑。"
        )


def _print_studio_links(video_id):
    text = str(video_id or "")
    if not text or text.startswith(("TEST", "UPLOAD")):
        return
    print(f"影片連結：https://www.youtube.com/watch?v={text}")
    print(f"後台編輯：https://studio.youtube.com/video/{text}/edit")


def _playlist_permission_skip(error):
    if "insufficientPermissions" in str(error):
        print("播放清單權限不足（insufficientPermissions），略過。")
        return True
    return False


_VIDEO_ID = re.compile(r"^[0-9A-Za-z_-]{11}$")


def is_real_video_id(video_id):
    return bool(_VIDEO_ID.fullmatch(str(video_id or "")))


def _safe_title(title):
    return str(title or "").replace("<", "").replace(">", "").strip()[:95]


def _safe_tags(tags):
    kept = []
    used = 0
    for tag in tags or []:
        text = str(tag).replace("<", "").replace(">", "").strip()
        if not text:
            continue
        extra = len(text) + (1 if kept else 0)
        if used + extra > 450:
            break
        kept.append(text)
        used += extra
    return kept


def _clean_description_text(description):
    """清理說明欄禁用字元（不截斷）：本地檔案用，全文保留。"""
    text = str(description or "").replace("<", "").replace(">", "")
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "", text)
    return text.strip()


def _safe_description(description):
    """清理 YouTube 說明欄：移除禁用字元並限制長度不超過 5000 字元。

    YouTube 上限是 5000 個字元，不是 5000 位元組：舊版以 UTF-8 位元組
    截斷，中文說明欄只剩約 1,600 字就被切斷（run 49108840641 的
    youtube_metadata.txt 只剩 27% 正是同一行程式造成）。上傳 payload
    仍以此函式截斷；本地 youtube_metadata.txt 另走 _write_metadata
    的全文寫入，不受此限。
    """
    text = _clean_description_text(description)
    if len(text) > 5000:
        text = text[:5000].rstrip()
    return text.strip()


def _api_error_text(error):
    content = getattr(error, "content", b"") or b""
    if isinstance(content, bytes):
        content = content.decode("utf-8", errors="replace")
    return f"{type(error).__name__}: {error}\n{content}".strip()


def _record_upload_failure(asset, error):
    with open("UPLOAD_FAILED.flag", "a", encoding="utf-8") as flag_file:
        flag_file.write(f"{asset}：{_api_error_text(error)}\n")

    if "uploadLimitExceeded" in str(error):
        print(f"警告：YouTube 每日上傳數量已達上限，{asset}上傳未完成；成片與中繼資料已保留供下載補發。")
    else:
        print(f"警告：{asset}上傳失敗；成片與中繼資料已保留供下載補發。")


def _fail_upload(asset, error):
    print(f"{asset} 上傳失敗，完整 API 錯誤：\n{_api_error_text(error)}")
    _record_upload_failure(asset, error)
    raise error


def _is_auth_error(error):
    text = f"{type(error).__name__}: {error}"
    if type(error).__name__ == "RefreshError":
        return True
    return any(
        marker in text
        for marker in (
            "invalid_grant",
            "invalid_client",
            "invalid_rapt",
            "unauthorized_client",
            "Invalid Credentials",
            "authError",
        )
    )


def _surface_side_error(asset, error):
    """授權失效必須中止。其餘附帶動作印出完整錯誤，不再假裝不影響主程式。"""
    if _is_auth_error(error):
        _fail_upload(asset, error)
    print(f"{asset}失敗，完整 API 錯誤：\n{_api_error_text(error)}")


def _accepted_upload(response, asset):
    video_id = (response or {}).get("id")
    status = (response or {}).get("status") or {}
    upload_status = str(status.get("uploadStatus") or "")
    if not is_real_video_id(video_id):
        _fail_upload(asset, RuntimeError(f"沒有取得 11 碼 video_id：{response!r}"))
    if upload_status in {"failed", "rejected", "deleted"}:
        reason = status.get("failureReason") or status.get("rejectionReason") or ""
        _fail_upload(
            asset,
            RuntimeError(
                f"YouTube 拒絕上傳：uploadStatus={upload_status} reason={reason} response={response!r}"
            ),
        )
    return video_id, upload_status


def _confirm_upload_status(
    youtube, video_id, asset, *, wait_seconds=None, poll_interval_seconds=None
):
    """Confirm acceptance, then poll processing without treating pending as failure."""
    if wait_seconds is None:
        try:
            wait_seconds = float(os.environ.get("YOUTUBE_PROCESSING_WAIT_SECONDS", "300"))
        except (TypeError, ValueError):
            wait_seconds = 300.0
    if poll_interval_seconds is None:
        try:
            poll_interval_seconds = float(
                os.environ.get("YOUTUBE_PROCESSING_POLL_INTERVAL_SECONDS", "15")
            )
        except (TypeError, ValueError):
            poll_interval_seconds = 15.0
    wait_seconds = max(0.0, min(1800.0, float(wait_seconds)))
    poll_interval_seconds = max(1.0, min(60.0, float(poll_interval_seconds)))
    deadline = time.monotonic() + wait_seconds
    last_upload_status = ""
    last_processing_status = ""

    while True:
        try:
            listed = youtube.videos().list(
                part="status,processingDetails",
                id=video_id,
            ).execute()
        except Exception as error:
            _fail_upload(asset, error)
        items = (listed or {}).get("items") or []
        if not items:
            _fail_upload(
                asset,
                RuntimeError(f"videos.list 查無 {video_id}，無法確認上傳狀態：{listed!r}"),
            )

        status = items[0].get("status") or {}
        processing = items[0].get("processingDetails") or {}
        upload_status = str(status.get("uploadStatus") or "")
        processing_status = str(processing.get("processingStatus") or "")
        last_upload_status = upload_status
        last_processing_status = processing_status

        failed = upload_status in {"failed", "rejected", "deleted"} or processing_status in {
            "failed", "terminated",
        }
        if failed or upload_status not in {"uploaded", "processed"}:
            reason = (
                status.get("failureReason")
                or status.get("rejectionReason")
                or processing.get("processingFailureReason")
                or ""
            )
            _fail_upload(
                asset,
                RuntimeError(
                    f"YouTube 上傳狀態無法確認：{video_id} uploadStatus={upload_status or 'missing'} "
                    f"processingStatus={processing_status or 'missing'} reason={reason} status={status!r}"
                ),
            )

        if upload_status == "processed" or processing_status == "succeeded":
            print(
                f"{asset} 已完成 YouTube 處理：{video_id} "
                f"uploadStatus={upload_status} processingStatus={processing_status or 'succeeded'}"
            )
            return video_id

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        print(
            f"{asset} 已上傳，YouTube 仍在處理：{video_id} "
            f"uploadStatus={upload_status} processingStatus={processing_status or 'pending'} "
            f"；{remaining:.0f} 秒後再確認。"
        )
        time.sleep(min(poll_interval_seconds, remaining))

    # A timeout means YouTube accepted the file but has not finished transcoding.
    # Keep the upload successful and expose the pending state clearly in logs.
    print(
        f"[YouTube Processing Pending] {asset} 已成功上傳但尚未完成轉檔：{video_id} "
        f"uploadStatus={last_upload_status} processingStatus={last_processing_status or 'pending'} "
        f"；可稍後於 YouTube Studio 確認。"
    )
    return video_id


def build_youtube_client(*, default=False):
    if is_test_mode():
        print("[TEST_MODE] 測試模式已啟用：跳過 YouTube OAuth 連線與影片上傳（保留每日上傳配額）。")
        return None
    if not youtube_upload_enabled(default=bool(default)):
        print("[ENABLE_YOUTUBE_UPLOAD=false] YouTube 上傳已停用：跳過 YouTube OAuth 驗證與影片上傳。")
        return None
    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
        token_uri="".join(["https", "://", "oauth2.", "googleapis.", "com", "/token"]),
        client_id=os.environ["YT_CLIENT_ID"].strip(),
        client_secret=os.environ["YT_CLIENT_SECRET"].strip(),
    )
    return build("youtube", "v3", credentials=creds)


def _build_engagement_comment(cur_p, btc_pct, fng_num, show_dca):
    """根據當日行情產生一則互動二選一留言文字。

    數字一律是劇本數字（呼叫端傳劇本價，見 build_and_upload）；二選一不得
    提 DCA／定投／定期定額（Mo 2026-12-12 決定：DCA 帳本不需要，影片與
    留言都不提）。show_dca 分支保留介面相容，但同樣不提定投。
    btc_pct 是 TaggedPercent／裸 float／None：方向詞（強勢上漲／明顯回落）
    只從 24H 價格漲跌語意推導；成交量增幅改寫中性句（只陳述成交量事實，
    不斷言漲跌——run 49131675876：+52.65% 是成交量增幅，舊模板卻寫
    「強勢上漲」，與口播「價格下跌 27.20%」完全相反）；語意不明時只寫
    現價，不斷言方向。
    """
    from scripts.formatting import PCT_KIND_SPOT_VOLUME_CHANGE, normalize_pct_arg

    tagged = normalize_pct_arg(btc_pct)
    if show_dca:
        return (
            f"🐾 今天 BTC 站在 {presentation.format_usd(cur_p)}！\n\n"
            "你現在的選擇是「逢低分批進場」還是「空手觀望、等待更明確訊號」？\n"
            "留言告訴比特汪與以太喵，讓我們一起追蹤你的策略！👇"
        )
    fear_clause = f"，恐慌貪婪指數 {fng_num}" if fng_num is not None else ""
    if tagged is not None and tagged.kind == PCT_KIND_SPOT_VOLUME_CHANGE:
        return (
            f"🐾 今天 BTC 站在 {presentation.format_usd(cur_p)}，{tagged.display_text()}{fear_clause}！\n"
            "你現在的策略是「逢低分批買進」還是「空手觀望、等待更明確訊號」？\n"
            "留言告訴比特汪與以太喵！👇 #幣看深潛"
        )
    if tagged is not None:
        direction = "強勢上漲" if tagged.value >= 1.5 else ("明顯回落" if tagged.value <= -1.5 else "橫盤震盪")
        return (
            f"🐾 今天 BTC {direction}（{tagged.signed_text}）{fear_clause}！\n"
            "你現在的策略是「逢低分批買進」還是「空手觀望、等待更明確訊號」？\n"
            "留言告訴比特汪與以太喵！👇 #幣看深潛"
        )
    return (
        f"🐾 今天 BTC 站在 {presentation.format_usd(cur_p)}{fear_clause}！\n"
        "你現在的策略是「逢低分批買進」還是「空手觀望、等待更明確訊號」？\n"
        "留言告訴比特汪與以太喵！👇 #幣看深潛"
    )


def _resolve_playlist_id(youtube):
    """優先讀環境變數；若未設定則查詢頻道內含「幣看深潛」的播放清單。查詢失敗直接拋出。"""
    env_id = os.environ.get("YOUTUBE_PLAYLIST_ID", "").strip()
    if env_id:
        return env_id
    channel_resp = youtube.channels().list(part="id", mine=True).execute()
    channel_id = (channel_resp.get("items") or [{}])[0].get("id", "")
    if not channel_id:
        return None
    pl_resp = youtube.playlists().list(
        part="snippet",
        channelId=channel_id,
        maxResults=50,
    ).execute()
    for item in pl_resp.get("items", []):
        if "幣看深潛" in item["snippet"].get("title", ""):
            return item["id"]
    return None


def upload_main_video(
    youtube, video_path, thumb_path, title, description, tags, show_dca,
    cur_p, btc_pct, fng_num, is_test, *, privacy_status="unlisted",
    publish_engagement=True, add_to_playlist=True, asset="主片",
    thumbnail_asset="封面縮圖",
    engagement_comment=None,
    comment_asset="互動留言",
    playlist_title=None,
    create_playlist_if_missing=False,
    playlist_asset="播放清單",
):
    try:
        os.remove("UPLOAD_FAILED.flag")
    except FileNotFoundError:
        pass
    _write_metadata(asset, title, description, "w")

    if is_test or youtube is None:
        print("\n" + "=" * 50)
        print(f"[TEST_MODE] 主片已成功渲染完成：{video_path}")
        print(f"[TEST_MODE] 封面縮圖已就緒：{thumb_path}")
        print(f"[TEST_MODE] 預計主片標題：{title[:95]}")
        print(f"[TEST_MODE] 預計說明欄與章節：\n{description}")
        if publish_engagement:
            preview_comment = (
                engagement_comment
                if engagement_comment is not None
                else _build_engagement_comment(cur_p, btc_pct, fng_num, show_dca)
            )
            print(f"[TEST_MODE] 互動留言預覽：\n{preview_comment}")
        print("=" * 50 + "\n")
        return "TEST_MAIN_VIDEO_ID"

    video_id = _insert_video(
        youtube,
        video_path,
        title,
        description,
        tags or ["比特幣", "加密貨幣", "BTC", "ETH", "SOL", "技術分析", "均線", "RSI", "幣看深潛"],
        asset,
        privacy_status=privacy_status,
    )
    print("Uploaded Video ID:", video_id)
    _print_studio_links(video_id)

    upload_thumbnail(youtube, video_id, thumb_path, asset=thumbnail_asset)
    if publish_engagement:
        comment_text = (
            engagement_comment
            if engagement_comment is not None
            else _build_engagement_comment(cur_p, btc_pct, fng_num, show_dca)
        )
        publish_comment(
            youtube,
            video_id,
            comment_text,
            asset=comment_asset,
        )
    if add_to_playlist:
        add_video_to_playlist(
            youtube, video_id,
            playlist_title=playlist_title,
            create_if_missing=bool(create_playlist_if_missing),
            asset=playlist_asset,
        )

    return video_id



def upload_episode_outputs(
    youtube,
    *,
    main_video_path,
    thumb_path,
    main_title,
    main_description,
    tags,
    show_dca,
    cur_p,
    btc_pct,
    fng_num,
    is_test,
    short_video_path=None,
    short_title=None,
    today_str="",
    short_description_suffix="",
    short_asset="Shorts",
    privacy_status="unlisted",
    publish_engagement=True,
    add_to_playlist=True,
    main_asset="主片",
    main_thumbnail_asset="封面縮圖",
    short_description=None,
    short_max_duration_seconds=None,
    short_tags=None,
    short_upload_asset="Shorts",
    playlist_title=None,
    create_playlist_if_missing=False,
    playlist_asset="播放清單",
    playlist_after_shorts=False,
    engagement_comment=None,
    comment_asset="互動留言",
):
    """Run the shared main → optional Shorts upload lifecycle for every programme.

    Main upload is mandatory. Shorts are optional: their validation or upload failure
    is reported but never turns a successfully uploaded main episode into a failure.
    Programme-specific titles, descriptions, tags and market context remain inputs.
    """
    main_upload_options = {}
    if playlist_title:
        main_upload_options = {
            "playlist_title": playlist_title,
            "create_playlist_if_missing": bool(create_playlist_if_missing),
            "playlist_asset": playlist_asset,
        }
    main_video_id = upload_main_video(
        youtube,
        video_path=main_video_path,
        thumb_path=thumb_path,
        title=main_title,
        description=main_description,
        tags=tags,
        show_dca=bool(show_dca),
        cur_p=cur_p,
        btc_pct=btc_pct,
        fng_num=fng_num,
        is_test=bool(is_test),
        privacy_status=privacy_status,
        publish_engagement=bool(publish_engagement),
        add_to_playlist=bool(add_to_playlist and not playlist_after_shorts),
        asset=main_asset,
        thumbnail_asset=main_thumbnail_asset,
        engagement_comment=engagement_comment,
        comment_asset=comment_asset,
        **main_upload_options,
    )
    short_video_id = None
    short_upload_error = None
    if short_video_path:
        try:
            short_video_id = upload_short_video(
                youtube,
                short_path=short_video_path,
                main_video_id=main_video_id,
                cur_p=cur_p,
                fng_num=fng_num,
                today_str=today_str,
                short_title=short_title,
                description_suffix=short_description_suffix,
                description=short_description,
                max_duration_seconds=short_max_duration_seconds,
                tags=short_tags,
                asset=short_upload_asset,
                privacy_status=privacy_status,
            )
        except Exception as error:
            short_upload_error = {
                "type": type(error).__name__,
                "message": str(error),
            }
            print(
                f"::warning::{short_asset} 上傳失敗；主片已完成，不受影響："
                f"{type(error).__name__}: {error}"
            )
    else:
        print(f"[{short_asset}] 本次沒有合格短片，僅上傳主片。")
    if (
        playlist_after_shorts
        and add_to_playlist
        and not is_test
        and youtube is not None
        and is_real_video_id(main_video_id)
    ):
        add_video_to_playlist(
            youtube,
            main_video_id,
            playlist_title=playlist_title,
            create_if_missing=bool(create_playlist_if_missing),
            asset=playlist_asset,
        )
    return {
        "main_video_id": main_video_id,
        "short_video_id": short_video_id,
        "short_uploaded": bool(short_video_id),
        "short_upload_error": short_upload_error,
    }

def build_daily_short_title(sdata):
    """Shorts 標題必須直接對應短片主題，不以行情數字或恐慌指數充當標題。

    主題來源與口播 headline 共用 short_topic_headline（見
    media/short_strategy）：editorial_lead → core_conflict → 第一張
    投影片標題。run 49131675876 的標題取第一張投影片（Hylo），口播卻是
    本集核心主軸（RSI 極度超賣）——標題改跟口播走（選項 b），因為
    Shorts 是本集核心預告，不是第一則新聞的預告。超長標題在分句處斷開，
    不得句中硬截。
    """
    topic = short_topic_headline(sdata, clean_slide_title)
    topic = re.sub(r"^【幣看深潛】\s*", "", topic)
    topic = re.sub(r"\s*[（(]\d{4}年?\d{1,2}月?\d{1,2}日?[）)]\s*$", "", topic)
    topic = re.sub(r"\s+", " ", topic).strip(" ｜|：:，,。")
    if not topic:
        raise RuntimeError("無法從當日短片主題產生 Shorts 標題，停止使用無關的行情通用標題。")

    suffix = " #Shorts"
    max_topic_length = 95 - len(suffix)
    if len(topic) > max_topic_length:
        topic = shorten_short_beat_text(topic, max_chars=max_topic_length).strip(
            " ｜|：:，,。"
        ) or topic[:max_topic_length].rstrip(" ｜|：:，,。")
    return f"{topic}{suffix}"


def upload_short_video(
    youtube, short_path, main_video_id, cur_p, fng_num, today_str,
    short_title=None, description_suffix="", *, description=None, tags=None,
    asset="Shorts", privacy_status="unlisted", max_duration_seconds=None,
):
    verify_media_output(
        short_path,
        require_audio=True,
        expected_dimensions=(1080, 1920),
    )
    # 上傳前時長閘門（日報引流 ≤45s）：超標不上傳 Shorts，明列 log；
    # 呼叫端（upload_episode_outputs）已保證主片不受影響。
    if max_duration_seconds:
        _duration = probe_media_duration_seconds(short_path)
        if _duration and _duration > float(max_duration_seconds):
            print(
                f"::warning::[Shorts Duration Gate] 成片 {_duration:.2f}s "
                f"超過 {float(max_duration_seconds):g}s 上限，不上傳 Shorts。")
            raise RuntimeError(
                f"SHORTS_DURATION_GATE_SKIPPED: 成片 {_duration:.2f}s "
                f"超過 {float(max_duration_seconds):g}s 上限，不上傳 Shorts。")
    main_video_url = (
        f"https://www.youtube.com/watch?v={main_video_id}"
        if is_real_video_id(main_video_id) else ""
    )
    short_title = str(short_title or "").strip()
    if not short_title:
        raise RuntimeError("上傳 Shorts 前必須提供與短片主題一致的標題。")
    if description is None:
        # 說明第一行主片連結，免責在連結之後（2026-12-19 定版）。
        short_description = build_funnel_short_description(
            main_video_url,
            f"{build_short_description_intro(today_str, probe_media_duration_seconds(short_path))}\n\n"
            + "本內容為公開資訊整理，不構成投資建議。加密貨幣波動劇烈，請審慎評估風險。\n"
            + (str(description_suffix or "").strip() + "\n" if description_suffix else "")
            + "#Shorts #比特幣 #BTC #以太幣 #ETH #幣看深潛",
        )
    else:
        short_description = (
            str(description)
            .replace("{main_video_url}", main_video_url)
            .replace("{short_main_url}", f"https://youtu.be/{main_video_id}")
        )

    _write_metadata(asset, short_title, short_description, "a")

    if (
        not youtube_upload_enabled(default=False)
        or youtube is None
        or str(main_video_id or "").startswith(("TEST", "PREVIEW"))
    ):
        print("\n" + "=" * 50)
        print(f"[TEST_MODE] Shorts 短片已成功渲染完成：{short_path}")
        print(f"[TEST_MODE] 預計 Shorts 標題：{short_title[:95]}")
        print(f"[TEST_MODE] 預計 Shorts 說明欄：\n{short_description}")
        print("=" * 50 + "\n")
        return "TEST_SHORT_VIDEO_ID"

    if main_video_id and not is_real_video_id(main_video_id):
        _fail_upload(
            asset,
            RuntimeError(f"主片 video_id 格式無效，無法關聯 Shorts：{main_video_id!r}，成片已保留：{short_path}"),
        )

    short_id = _insert_video(
        youtube,
        short_path,
        short_title,
        short_description,
        tags or ["Shorts", "比特幣", "BTC", "以太幣", "ETH", "幣看深潛"],
        asset,
        privacy_status=privacy_status,
    )
    print("Uploaded YouTube Short:", short_id)
    _print_studio_links(short_id)
    return short_id


PLAYLIST_EVERGREEN = "【幣看深潛｜加密貨幣百科】"
# 2026-12-12 隱私鐵則（Mo 決定）：影片說明欄、Shorts 說明、置頂／互動
# 留言絕對不能出現任何帳本連結或任何會透露個人專案／個人訊息的網址。
# 原始專案網址與短網址轉接都已停用：短連結點開最終還是會落到個人
# 專案頁，有風險，而且帳本連結不是重要的東西，直接拿掉。此處不再
# 保留帳本連結常數；日後如需公開連結，必須先經 Mo 同意，且不得
# 指向個人帳號或個人專案。


def validate_external_links(urls, *, timeout=10, opener=None):
    """HEAD/GET each URL and report its final status after redirects.

    Returns a list of {"url", "final_url", "status", "ok", "error"} dicts.
    Never raises for a bad link; the caller decides whether to block publish.
    """
    opener = opener or urllib.request.build_opener()
    results = []
    for url in urls or []:
        url = str(url or "").strip()
        if not url:
            continue
        request = urllib.request.Request(
            url, method="GET", headers={"User-Agent": "Mozilla/5.0"},
        )
        try:
            with opener.open(request, timeout=timeout) as response:
                status = int(response.status)
                results.append({
                    "url": url, "final_url": response.geturl(),
                    "status": status, "ok": status == 200, "error": None,
                })
        except urllib.error.HTTPError as error:
            results.append({
                "url": url, "final_url": str(error.geturl() or url),
                "status": int(error.code), "ok": False,
                "error": f"HTTP {error.code}",
            })
        except Exception as error:  # network down, DNS failure, timeout, ...
            results.append({
                "url": url, "final_url": url, "status": None, "ok": False,
                "error": type(error).__name__ + ": " + str(error),
            })
    return results


def require_external_links_ok(urls, *, timeout=10, opener=None):
    """Block publish when any linked URL does not return HTTP 200."""
    results = validate_external_links(urls, timeout=timeout, opener=opener)
    failures = [item for item in results if not item["ok"]]
    if failures:
        detail = "; ".join(
            f"{item['url']} -> {item['final_url']} "
            f"({item['status'] or item['error']})"
            for item in failures
        )
        raise RuntimeError("發布連結驗證失敗（須為 HTTP 200）：" + detail)
    return results


_CHAPTER_LINE = re.compile(r"^(\d{2}):(\d{2})\s+(.+)$")


def validate_chapters(chapters):
    """Validate a YouTube chapter list: first starts 00:00, strictly increasing.

    Accepts "MM:SS title" strings. YouTube needs at least 3 chapters and the
    first must start at 00:00, otherwise it builds no chapters at all.
    """
    lines = [str(line).strip() for line in (chapters or []) if str(line).strip()]
    if not lines:
        return []
    if len(lines) < 3:
        raise ValueError(f"章節至少需要 3 章，目前只有 {len(lines)} 章")
    parsed = []
    for line in lines:
        match = _CHAPTER_LINE.match(line)
        if not match:
            raise ValueError(f"章節格式錯誤（須為 MM:SS 標題）：{line!r}")
        minutes, seconds, title = int(match.group(1)), int(match.group(2)), match.group(3).strip()
        if seconds >= 60:
            raise ValueError(f"章節秒數錯誤：{line!r}")
        if not title or title.startswith("SLIDE_") or title.startswith("段落 "):
            raise ValueError(f"章節標題不可為空或使用投影片代號：{line!r}")
        parsed.append((minutes * 60 + seconds, line))
    if parsed[0][0] != 0:
        raise ValueError(f"第一章必須從 00:00 開始，目前為 {parsed[0][1]!r}")
    for (previous_seconds, previous), (seconds, line) in zip(parsed, parsed[1:]):
        if seconds <= previous_seconds:
            raise ValueError(f"章節時間必須遞增：{previous!r} 之後出現 {line!r}")
    return [line for _, line in parsed]


def _playlist_by_title(youtube, title):
    channel_resp = youtube.channels().list(part="id", mine=True).execute()
    channel_id = (channel_resp.get("items") or [{}])[0].get("id", "")
    if not channel_id:
        return None
    response = youtube.playlists().list(part="snippet", channelId=channel_id, maxResults=50).execute()
    for item in response.get("items", []):
        if item["snippet"].get("title") == title:
            return item["id"]
    created = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {"title": title, "description": "幣看深潛常青教學，不隨每日新聞過期。"},
            "status": {"privacyStatus": "unlisted"},
        },
    ).execute()
    return created.get("id")


def upload_thumbnail(youtube, video_id, thumb_path, asset="封面縮圖"):
    """統一上傳自訂縮圖；附帶動作錯誤依共用授權規則處理。"""
    if not thumb_path or not os.path.isfile(thumb_path):
        print(f"{asset}不存在，略過：{thumb_path!r}")
        return False
    try:
        youtube.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(thumb_path)).execute()
        print(f"{asset}已成功上傳。")
        return True
    except Exception as error:
        _surface_side_error(asset, error)
        return False


def publish_comment(youtube, video_id, comment_text, asset="互動留言"):
    """統一發布影片留言。隱私鐵則：留言絕對不補任何連結。"""
    text = str(comment_text or "").strip()
    if not text:
        print(f"{asset}內容為空，略過。")
        return False
    try:
        youtube.commentThreads().insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": text}}}},
        ).execute()
        print(f"{asset}已成功發布。\nYouTube Data API v3 不支援程式自動置頂留言，請至 YouTube Studio 手動置頂。")
        return True
    except Exception as error:
        _surface_side_error(asset, error)
        return False


def add_video_to_playlist(youtube, video_id, playlist_title=None, create_if_missing=False, asset="播放清單"):
    """統一加入播放清單；可指定教學清單，或使用每日節目的既有清單解析規則。"""
    try:
        if playlist_title:
            playlist_id = _playlist_by_title(youtube, playlist_title) if create_if_missing else None
        else:
            playlist_id = _resolve_playlist_id(youtube)
        if not playlist_id:
            print(f"{asset}不存在或未設定，略過。")
            return None
        youtube.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
        ).execute()
        print(f"影片已成功加入{asset}：{playlist_id}")
        return playlist_id
    except Exception as error:
        if not _playlist_permission_skip(error):
            _surface_side_error(asset, error)
        return None

def _insert_video(youtube, path, title, description, tags, asset="影片", privacy_status="unlisted"):
    """所有節目共用的影片上傳入口，統一 Metadata 清理與上傳狀態驗證。"""
    privacy = str(privacy_status or "unlisted").strip().lower()
    if privacy not in {"public", "unlisted", "private"}:
        raise ValueError(f"不支援的 YouTube 隱私狀態：{privacy!r}")
    assert_public_fresh(path, privacy, asset=asset)
    safe_title = _safe_title(title)
    safe_description = _safe_description(description)
    safe_tags = _safe_tags(tags)
    original_bytes = len(str(description or "").encode("utf-8", errors="replace"))
    if safe_description != str(description or ""):
        print(f"[YouTube Metadata] {asset}說明欄已自動清理：原始 {original_bytes} bytes，送出 {len(safe_description.encode('utf-8'))} bytes。")
    try:
        request = youtube.videos().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": safe_title,
                    "description": safe_description,
                    "tags": safe_tags,
                    "categoryId": "27",
                },
                "status": {"privacyStatus": privacy},
            },
            media_body=MediaFileUpload(path, chunksize=1024 * 1024 * 5, resumable=True),
        )
        response = None
        while response is None:
            _, response = request.next_chunk()
    except Exception as error:
        _fail_upload(asset, error)
    video_id, _upload_status = _accepted_upload(response, asset)
    return _confirm_upload_status(youtube, video_id, asset)


def upload_tutorial_video(youtube, rendered, tutorial, is_test, broll_credits=""):
    """以共用主片／Shorts 上傳生命週期發布教學，保留教學專屬 metadata 與播放清單。"""
    ep_id = tutorial.get("ep_id", "EP")
    title = f"{presentation.tutorial_badge(ep_id)}｜{tutorial.get('title', '系統教學')}"
    credits = str(broll_credits or rendered.get("broll_credits") or "").strip()
    description = with_reporting_disclaimer(
        f"{REPORTING_POSITIONING}\n\n"
        f"{presentation.tutorial_badge(ep_id)}\n"
        f"{tutorial.get('lesson_title') or tutorial.get('title')}\n\n"
        "本集圖表是教學結構示意，不是即時持倉普查，也不構成投資建議。\n"
        "模擬定期定額不是真實成交。加密貨幣波動劇烈，請自行研究。\n\n"
        "⏱️ 章節\n" + "\n".join(rendered.get("chapters") or [])
        + (("\n\n" + credits) if credits else "")
    )
    short_title = f"{ep_id} 精華｜{tutorial.get('title', '系統教學')} #Shorts"
    short_description = build_funnel_short_description(
        "{main_video_url}",
        "結構示意，不構成投資建議。"
        + (("\n\n" + credits) if credits else "")
        + "\n#Shorts #幣看深潛 #比特幣",
    )
    short_path = rendered.get("short_path")
    if short_path and not os.path.isfile(short_path):
        short_path = None

    if is_test or youtube is None:
        _write_metadata("教學長片", title, description, "w")
        print(f"[TEST_MODE] 教學長片不上傳：{rendered['output_path']}")
        print(f"[TEST_MODE] 精華 Shorts 不上傳：{rendered.get('short_path')}")
        print(title)
        print(description)
        return "TEST_TUTORIAL_VIDEO_ID"

    result = upload_episode_outputs(
        youtube,
        main_video_path=rendered["output_path"],
        thumb_path=rendered.get("thumb_path"),
        main_title=title,
        main_description=description,
        tags=["幣看深潛", "比特幣", "UTXO", "系統教學", ep_id],
        show_dca=False,
        cur_p=0,
        btc_pct=0.0,
        fng_num=0,
        is_test=False,
        short_video_path=short_path,
        short_title=short_title,
        short_description=short_description,
        short_tags=["Shorts", "幣看深潛"],
        short_asset="教學 Shorts",
        short_upload_asset="教學Shorts",
        privacy_status="unlisted",
        publish_engagement=False,
        add_to_playlist=True,
        main_asset="教學長片",
        main_thumbnail_asset="教學縮圖",
        playlist_title=PLAYLIST_EVERGREEN,
        create_playlist_if_missing=True,
        playlist_asset="教學播放清單",
        playlist_after_shorts=True,
    )
    if is_test or youtube is None:
        return "TEST_TUTORIAL_VIDEO_ID"
    return result["main_video_id"]
