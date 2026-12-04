#!/usr/bin/env python3
"""Publish one generated YouTube Community post. A single POST is attempted; never retry."""
import json
import os
import re
import sys
from pathlib import Path
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials

DRAFT_PATH = Path(os.getenv("COMMUNITY_POST_OUTPUT", "community_post_draft.json"))
REPORT_PATH = Path("community_post_publish_result.json")
HISTORY_PATH = Path(os.getenv("COMMUNITY_POST_HISTORY", "community_post_published_history.json"))
TOKEN_URI = "https://oauth2.googleapis.com/token"
POSTS_URL = "https://youtube.googleapis.com/youtube/v3/posts"
CHANNELS_URL = "https://youtube.googleapis.com/youtube/v3/channels"

def _http_error_details(error):
    """Preserve actionable YouTube API diagnostics without logging OAuth credentials."""
    response = getattr(error, "response", None)
    if response is None:
        return {}
    try:
        api_error = response.json()
    except Exception:
        api_error = str(getattr(response, "text", "") or "")[:2000]
    return {
        "http_status": getattr(response, "status_code", None),
        "api_error": api_error,
    }


def publish_once(draft, session, expected_channel_id):
    channel_response = session.get(CHANNELS_URL, params={"part": "id", "mine": "true"}, timeout=20)
    channel_response.raise_for_status()
    channels = channel_response.json().get("items") or []
    if not channels:
        raise RuntimeError("OAuth 帳號查不到 YouTube 頻道")
    channel_id = channels[0].get("id")
    if expected_channel_id and channel_id != expected_channel_id:
        raise RuntimeError(f"OAuth 頻道不符：目前 {channel_id}，預期 {expected_channel_id}；拒絕發布")
    text = str(draft.get("text") or "").strip()
    if not text:
        raise ValueError("草稿內容為空")
    if int(draft.get("character_count", 0)) > int(draft.get("limit", 500)):
        raise ValueError("草稿超過字數限制")
    response = session.post(
        POSTS_URL,
        params={"part": "snippet,id,status"},
        json={"snippet": {"channelId": channel_id, "textDisplay": text}},
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    post_id = result.get("id")
    if not post_id:
        raise RuntimeError(f"API 回應未包含 post id：{result}")
    return {"published": True, "channel_id": channel_id, "post_id": post_id, "text": text, "response": result}

def main():
    if os.getenv("CONFIRM_PUBLIC_PUBLISH", "").strip().lower() != "true":
        raise RuntimeError("安全中止：必須明確設定 CONFIRM_PUBLIC_PUBLISH=true 才能公開發布")
    if not DRAFT_PATH.is_file():
        raise FileNotFoundError(f"找不到草稿檔：{DRAFT_PATH}")
    draft = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
    digest = str(draft.get("source_hash") or "").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("草稿缺少有效 source_hash，拒絕發布")
    history = json.loads(HISTORY_PATH.read_text(encoding="utf-8")) if HISTORY_PATH.exists() else []
    if not isinstance(history, list):
        raise ValueError("社群貼文發布歷史檔格式錯誤，必須是 JSON array")
    if digest in history:
        raise ValueError("此文章已有成功發布紀錄，為避免重複發布而停止")

    required = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise RuntimeError("缺少 GitHub Secrets：" + ", ".join(missing))
    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
        token_uri=TOKEN_URI,
        client_id=os.environ["YT_CLIENT_ID"].strip(),
        client_secret=os.environ["YT_CLIENT_SECRET"].strip(),
        scopes=["https://www.googleapis.com/auth/youtube"],
    )
    creds.refresh(Request())
    session = AuthorizedSession(creds)
    try:
        result = publish_once(draft, session, os.getenv("EXPECTED_YOUTUBE_CHANNEL_ID", "").strip())
    except Exception as exc:
        report = {
            "published": False,
            "outcome": "FAILED_OR_UNKNOWN",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "note": "沒有自動重試 posts.insert；若錯誤發生於送出後，請先到 YouTube 頻道確認是否已出現貼文，再決定是否手動重試。",
            "draft": draft,
            **_http_error_details(exc),
        }
        REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise

    # The API has confirmed success. Persist this fact before any further reporting.
    result["history_recorded"] = False
    REPORT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        HISTORY_PATH.write_text(json.dumps((history + [digest])[-500:], indent=2) + "\n", encoding="utf-8")
        result["history_recorded"] = True
        REPORT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        print(f"WARNING: 貼文已成功發布，但無法保存去重歷史：{type(error).__name__}: {error}")
        print("請先確認 YouTube 貼文存在，再人工補登歷史；不可直接重跑發布。")

    print("YouTube 社群貼文已成功發布。")
    print("頻道 ID：" + result["channel_id"])
    print("貼文 ID：" + result["post_id"])
    print("貼文內容：\n" + result["text"])

if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(1)
