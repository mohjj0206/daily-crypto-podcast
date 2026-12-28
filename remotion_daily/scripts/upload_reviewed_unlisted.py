#!/usr/bin/env python3
"""Upload a *reviewed* Remotion Daily/Weekly cut + funnel Shorts, unlisted only.

Safety contract (fail-closed):
  * Dry-run by default; --execute requires --manual-review-completed
    (whole cut watched/listened + per-scene evidence) and YT_* env.
  * privacyStatus hard-coded "unlisted" for both videos; no flag/env can
    change it. Public release is a separate human decision (Mo 2026-12-24:
    Daily/Weekly unlisted first, publish only with his agreement).
  * Main first, then Shorts whose description line 1 is the main link.
  * Optional thumbnail set on the main video; result JSON written out.
"""
import argparse, json, os, sys
from pathlib import Path

PRIVACY_STATUS = "unlisted"
REQUIRED_ENV = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
TOKEN_URI = "https://oauth2.googleapis.com/token"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--main-video", required=True)
    ap.add_argument("--shorts-video", default="")
    ap.add_argument("--thumbnail", default="")
    ap.add_argument("--title", required=True)
    ap.add_argument("--description", required=True)
    ap.add_argument("--shorts-title", default="")
    ap.add_argument("--tags", default="比特幣,加密貨幣,幣圈報報")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--manual-review-completed", action="store_true",
                    help="whole cut watched/listened, per-scene evidence done")
    ap.add_argument("--out", default="upload_result.json")
    args = ap.parse_args()

    errors = []
    main_video = Path(args.main_video)
    if not main_video.is_file() or main_video.stat().st_size == 0:
        errors.append(f"main video missing/empty: {main_video}")
    if args.shorts_video and not Path(args.shorts_video).is_file():
        errors.append(f"shorts video missing: {args.shorts_video}")
    if args.thumbnail and not Path(args.thumbnail).is_file():
        errors.append(f"thumbnail missing: {args.thumbnail}")
    if not args.title.strip() or len(args.title) > 100:
        errors.append("title empty or >100 chars")
    if "EP" in args.title:
        errors.append("title must not carry EP numbering")
    if errors:
        for e in errors:
            print(f"GATE FAIL {e}", file=sys.stderr)
        return 1

    print(f"upload plan: main={main_video} ({main_video.stat().st_size} bytes) "
          f"shorts={args.shorts_video or '-'} thumbnail={args.thumbnail or '-'} "
          f"privacy={PRIVACY_STATUS} title={args.title!r}")
    if not args.execute:
        print("dry-run only: nothing uploaded.")
        return 0
    if not args.manual_review_completed:
        print("GATE FAIL --manual-review-completed required: strict review "
              "of the whole cut must precede upload.", file=sys.stderr)
        return 1
    missing = [n for n in REQUIRED_ENV if not os.environ.get(n, "").strip()]
    if missing:
        print(f"GATE FAIL missing env: {', '.join(missing)}", file=sys.stderr)
        return 1
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        print("GATE FAIL google-api-python-client not installed; "
              "pip install -r requirements-youtube.txt", file=sys.stderr)
        return 1

    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
                        token_uri=TOKEN_URI,
                        client_id=os.environ["YT_CLIENT_ID"].strip(),
                        client_secret=os.environ["YT_CLIENT_SECRET"].strip())
    youtube = build("youtube", "v3", credentials=creds)
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    def upload(path, title, description):
        body = {"snippet": {"title": title, "description": description,
                            "tags": tags, "categoryId": "27"},
                "status": {"privacyStatus": PRIVACY_STATUS,
                           "selfDeclaredMadeForKids": False}}
        media = MediaFileUpload(str(path), chunksize=8 * 1024 * 1024,
                                resumable=True)
        req = youtube.videos().insert(part="snippet,status", body=body,
                                      media_body=media)
        resp = None
        while resp is None:
            status, resp = req.next_chunk()
            if status:
                print(f"  {path}: {int(status.progress() * 100)}%")
        return resp["id"]

    main_id = upload(main_video, args.title.strip(), args.description)
    main_url = f"https://youtu.be/{main_id}"
    print(f"OK main unlisted: {main_url}")
    result = {"main_video_id": main_id, "main_url": main_url,
              "privacy": PRIVACY_STATUS, "title": args.title.strip()}
    if args.thumbnail:
        youtube.thumbnails().set(
            videoId=main_id,
            media_body=MediaFileUpload(args.thumbnail)).execute()
        print("OK thumbnail set")
        result["thumbnail_set"] = True
    if args.shorts_video:
        shorts_title = (args.shorts_title or args.title).strip()[:100]
        shorts_desc = f"{main_url}\n完整版在主片，點連結看完整晨報。\n#Shorts #比特幣 #幣圈報報"
        shorts_id = upload(Path(args.shorts_video), shorts_title, shorts_desc)
        print(f"OK shorts unlisted: https://youtu.be/{shorts_id}")
        result["shorts_video_id"] = shorts_id
        result["shorts_url"] = f"https://youtu.be/{shorts_id}"
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(f"result -> {args.out}: {json.dumps(result, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
