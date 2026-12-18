#!/usr/bin/env python3
"""素材庫持久儲存：GitHub Releases vault（Mo 2026-12-18）。

Actions cache 7 天未用自動清除、10GB 上限，不適合當長期倉庫。
加密素材庫改存 Release tag `media-library-vault` 的資產檔
library.tar.gz.enc + .hmac（不隨時間消失、可重複下載累積），
cache 只當加速。用法：
  python scripts/media_library_vault.py download --dir .asset-library-cache
  python scripts/media_library_vault.py upload --dir .asset-library-cache
需 GITHUB_TOKEN（contents:write）與 GITHUB_REPOSITORY。
"""
import argparse, json, os, sys, urllib.request

TAG = "media-library-vault"
FILES = ["library.tar.gz.enc", "library.tar.gz.enc.hmac"]

def _api(method, url, data=None, ctype="application/json"):
    req = urllib.request.Request(url, method=method, data=data, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "Accept": "application/vnd.github+json", "Content-Type": ctype,
        "User-Agent": "daily-crypto-podcast-vault"})
    with urllib.request.urlopen(req, timeout=120) as r:
        body = r.read()
        return json.loads(body) if body and ctype == "application/json" else body

def _repo():
    return os.environ.get("GITHUB_REPOSITORY", "mohjj0206/daily-crypto-podcast")

def _release(create=False):
    try:
        return _api("GET", f"https://api.github.com/repos/{_repo()}/releases/tags/{TAG}")
    except Exception:
        if not create:
            return None
        return _api("POST", f"https://api.github.com/repos/{_repo()}/releases",
                    json.dumps({"tag_name": TAG, "name": "Media Library Vault",
                                "body": "加密素材庫持久儲存（勿刪）", "prerelease": True}).encode())

def download(directory):
    rel = _release()
    if not rel:
        print("vault release 不存在，跳過（首次將由 upload 建立）"); return 0
    os.makedirs(directory, exist_ok=True)
    assets = {a["name"]: a for a in rel.get("assets") or []}
    for name in FILES:
        if name not in assets:
            print(f"vault 缺 {name}"); return 1
        req = urllib.request.Request(assets[name]["url"], headers={
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Accept": "application/octet-stream", "User-Agent": "daily-crypto-podcast-vault"})
        with urllib.request.urlopen(req, timeout=300) as r, \
                open(os.path.join(directory, name), "wb") as f:
            f.write(r.read())
        print(f"vault 下載 {name} 完成")
    return 0

def upload(directory):
    rel = _release(create=True)
    assets = {a["name"]: a for a in rel.get("assets") or []}
    for name in FILES:
        path = os.path.join(directory, name)
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            print(f"::error::vault 上傳缺檔 {path}"); return 1
        if name in assets:  # 同名先刪再傳（Release 資產不可覆寫）
            _api("DELETE", assets[name]["url"])
        data = open(path, "rb").read()
        url = rel["upload_url"].split("{")[0] + f"?name={name}"
        _api("POST", url, data, "application/octet-stream")
        print(f"vault 上傳 {name}（{len(data)} bytes）完成")
    return 0

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("action", choices=["download", "upload"])
    p.add_argument("--dir", default=".asset-library-cache"); a = p.parse_args()
    sys.exit(download(a.dir) if a.action == "download" else upload(a.dir))
