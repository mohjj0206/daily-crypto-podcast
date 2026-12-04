#!/usr/bin/env python3
"""唯讀檢查 YouTube Community Posts API 的 OAuth 與試行資格；絕不建立或發布貼文。"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube"
REPORT_PATH = Path(os.environ.get("COMMUNITY_POST_REPORT", "community_post_qualification.json"))


def _http_error_details(error: Exception) -> tuple[int | None, str]:
    status = getattr(getattr(error, "resp", None), "status", None)
    reason = "unknown"
    try:
        payload = json.loads(getattr(error, "content", b"{}").decode("utf-8"))
        errors = payload.get("error", {}).get("errors", [])
        reason = ", ".join(str(item.get("reason", "")) for item in errors if item.get("reason")) or str(payload.get("error", {}).get("message", "unknown"))
    except Exception:
        pass
    return status, reason[:240]


def run_check() -> dict:
    required = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    missing = [key for key in required if not os.environ.get(key, "").strip()]
    report = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "READ_ONLY",
        "publishing_attempted": False,
        "insert_called": False,
        "oauth": {"status": "NOT_CHECKED"},
        "channel": {"status": "NOT_CHECKED"},
        "scope": {"status": "NOT_CHECKED", "required": YOUTUBE_SCOPE},
        "posts_list": {"status": "NOT_CHECKED"},
        "overall": "INCOMPLETE",
        "next_step": "",
    }
    if missing:
        report["oauth"] = {"status": "MISSING_SECRETS", "missing_names": missing}
        report["overall"] = "BLOCKED"
        report["next_step"] = "在 GitHub Actions Secrets 設定缺少的 OAuth secrets；不要將其貼在程式碼或 Issue。"
        return report

    credentials = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"].strip(),
        client_secret=os.environ["YT_CLIENT_SECRET"].strip(),
        scopes=[YOUTUBE_SCOPE],
    )
    try:
        credentials.refresh(Request())
        report["oauth"] = {"status": "OK", "token_refreshed": True}
    except Exception as error:
        report["oauth"] = {"status": "FAILED", "error_type": type(error).__name__}
        report["overall"] = "BLOCKED"
        report["next_step"] = "OAuth refresh 失敗；檢查 refresh token 是否撤銷、過期或與 Client ID/Secret 不相符。請勿公開 token。"
        return report

    granted = list(credentials.granted_scopes or [])
    report["scope"] = {
        "status": "OK" if YOUTUBE_SCOPE in granted else "UNCERTAIN",
        "required": YOUTUBE_SCOPE,
        "granted": granted,
        "note": "若 Google 未在 refresh response 回傳 granted_scopes，請以原始 OAuth consent 設定及 Cloud Console 為準。",
    }

    youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)
    try:
        response = youtube.channels().list(part="id,snippet", mine=True, maxResults=1).execute()
        items = response.get("items") or []
        if not items:
            report["channel"] = {"status": "NOT_FOUND"}
            report["overall"] = "BLOCKED"
            report["next_step"] = "目前 OAuth 帳號查不到可管理的 YouTube 頻道，請確認登入的 Google 帳號。"
            return report
        channel = items[0]
        snippet = channel.get("snippet") or {}
        channel_id = str(channel.get("id") or "")
        report["channel"] = {
            "status": "OK",
            "channel_id": channel_id,
            "channel_title": str(snippet.get("title") or ""),
        }
    except HttpError as error:
        status, reason = _http_error_details(error)
        report["channel"] = {"status": "FAILED", "http_status": status, "reason": reason}
        report["overall"] = "BLOCKED"
        report["next_step"] = "channels.list 讀取失敗；檢查 YouTube Data API v3 是否啟用及 OAuth 頻道授權。"
        return report

    # posts.list 是唯讀探測。成功僅代表此請求可讀取，不代表 posts.insert 或頻道發布資格已核准。
    try:
        youtube.posts().list(part="id,snippet", channelId=channel_id, maxResults=1).execute()
        report["posts_list"] = {
            "status": "READ_OK",
            "meaning": "唯讀端點可用；仍不能證明 posts.insert 寫入權限或頻道資格。",
        }
    except HttpError as error:
        status, reason = _http_error_details(error)
        report["posts_list"] = {
            "status": "NOT_CONFIRMED",
            "http_status": status,
            "reason": reason,
            "meaning": "可能是試行資格、API 啟用、scope 或頻道權限限制；唯讀失敗不能單獨判定確切原因。",
        }
    except (AttributeError, TypeError) as error:
        report["posts_list"] = {
            "status": "CLIENT_METHOD_UNAVAILABLE",
            "error_type": type(error).__name__,
            "meaning": "目前 Google API discovery client 未提供 posts.list；不代表頻道已核准或遭拒。",
        }

    report["overall"] = "OAUTH_AND_CHANNEL_OK"
    report["next_step"] = (
        "請到 Google Cloud Console 確認此 OAuth 所屬 Cloud Project 是否收到 YouTube Posts API 試行核准。"
        "本檢查絕不呼叫 posts.insert；只有取得官方核准後才進入發布功能開發。"
    )
    return report


def main() -> int:
    report = run_check()
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("=== YouTube 社群貼文 API 資格檢查（唯讀）===")
    print(f"整體狀態：{report['overall']}")
    print(f"OAuth：{report['oauth']['status']}")
    print(f"頻道：{report['channel']['status']}")
    if report["channel"].get("channel_title"):
        print(f"頻道名稱：{report['channel']['channel_title']}")
        print(f"頻道 ID：{report['channel']['channel_id']}")
    print(f"Scope：{report['scope']['status']}")
    print(f"posts.list：{report['posts_list']['status']}")
    print(f"是否嘗試發布：否")
    print(f"報告：{REPORT_PATH}")
    print(f"下一步：{report['next_step']}")
    return 0 if report["overall"] != "BLOCKED" else 1


if __name__ == "__main__":
    sys.exit(main())
