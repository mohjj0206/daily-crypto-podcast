"""Sync episode research materials into a user's Gemini Notebook (NotebookLM).

This integration only uses the public-preview Notebook API for notebook source
management. It does not pretend the API can ask questions or generate Audio
Overviews; editorial research and question-answering remain in NotebookLM UI.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_ROOT = "https://notebook.googleapis.com/v1"
TOKEN_URL = "https://oauth2.googleapis.com/token"
URL_PATTERN = re.compile(r"https?://[^\s<>\])}，。；;]+", re.IGNORECASE)
MAX_URL_SOURCES = 25
MAX_TEXT_BYTES = 900_000


class NotebookApiError(RuntimeError):
    """A sanitized Notebook API error."""


def _request(url, method="GET", headers=None, body=None, timeout=45):
    request = urllib.request.Request(
        url, data=body, headers=headers or {}, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:1200]
        # Never include authorization headers or token values in diagnostics.
        raise NotebookApiError(
            f"HTTP {error.code} from Google API: {detail}"
        ) from None
    except urllib.error.URLError as error:
        raise NotebookApiError(f"Google API connection failed: {error.reason}") from None


def refresh_access_token(client_id, client_secret, refresh_token):
    form = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }).encode("utf-8")
    payload = _request(
        TOKEN_URL,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=form,
    )
    token = payload.get("access_token")
    if not token:
        raise NotebookApiError("Google OAuth did not return an access token.")
    return token


class NotebookClient:
    def __init__(self, notebook_name, access_token, quota_project):
        notebook_name = notebook_name.strip()
        if not notebook_name.startswith("notebooks/"):
            notebook_name = "notebooks/" + notebook_name
        self.notebook_name = notebook_name
        self.headers = {
            "Authorization": "Bearer " + access_token,
            "Content-Type": "application/json",
            "x-goog-user-project": quota_project,
        }

    def _api(self, path, method="GET", payload=None):
        body = None if payload is None else json.dumps(
            payload, ensure_ascii=False
        ).encode("utf-8")
        return _request(
            API_ROOT + path,
            method=method,
            headers=self.headers,
            body=body,
        )

    def list_sources(self):
        sources = []
        page_token = None
        while True:
            query = {"pageSize": "100"}
            if page_token:
                query["pageToken"] = page_token
            result = self._api(
                "/" + self.notebook_name + "/sources?"
                + urllib.parse.urlencode(query)
            )
            sources.extend(result.get("sources", []))
            page_token = result.get("nextPageToken")
            if not page_token:
                return sources

    def create_url_source(self, url, display_name):
        return self._api(
            "/" + self.notebook_name + "/sources",
            method="POST",
            payload={
                "display_name": display_name[:500],
                "web_content": {"url": url},
            },
        )

    def create_text_source(self, content, display_name):
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_TEXT_BYTES:
            raise NotebookApiError(
                f"Research packet is too large ({len(encoded)} bytes); "
                f"limit is {MAX_TEXT_BYTES} bytes."
            )
        return self._api(
            "/" + self.notebook_name + "/sources",
            method="POST",
            payload={
                "display_name": display_name[:500],
                "mime_type": "text/markdown",
                "text_content": {"content": content},
            },
        )


def _load_episode(pipeline, root):
    if pipeline in ("daily", "special_topic"):
        path = root / "CHATGPT.TXT"
        text = path.read_text(encoding="utf-8-sig")
        title_match = re.search(r"^主題[：:]\s*(.+)$", text, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else path.stem
        return title, text, path
    path = root / "CHATGPT_MINI_STORY.json"
    raw = path.read_text(encoding="utf-8-sig")
    payload = json.loads(raw)
    story = payload.get("story", payload)
    title = (
        story.get("topic_title")
        or story.get("yt_title")
        or "Mini Story 研究資料"
    )
    return str(title), raw, path


def extract_urls(text, additional_urls=""):
    found = []
    seen = set()
    for candidate in URL_PATTERN.findall((text or "") + "\n" + (additional_urls or "")):
        url = candidate.rstrip(".,:!?\'\"")
        if url not in seen:
            seen.add(url)
            found.append(url)
    return found[:MAX_URL_SOURCES]


def build_research_packet(pipeline, title, source_text, source_urls):
    digest = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    lines = [
        "# 幣看深潛｜NotebookLM 研究資料包",
        "",
        f"- 節目類型：{pipeline}",
        f"- 主題：{title}",
        f"- 原始稿件 SHA-256：{digest}",
        "",
        "## 研究使用規則",
        "- 將可驗證事實、作者觀點、推論與未證實消息分開。",
        "- 數字必須附資料日期、統計口徑與原始來源。",
        "- 不同來源有衝突時，保留差異，不自行拼成單一結論。",
        "- 不得把相關性寫成因果，也不得把地址餘額變化直接等同市場淨買入。",
        "- 重要結論需回到原始公告、監管文件、鏈上數據或研究報告核對。",
        "",
        "## 本集參考網址",
    ]
    lines.extend(f"- {url}" for url in source_urls)
    lines.extend(["", "## 原始節目研究稿", "", source_text])
    packet = "\n".join(lines)
    if len(packet.encode("utf-8")) > MAX_TEXT_BYTES:
        packet = packet.encode("utf-8")[:MAX_TEXT_BYTES].decode(
            "utf-8", errors="ignore"
        )
        packet += "\n\n[資料包因 Notebook API 文字來源大小限制而截斷]"
    return packet, digest



def build_notebooklm_research_prompt(pipeline, title, source_urls):
    """Create a copy-ready, source-grounded NotebookLM research prompt."""
    programme = {
        "daily": "Daily 每日市場分析",
        "mini_story": "Mini Story 深度故事",
        "special_topic": "Special Topic 專題研究",
    }.get(pipeline, pipeline)
    source_lines = "\\n".join(f"- {url}" for url in source_urls) or "- 請以本筆記本已匯入來源為準"
    return "\\n".join([
        "你是《幣看深潛》的嚴謹研究編輯。請只根據本筆記本已提供的來源進行研究，不要使用來源以外的記憶補足事實。",
        f"節目類型：{programme}",
        f"本集主題：{title}",
        "本集來源網址：", source_lines,
        "", "請輸出繁體中文研究報告，依序包含：",
        "1. 一段不超過 150 字的核心結論。",
        "2. 事件時間線：日期、事件、來源；日期不明請明確標示。",
        "3. 已證實事實表：主張、數字/單位/統計期間、來源名稱與可定位的引用。",
        "4. 各來源一致處與矛盾處；不可把矛盾來源拼成單一結論。",
        "5. 重要反方觀點、限制、尚未證實的消息與資料缺口。",
        "6. 對比特幣/加密市場可能影響的分析，將事實、推論、情境分開，不作價格保證。",
        "7. 可供兩位主持人討論的 3 個追問，以及 2 個容易被忽略的觀點。",
        "8. 口播可用素材：精確數字、比喻、案例；每項附來源依據。",
        "9. 來源清單與可信度限制。",
        "", "嚴格規則：每個關鍵數字、日期、政策或結論都要附來源；找不到依據就寫「來源未能證實」。",
        "不得把相關性寫成因果，不得把未實現規劃寫成已落地，不得把社群傳言寫成事實。",
        "若來源不足，請明確說明不足之處，不要自行補造。不要提供投資指令。",
        "最後請列出最值得加入正式腳本的 5 條素材，並標記為【事實】、【分析】或【待查證】。",
    ])

def sync_research(pipeline, notebook_name, additional_urls="", root=None):
    root = Path(root or Path(__file__).resolve().parents[1])
    client_id = os.environ.get("NOTEBOOKLM_CLIENT_ID", "").strip()
    client_secret = os.environ.get("NOTEBOOKLM_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("NOTEBOOKLM_REFRESH_TOKEN", "").strip()
    quota_project = os.environ.get("NOTEBOOKLM_PROJECT_ID", "").strip()
    if not all((client_id, client_secret, refresh_token, quota_project)):
        raise NotebookApiError(
            "Missing GitHub secrets: NOTEBOOKLM_CLIENT_ID, "
            "NOTEBOOKLM_CLIENT_SECRET, NOTEBOOKLM_REFRESH_TOKEN, "
            "NOTEBOOKLM_PROJECT_ID."
        )
    access_token = refresh_access_token(client_id, client_secret, refresh_token)
    client = NotebookClient(notebook_name, access_token, quota_project)
    title, source_text, source_path = _load_episode(pipeline, root)
    urls = extract_urls(source_text, additional_urls)
    existing = client.list_sources()
    existing_urls = {
        str(item.get("originalUrl", "")).rstrip("/")
        for item in existing if item.get("originalUrl")
    }
    existing_names = {
        str(item.get("displayName", ""))
        for item in existing if item.get("displayName")
    }

    packet, digest = build_research_packet(pipeline, title, source_text, urls)
    research_prompt = build_notebooklm_research_prompt(pipeline, title, urls)
    packet_name = f"幣看深潛｜{pipeline}｜{title[:80]}｜{digest[:12]}"
    report = {
        "pipeline": pipeline,
        "topic_title": title,
        "source_file": str(source_path.name),
        "notebook": client.notebook_name,
        "discovered_urls": len(urls),
        "added_urls": [],
        "skipped_urls": [],
        "failed_urls": [],
        "packet_added": False,
        "packet_skipped": False,
        "source_states": [],
        "research_prompt": research_prompt,
    }

    if packet_name in existing_names:
        report["packet_skipped"] = True
    else:
        try:
            created = client.create_text_source(packet, packet_name)
            report["packet_added"] = True
            report["source_states"].append({
                "display_name": packet_name,
                "state": created.get("state", "PROCESSING"),
                "name": created.get("name", ""),
            })
        except NotebookApiError as error:
            report["failed_urls"].append({
                "url": "[episode research packet]",
                "error": str(error),
            })

    for index, url in enumerate(urls, start=1):
        if url.rstrip("/") in existing_urls:
            report["skipped_urls"].append(url)
            continue
        try:
            created = client.create_url_source(
                url, f"{pipeline}｜{title[:70]}｜來源 {index}"
            )
            report["added_urls"].append(url)
            report["source_states"].append({
                "display_name": created.get("displayName", ""),
                "state": created.get("state", "PROCESSING"),
                "name": created.get("name", ""),
                "url": url,
            })
        except NotebookApiError as error:
            report["failed_urls"].append({"url": url, "error": str(error)})

    return report


def main():
    parser = argparse.ArgumentParser(
        description="Sync Daily/Mini Story research material to Gemini Notebook."
    )
    parser.add_argument(
        "--pipeline", choices=("daily", "mini_story", "special_topic"),
        required=True
    )
    parser.add_argument("--notebook", default=os.environ.get("NOTEBOOKLM_NOTEBOOK_ID", ""))
    parser.add_argument("--urls-file", default="")
    parser.add_argument("--report", default="notebooklm_sync_report.json")
    args = parser.parse_args()
    if not args.notebook.strip():
        parser.error("--notebook or NOTEBOOKLM_NOTEBOOK_ID is required")
    additional_urls = ""
    if args.urls_file:
        additional_urls = Path(args.urls_file).read_text(encoding="utf-8")
    try:
        report = sync_research(args.pipeline, args.notebook, additional_urls)
    except (NotebookApiError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"NotebookLM sync failed: {error}", file=sys.stderr)
        return 1
    Path(args.report).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["failed_urls"]:
        print(
            f"NotebookLM sync completed with {len(report['failed_urls'])} "
            "source failures.", file=sys.stderr
        )
        return 1
    print(
        f"NotebookLM sync complete: {len(report['added_urls'])} URL sources "
        f"added; {len(report['skipped_urls'])} existing; "
        f"episode packet added={report['packet_added']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
