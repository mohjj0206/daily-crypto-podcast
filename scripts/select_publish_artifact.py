#!/usr/bin/env python3
"""Resolve a selectable recent successful production artifact for YouTube publishing."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

WORKFLOWS = {
    "daily": ("render.yml", "podcast-preview-"),
    "story": ("minimal_story.yml", "minimal-story-preview-"),
    "tutorial": ("special_topic.yml", "tutorial-preview-"),
}


def api_json(url: str, token: str):
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "daily-crypto-podcast-publisher",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pipeline", choices=WORKFLOWS, required=True)
    parser.add_argument("--slot", type=int, choices=range(1, 11), required=True)
    parser.add_argument("--output", default=os.environ.get("GITHUB_OUTPUT", ""))
    args = parser.parse_args()

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("缺少 GH_TOKEN，無法讀取 GitHub Actions 影片清單。")

    workflow, prefix = WORKFLOWS[args.pipeline]
    base = f"https://api.github.com/repos/{args.repo}"
    runs_url = f"{base}/actions/workflows/{workflow}/runs?status=success&per_page=50"
    runs = api_json(runs_url, token).get("workflow_runs", [])
    candidates = []

    for run in runs:
        # 只列出 main 上成功完成的製片；PR/測試分支的素材不進發布清單。
        if run.get("head_branch") != "main" or run.get("conclusion") != "success":
            continue
        run_id = run.get("id")
        if not run_id:
            continue
        artifacts_url = f"{base}/actions/runs/{run_id}/artifacts?per_page=100"
        artifacts = api_json(artifacts_url, token).get("artifacts", [])
        matching = [
            item for item in artifacts
            if item.get("name", "").startswith(prefix)
            and not item.get("expired", False)
        ]
        for artifact in matching:
            candidates.append({
                "run_id": run_id,
                "run_number": run.get("run_number"),
                "created_at": run.get("created_at", ""),
                "workflow": workflow,
                "artifact_id": artifact.get("id"),
                "artifact_name": artifact.get("name"),
                "size_in_bytes": artifact.get("size_in_bytes", 0),
                "html_url": run.get("html_url", ""),
            })

        # GitHub returns runs newest-first; ten candidates are enough for the UI.
        if len(candidates) >= 10:
            break

    candidates.sort(key=lambda item: item["created_at"], reverse=True)
    if not candidates:
        raise SystemExit(
            f"找不到可發布的 {args.pipeline} 成功製片 Artifact。"
            "請確認該製片在 main 分支成功完成，且 Artifact 尚未過期。"
        )
    if args.slot > len(candidates):
        raise SystemExit(
            f"目前只有 {len(candidates)} 部可選影片，無法選擇第 {args.slot} 部。"
            "請改選較前面的順位。"
        )

    chosen = candidates[args.slot - 1]
    print(f"找到 {len(candidates)} 部可發布影片；依完成時間由新到舊排列：")
    for index, item in enumerate(candidates[:10], start=1):
        marker = " ← 本次選擇" if index == args.slot else ""
        print(
            f"{index}. Run #{item['run_number']} | {item['artifact_name']} | "
            f"{item['created_at']}{marker}"
        )
    print(
        f"選定：Run #{chosen['run_number']} ({chosen['run_id']}) / "
        f"{chosen['artifact_name']}"
    )

    if args.output:
        with open(args.output, "a", encoding="utf-8") as output:
            output.write(f"run_id={chosen['run_id']}\n")
            output.write(f"artifact_name={chosen['artifact_name']}\n")
            output.write(f"run_url={chosen['html_url']}\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        print(f"GitHub API 錯誤 ({exc.code}): {detail}", file=sys.stderr)
        raise SystemExit(1)
