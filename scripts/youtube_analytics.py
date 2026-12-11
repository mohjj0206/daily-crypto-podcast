"""Read-only YouTube Analytics collector and audience-learning report."""
from __future__ import annotations
import json
import os
import re
import statistics
from datetime import date, datetime, timedelta, timezone

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
CORE_METRICS = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage"
CTR_METRICS = CORE_METRICS + ",impressions,impressionsClickThroughRate"

# 曝光門檻：小頻道單集曝光常低於 500；50 次曝光已足夠辨識明顯偏低的 CTR，
# 再低則樣本太小、CTR 幾乎是雜訊。兩處 CTR 判斷共用此常數，不得只改一處。
MIN_IMPRESSIONS_FOR_CTR = 50


def parse_iso_duration(value):
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", str(value or "").strip())
    if not match:
        return 0.0
    hours, minutes, seconds = match.groups()
    return float(hours or 0) * 3600 + float(minutes or 0) * 60 + float(seconds or 0)


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_ctr(value):
    result = _number(value, -1)
    if result < 0:
        return None
    return round(result * 100 if result <= 1 else result, 3)


def _format_for_duration(seconds):
    return "short" if float(seconds or 0) <= 60 else "long"


def build_audience_insights(videos):
    """Compare like-format videos; never compare Shorts CTR against long-form CTR."""
    groups, recommendations = {}, []
    for video in videos or []:
        groups.setdefault(video.get("format", "long"), []).append(video)
    benchmarks = {}
    for format_name, rows in groups.items():
        ctr_values = ([row["ctr_percent"] for row in rows
                       if row.get("ctr_percent") is not None and row.get("impressions", 0) >= MIN_IMPRESSIONS_FOR_CTR]
                      if format_name == "long" else [])
        retention_values = [row["average_view_percentage"] for row in rows
                            if row.get("average_view_percentage") is not None]
        benchmarks[format_name] = {
            "video_count": len(rows),
            "median_ctr_percent": round(statistics.median(ctr_values), 3) if ctr_values else None,
            "median_average_view_percentage": round(statistics.median(retention_values), 3) if retention_values else None,
        }
        benchmark = benchmarks[format_name]
        for row in rows:
            if (format_name == "long" and row.get("impressions", 0) >= MIN_IMPRESSIONS_FOR_CTR and row.get("ctr_percent") is not None
                    and benchmark["median_ctr_percent"] is not None
                    and row["ctr_percent"] < benchmark["median_ctr_percent"] * 0.75):
                recommendations.append({
                    "video_id": row["video_id"], "format": format_name, "signal": "low_ctr",
                    "priority": "high",
                    "action": "曝光量足以觀察，但點閱率低於同格式影片基準 25% 以上；優先檢查標題是否具體、縮圖是否清楚呈現單一衝突。",
                    "evidence": {"impressions": row.get("impressions"), "ctr_percent": row.get("ctr_percent"),
                                 "format_median_ctr_percent": benchmark["median_ctr_percent"]},
                })
            if (row.get("average_view_percentage") is not None
                    and benchmark["median_average_view_percentage"] is not None
                    and row["average_view_percentage"] < benchmark["median_average_view_percentage"] * 0.80):
                recommendations.append({
                    "video_id": row["video_id"], "format": format_name, "signal": "low_retention",
                    "priority": "high",
                    "action": "平均觀看百分比低於同格式影片基準 20% 以上；檢查前 30 秒鉤子、段落轉場、資訊密度及旁白畫面同步。",
                    "evidence": {"average_view_percentage": row.get("average_view_percentage"),
                                 "format_median_average_view_percentage": benchmark["median_average_view_percentage"]},
                })
    return {"format_benchmarks": benchmarks, "recommendations": recommendations}


def _rows_as_dicts(response):
    headers = [item.get("name") for item in response.get("columnHeaders", [])]
    return [dict(zip(headers, row)) for row in response.get("rows", [])]


def _retention_summary(analytics, video_id, start_date, end_date):
    response = analytics.reports().query(
        ids="channel==MINE", startDate=start_date, endDate=end_date,
        metrics="audienceWatchRatio,relativeRetentionPerformance",
        dimensions="elapsedVideoTimeRatio", filters="video==" + video_id,
        sort="elapsedVideoTimeRatio",
    ).execute()
    rows = _rows_as_dicts(response)
    if not rows:
        return {"status": "not_available", "points": []}
    points = [{"elapsed_ratio": _number(row.get("elapsedVideoTimeRatio")),
               "audience_watch_ratio": _number(row.get("audienceWatchRatio")),
               "relative_retention_performance": _number(row.get("relativeRetentionPerformance"))}
              for row in rows]
    nearest = lambda target: min(points, key=lambda item: abs(item["elapsed_ratio"] - target))
    return {"status": "available", "points": points,
            "start": nearest(0.0), "middle": nearest(0.5), "end": nearest(1.0)}


