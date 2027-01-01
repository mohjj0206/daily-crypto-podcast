"""生產分支新鮮度閘門（2026-12-29 下午審計）。

根因事故：獨立 Shorts 沿用舊集分支當 build/upload 載體
（shorts/facestealer-2026-12-26-evening 落後 main 245 個 commit），
12-28 才合併的字幕逐字覆蓋閘門不在該分支，今日中午 Shorts
fadt9mQvYfQ 字幕覆蓋逐幕 0.22-0.55 仍公開。閘門寫在 main
不夠——執行載體落後 main 時，所有新閘門形同不存在。

規則：生產 build/upload 的 HEAD 落後 main 任何 commit 即擋
（公開路徑 fail-closed）；先把 main 合併進載體分支再跑。
本機開發（無 GITHUB_SHA）不擋、只 log，避免擋本地小樣。
"""
from __future__ import annotations

import json
import os
import urllib.request

REPO = "mohjj0206/daily-crypto-podcast"
MAX_BEHIND = 0


def freshness_reasons(compare_payload, max_behind: int = MAX_BEHIND):
    """純函式：吃 GitHub compare main...HEAD 回應，回擋下理由。"""
    if not isinstance(compare_payload, dict):
        return ["production_branch_stale:compare 回應不是物件，"
                "無法確認載體分支新鮮度，不得公開"]
    behind = compare_payload.get("behind_by")
    if not isinstance(behind, int):
        return ["production_branch_stale:compare 回應缺 behind_by，"
                "無法確認載體分支新鮮度，不得公開"]
    if behind > max_behind:
        return [f"production_branch_stale:生產載體 HEAD 落後 main "
                f"{behind} 個 commit（上限 {max_behind}）；舊分支沒有"
                "最新閘門，先合併 main 進載體分支再 build/upload"]
    return []


def _fetch_compare(repo: str, head_sha: str) -> dict:
    url = f"https://api.github.com/repos/{repo}/compare/main...{head_sha}"
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "daily-crypto-podcast-freshness-gate"}
    # 2027-01-01 下午審計：compare 未帶 token 吃未認證 rate limit，
    # 今日中午 Shorts 上傳被誤擋多次（載體分支已修、main 沒修）。
    # workflow 已傳 GITHUB_TOKEN；帶上走認證額度，查不到仍 fail-closed。
    _tok = (os.environ.get("GITHUB_TOKEN")
            or os.environ.get("GH_TOKEN") or "").strip()
    if _tok:
        headers["Authorization"] = f"Bearer {_tok}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def head_freshness_reasons(head_sha=None, repo: str = REPO,
                           fetch=None, max_behind: int = MAX_BEHIND):
    """回 (reasons, checked)。無 head_sha（本機）checked=False 不擋。"""
    head_sha = (head_sha or os.environ.get("GITHUB_SHA") or "").strip()
    if not head_sha:
        return [], False
    try:
        payload = (fetch or _fetch_compare)(repo, head_sha)
    except Exception as exc:  # 查不到就 fail-closed，不假裝新鮮
        return [f"production_branch_stale:compare 查詢失敗（{exc}），"
                "無法確認載體分支新鮮度，不得公開"], True
    return freshness_reasons(payload, max_behind), True
