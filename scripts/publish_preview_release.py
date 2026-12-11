"""Publish programme-specific GitHub Release previews through one shared lifecycle."""

import argparse
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from scripts.github_release_upload import upload_release_assets


_PREVIEW_PROFILES = {
    "daily": {
        "tag": "latest-preview-daily",
        "title": "每日晨報 Preview",
        "main": "daily_main.mp4",
        "assets": (
            "daily_main.mp4", "daily_short.mp4", "daily_thumb.jpg",
            "transcript.txt", "youtube_metadata.txt", "publish_bundle.json",
            "production_qa_report.json", "production_learning_report.json",
            "production_failure_report.json", "daily_broll_manifest.json",
            "daily_broll_audit.json", "daily_slide_layout_audit.jsonl",
        ),
        "aliases": (
            ("output.mp4", "daily_main.mp4"),
            ("short.mp4", "daily_short.mp4"),
            ("thumb.jpg", "daily_thumb.jpg"),
        ),
        "summary": "YouTube 發布時，Workflow 選擇 daily。",
    },
    "story": {
        "tag": "latest-preview-story",
        "title": "Mini Story Preview",
        "main": "story_main.mp4",
        "assets": (
            "story_main.mp4", "story_short.mp4", "story_thumb.jpg",
            "story_metadata.txt", "CHATGPT_MINI_STORY.json",
            "story_broll_manifest.json", "story_broll_audit.json",
            "story_visual_timeline.json", "story_editorial_audit.json",
            "story_subs.ass", "story_short_subs.ass", "publish_bundle.json",
            "production_qa_report.json", "production_learning_report.json",
            "production_failure_report.json", "story_scene_preflight.json",
        ),
        "aliases": (),
        "summary": "YouTube 發布時，Workflow 選擇 story。",
    },
    "tutorial": {
        "tag": "latest-preview-tutorial",
        "title": "常青教學 Preview",
        "main": "tutorial_main.mp4",
        "assets": (
            "tutorial_main.mp4", "tutorial_short.mp4", "thumb_tutorial.jpg",
            "tutorial_chart.png", "transcript.txt", "youtube_metadata.txt",
            "publish_bundle.json", "production_qa_report.json",
            "production_learning_report.json", "production_failure_report.json",
            "tutorial_broll_manifest.json", "topic_broll_manifest.json",
        ),
        "aliases": (),
        "summary": "YouTube 發布時，Workflow 選擇 tutorial。",
    },
}


def build_release_notes(pipeline, env=None):
    """Build preview Release notes for the current run.

    The notes always carry the current run id and commit, joined with real
    newlines (never the literal two characters ``\\n``). They are applied on
    every run, not only when the Release is first created, so the body never
    keeps pointing at an old run.
    """
    env = dict(os.environ if env is None else env)
    server_url = env.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
    repository = env.get("GITHUB_REPOSITORY", "")
    run_id = env.get("GITHUB_RUN_ID", "")
    commit_sha = env.get("GITHUB_SHA", "")
    generated = env.get("GITHUB_RUN_DATE") or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return "\n".join([
        f"Pipeline: {pipeline}",
        f"Run: {server_url}/{repository}/actions/runs/{run_id}",
        f"Commit: {commit_sha}",
        f"Generated: {generated} (UTC)",
    ])


def publish_preview_release(pipeline, *, root=".", env=None, runner=None, uploader=None):
    """Create/reuse a programme preview release and upload only existing artifacts."""
    if pipeline not in _PREVIEW_PROFILES:
        raise ValueError(f"Unsupported preview pipeline: {pipeline!r}")

    profile = _PREVIEW_PROFILES[pipeline]
    root = Path(root)
    env = dict(os.environ if env is None else env)
    runner = runner or subprocess.run

    for source_name, target_name in profile["aliases"]:
        source = root / source_name
        target = root / target_name
        if source.is_file() and not target.exists():
            shutil.copy2(source, target)

    assets = [
        str(root / filename)
        for filename in profile["assets"]
        if (root / filename).is_file()
    ]
    if not any(Path(asset).name == profile["main"] for asset in assets):
        print(f"[GitHub Release] 找不到必要主片 {profile['main']}，略過預覽發布。")
        return 0

    server_url = env.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
    repository = env.get("GITHUB_REPOSITORY", "")
    run_id = env.get("GITHUB_RUN_ID", "")
    commit_sha = env.get("GITHUB_SHA", "")
    notes = build_release_notes(pipeline, env)

    view = runner(
        ["gh", "release", "view", profile["tag"]],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    if view.returncode != 0:
        runner(
            [
                "gh", "release", "create", profile["tag"],
                "--target", commit_sha,
                "--title", profile["title"],
                "--notes", notes,
            ],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
    else:
        # The preview Release already exists: refresh its notes to this run.
        # Previously the notes were only written at creation, so the body
        # kept pointing at an old run id forever.
        edit = runner(
            [
                "gh", "release", "edit", profile["tag"],
                "--title", profile["title"],
                "--notes", notes,
            ],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
        if edit.returncode != 0:
            print(
                "::warning::[GitHub Release] 更新預覽 Release 備註失敗，"
                "資產仍會上傳；請檢查 gh release edit 輸出。"
            )

    if uploader is None:
        upload_status = upload_release_assets(profile["tag"], assets, runner=runner)
    else:
        upload_status = uploader(profile["tag"], assets)
    if upload_status:
        return int(upload_status)

    print(f"預覽 Release：{profile['tag']}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Publish a programme preview through the shared GitHub Release lifecycle."
    )
    parser.add_argument("pipeline", choices=tuple(_PREVIEW_PROFILES))
    args = parser.parse_args(argv)
    return publish_preview_release(args.pipeline)


if __name__ == "__main__":
    raise SystemExit(main())