def collect_channel_analytics(youtube, analytics, *, start_date, end_date,
                              max_videos=50, retention_limit=12):
    channel_response = youtube.channels().list(part="contentDetails", mine=True, maxResults=1).execute()
    channels = channel_response.get("items") or []
    if not channels:
        raise RuntimeError("OAuth 帳號沒有可讀取的 YouTube 頻道")
    uploads = channels[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    if not uploads:
        raise RuntimeError("找不到頻道 uploads playlist")
    playlist = youtube.playlistItems().list(
        part="contentDetails", playlistId=uploads, maxResults=min(50, max(1, int(max_videos)))
    ).execute()
    video_ids = [item.get("contentDetails", {}).get("videoId")
                 for item in playlist.get("items", []) if item.get("contentDetails", {}).get("videoId")]
    if not video_ids:
        return {"videos": [], "format_benchmarks": {}, "recommendations": []}
    metadata_response = youtube.videos().list(
        part="snippet,contentDetails", id=",".join(video_ids), maxResults=50
    ).execute()
    metadata = {}
    for item in metadata_response.get("items", []):
        metadata[item["id"]] = {
            "title": item.get("snippet", {}).get("title", ""),
            "published_at": item.get("snippet", {}).get("publishedAt", ""),
            "duration_seconds": parse_iso_duration(item.get("contentDetails", {}).get("duration")),
            "description": item.get("snippet", {}).get("description", ""),
            "tags": item.get("snippet", {}).get("tags", []),
        }
    query_args = {"ids": "channel==MINE", "startDate": start_date, "endDate": end_date,
                  "dimensions": "video", "filters": "video==" + ",".join(video_ids), "sort": "-views"}
    try:
        metric_rows = _rows_as_dicts(analytics.reports().query(metrics=CTR_METRICS, **query_args).execute())
    except Exception:
        metric_rows = _rows_as_dicts(analytics.reports().query(metrics=CORE_METRICS, **query_args).execute())
    videos = []
    for row in metric_rows:
        video_id = str(row.get("video") or "")
        meta = metadata.get(video_id, {})
        duration = meta.get("duration_seconds", 0.0)
        short_signal = ("shorts" in str(meta.get("title", "")).lower()
                        or "#shorts" in str(meta.get("description", "")).lower()
                        or any(str(tag).lower() == "shorts" for tag in meta.get("tags", [])))
        video_format = "short" if duration <= 60 or short_signal else "long"
        videos.append({
            "video_id": video_id, "title": meta.get("title", ""),
            "published_at": meta.get("published_at", ""), "duration_seconds": duration,
            "format": video_format, "views": int(_number(row.get("views"))),
            "estimated_minutes_watched": round(_number(row.get("estimatedMinutesWatched")), 2),
            "average_view_duration_seconds": round(_number(row.get("averageViewDuration")), 2),
            "average_view_percentage": round(_number(row.get("averageViewPercentage")), 3),
            "impressions": int(_number(row.get("impressions"))),
            "ctr_percent": normalize_ctr(row.get("impressionsClickThroughRate")),
            "retention": {"status": "not_requested", "points": []},
        })
    targets = sorted(videos, key=lambda item: item.get("published_at", ""), reverse=True)[:max(0, int(retention_limit))]
    for item in targets:
        try:
            item["retention"] = _retention_summary(analytics, item["video_id"], start_date, end_date)
        except Exception as error:
            item["retention"] = {"status": "unavailable", "reason": type(error).__name__, "points": []}
    insights = build_audience_insights(videos)
    return {"videos": videos, "format_benchmarks": insights["format_benchmarks"],
            "recommendations": insights["recommendations"], "retention_curves_requested": len(targets)}


def _write_json(path, value):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp_path, path)


def generate_analytics_report(*, report_path=None, history_path=None, environ=None):
    env = environ if environ is not None else os.environ
    report_path = report_path or env.get("YOUTUBE_ANALYTICS_REPORT", "assets/youtube_analytics_report.json")
    history_path = history_path or env.get("YOUTUBE_ANALYTICS_HISTORY", "assets/youtube_analytics_history.json")
    token, client_id, client_secret = (str(env.get(key) or "").strip()
                                       for key in ("YT_ANALYTICS_REFRESH_TOKEN", "YT_CLIENT_ID", "YT_CLIENT_SECRET"))
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=27)
    report = {"schema_version": 1, "status": "not_configured",
              "generated_at_utc": datetime.now(timezone.utc).isoformat(),
              "period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
              "videos": [], "format_benchmarks": {}, "recommendations": [],
              "data_policy": "read_only; no uploads or metadata changes; no paid external AI service"}
    if not (token and client_id and client_secret):
        report["reason"] = "請設定 YT_ANALYTICS_REFRESH_TOKEN、YT_CLIENT_ID、YT_CLIENT_SECRET"
        _write_json(report_path, report)
        return report
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        credentials = Credentials(None, refresh_token=token, token_uri="https://oauth2.googleapis.com/token",
                                  client_id=client_id, client_secret=client_secret, scopes=SCOPES)
        youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)
        analytics = build("youtubeAnalytics", "v2", credentials=credentials, cache_discovery=False)
        report.update(collect_channel_analytics(youtube, analytics,
                      start_date=start.isoformat(), end_date=end.isoformat()))
        report["status"] = "ok"
    except Exception as error:
        report["status"], report["reason"] = "unavailable", type(error).__name__
    _write_json(report_path, report)
    if report["status"] == "ok":
        history = {}
        if os.path.isfile(history_path):
            try:
                with open(history_path, "r", encoding="utf-8") as handle:
                    history = json.load(handle)
            except (OSError, ValueError):
                history = {}
        runs = [row for row in history.get("runs", []) if isinstance(row, dict)]
        period_key = report["period"]["start_date"] + ":" + report["period"]["end_date"]
        runs = [row for row in runs if row.get("period_key") != period_key]
        runs.append({"period_key": period_key, "generated_at_utc": report["generated_at_utc"],
                     "video_count": len(report.get("videos") or []),
                     "format_benchmarks": report.get("format_benchmarks") or {},
                     "recommendation_count": len(report.get("recommendations") or [])})
        report["history"] = {"stored_period_count": min(52, len(runs))}
        _write_json(history_path, {"schema_version": 1, "runs": runs[-52:]})
        _write_json(report_path, report)
    return report


if __name__ == "__main__":
    result = generate_analytics_report()
    print("[YouTube Analytics] status=" + result["status"] +
          "｜videos=" + str(len(result.get("videos") or [])) +
          "｜recommendations=" + str(len(result.get("recommendations") or [])))
