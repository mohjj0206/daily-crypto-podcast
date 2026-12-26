#!/usr/bin/env python3
"""Upload a finished Daily cut to YouTube as *unlisted* -- and only unlisted.

Safety contract (fail-closed, in this order):
  * Default is dry-run: print the upload plan, touch no network, need no
    credentials. Nothing is uploaded without an explicit ``--execute``.
  * ``test_mode`` defaults to true (env ``TEST_MODE``, or
    ``--test-mode``/``--no-test-mode``). While true, ``--execute`` is
    refused outright. Note this is stricter than the legacy pipeline,
    where TEST_MODE defaults to false.
  * ``--execute`` additionally requires YT_CLIENT_ID, YT_CLIENT_SECRET and
    YT_REFRESH_TOKEN in the environment (same secret names as
    publish_youtube.yml). Missing names are listed; values are never
    printed.
  * ``privacyStatus`` is hard-coded to "unlisted" in this file. No flag,
    env var (YT_PRIVACY_STATUS is deliberately not read) or metadata field
    can change it; metadata asking for another privacy level refuses the
    execute. Publishing public stays a separate human decision
    (Daily rule since 2026-12-24: unlisted first, Mo agrees, then public).

The google-api-python-client import happens only on the execute path, so
dry-run works anywhere. Install with requirements-youtube.txt at repo root.
"""
import argparse, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIVACY_STATUS = "unlisted"  # hard-coded; do not parameterise
REQUIRED_ENV = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
TOKEN_URI = "https://oauth2.googleapis.com/token"


def env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def load_metadata(args) -> dict:
    meta = {}
    if args.metadata:
        meta = json.loads(Path(args.metadata).read_text(encoding="utf-8"))
        if isinstance(meta.get("snippet"), dict):  # accept API-shaped JSON
            merged = dict(meta["snippet"])
            merged.update({k: v for k, v in meta.items() if k != "snippet"})
            meta = merged
    if args.title:
        meta["title"] = args.title
    if args.description:
        meta["description"] = args.description
    return meta


def requested_privacy(meta: dict) -> str:
    status = meta.get("status") if isinstance(meta.get("status"), dict) else {}
    return str(meta.get("privacyStatus") or status.get("privacyStatus") or "")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video")
    ap.add_argument("--metadata", help='JSON {"title","description","tags"?,"categoryId"?}')
    ap.add_argument("--title")
    ap.add_argument("--description")
    ap.add_argument("--execute", action="store_true",
                    help="actually upload (default: dry-run plan only)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--test-mode", dest="test_mode", action="store_true",
                      default=None, help="force test mode (refuses --execute)")
    mode.add_argument("--no-test-mode", dest="test_mode", action="store_false",
                      help="leave test mode (still needs --execute + env)")
    args = ap.parse_args()

    test_mode = env_flag("TEST_MODE", default=True) \
        if args.test_mode is None else args.test_mode
    video = Path(args.video)
    meta = load_metadata(args)
    title = str(meta.get("title", "")).strip()
    description = str(meta.get("description", ""))
    tags = meta.get("tags") or []
    category_id = str(meta.get("categoryId") or "27")  # 27 = Education
    privacy_ask = requested_privacy(meta)

    errors = []
    if not video.is_file() or video.stat().st_size == 0:
        errors.append(f"video file missing or empty: {video}")
    if not title:
        errors.append("title is empty (pass --metadata or --title)")
    if len(title) > 100:
        errors.append(f"title is {len(title)} chars, YouTube limit is 100")
    if errors:
        for e in errors:
            print(f"GATE FAIL {e}", file=sys.stderr)
        return 1

    print("upload plan:")
    print(f"  video:         {video} ({video.stat().st_size} bytes)")
    print(f"  title:         {title}")
    print(f"  description:   {len(description)} chars")
    print(f"  tags:          {tags}")
    print(f"  categoryId:    {category_id}")
    print(f"  privacyStatus: {PRIVACY_STATUS} (hard-coded)")
    print(f"  test_mode:     {str(test_mode).lower()}")
    if privacy_ask and privacy_ask != PRIVACY_STATUS:
        print(f"  WARN metadata asks privacyStatus={privacy_ask!r}; "
              f"ignored, always {PRIVACY_STATUS!r}")

    if not args.execute:
        print("dry-run only: nothing uploaded. "
              "Re-run with --execute --no-test-mode and YT_* env set to upload.")
        return 0
    if test_mode:
        print("GATE FAIL test_mode is true; refusing --execute. "
              "Set TEST_MODE=false or pass --no-test-mode to leave test mode.",
              file=sys.stderr)
        return 1
    if privacy_ask and privacy_ask != PRIVACY_STATUS:
        print(f"GATE FAIL metadata asks privacyStatus={privacy_ask!r}; "
              "this script only ever uploads unlisted.", file=sys.stderr)
        return 1
    missing = [n for n in REQUIRED_ENV if not os.environ.get(n, "").strip()]
    if missing:
        print(f"GATE FAIL missing env: {', '.join(missing)} "
              "(values are never printed)", file=sys.stderr)
        return 1

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        print("GATE FAIL google-api-python-client not installed; "
              "pip install -r requirements-youtube.txt", file=sys.stderr)
        return 1

    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
        token_uri=TOKEN_URI,
        client_id=os.environ["YT_CLIENT_ID"].strip(),
        client_secret=os.environ["YT_CLIENT_SECRET"].strip(),
    )
    youtube = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {"title": title, "description": description,
                    "tags": tags, "categoryId": category_id},
        "status": {"privacyStatus": PRIVACY_STATUS,
                   "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(video), chunksize=8 * 1024 * 1024,
                            resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body,
                                      media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"  uploaded {int(status.progress() * 100)}%")
    video_id = response["id"]
    print(f"OK uploaded unlisted: https://youtu.be/{video_id} "
          f"(privacyStatus={PRIVACY_STATUS}; public release is a separate step)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
