"""Optional NotebookLM source sync and structured research assistance."""
import json
import os
import re
from pathlib import Path
from scripts.ai_provider import call_gemini
from scripts.notebooklm_sync import NotebookApiError, NotebookClient, build_research_packet, extract_urls, refresh_access_token
from scripts.notebooklm_query import ask_notebooklm_research

def _sync_notebook(pipeline, title, source_text, urls):
    """Sync this episode and return only its source IDs for grounded Q&A."""
    values = [os.getenv(k, "").strip() for k in (
        "NOTEBOOKLM_CLIENT_ID", "NOTEBOOKLM_CLIENT_SECRET",
        "NOTEBOOKLM_REFRESH_TOKEN", "NOTEBOOKLM_PROJECT_ID",
        "NOTEBOOKLM_NOTEBOOK_ID",
    )]
    if not all(values):
        return {"status": "skipped", "source_ids": [],
                "reason": "NotebookLM official API credentials/notebook ID not configured"}
    try:
        client_id, secret, refresh, project, notebook = values
        client = NotebookClient(
            notebook, refresh_access_token(client_id, secret, refresh), project
        )
        existing = client.list_sources()
        old_urls = {
            str(item.get("originalUrl") or "").rstrip("/")
            for item in existing if item.get("originalUrl")
        }
        old_names = {
            str(item.get("displayName") or "")
            for item in existing if item.get("displayName")
        }
        packet, digest = build_research_packet(pipeline, title, source_text, urls)
        packet_name = "幣看深潛｜自動製片｜{}｜{}｜{}".format(
            pipeline, title[:60], digest[:12]
        )
        source_ids = []

        def remember_source(item):
            resource_name = str(item.get("name") or "")
            source_id = resource_name.rsplit("/", 1)[-1] if resource_name else ""
            if source_id and source_id not in source_ids:
                source_ids.append(source_id)

        for item in existing:
            display_name = str(item.get("displayName") or "")
            original_url = str(item.get("originalUrl") or "").rstrip("/")
            if display_name == packet_name or original_url in {
                value.rstrip("/") for value in urls
            }:
                remember_source(item)

        packet_added = False
        if packet_name not in old_names:
            created = client.create_text_source(packet, packet_name)
            remember_source(created)
            packet_added = True

        added = skipped = 0
        failed = []
        for index, url in enumerate(urls[:25], 1):
            if url.rstrip("/") in old_urls:
                skipped += 1
                continue
            try:
                created = client.create_url_source(
                    url, "{}｜{}｜來源 {}".format(pipeline, title[:55], index)
                )
                remember_source(created)
                added += 1
            except NotebookApiError as error:
                failed.append({"url": url, "error": str(error)[:400]})

        # The official API may return PROCESSING immediately after upload.
        # Poll only this episode's sources for a bounded period; never block
        # video production indefinitely when Google's indexing is delayed.
        states = []
        deadline = __import__("time").monotonic() + max(0, int(os.getenv("NOTEBOOKLM_SOURCE_READY_TIMEOUT", "180")) )
        while source_ids:
            current = client.list_sources()
            by_id = {
                str(item.get("name") or "").rsplit("/", 1)[-1]: item
                for item in current
            }
            states = [
                {
                    "source_id": source_id,
                    "state": str(by_id.get(source_id, {}).get("state") or "UNKNOWN"),
                }
                for source_id in source_ids
            ]
            pending = [
                item for item in states
                if item["state"].upper() in ("PROCESSING", "PENDING", "QUEUED")
            ]
            if not pending or __import__("time").monotonic() >= deadline:
                break
            __import__("time").sleep(5)

        ready = bool(source_ids) and all(
            item["state"].upper() in ("ACTIVE", "READY", "COMPLETED")
            for item in states
        )
        return {
            "status": "success" if not failed else "partial",
            "notebook": client.notebook_name,
            "packet_added": packet_added,
            "added_urls": added,
            "skipped_urls": skipped,
            "failed_urls": failed,
            "source_count": len(urls),
            "source_ids": source_ids,
            "source_states": states,
            "sources_ready": ready,
        }
    except (NotebookApiError, OSError, ValueError) as error:
        return {
            "status": "unavailable",
            "source_ids": [],
            "reason": "{}: {}".format(type(error).__name__, error)[:700],
        }

def _daily_payload(mdata):
    data=mdata if isinstance(mdata,dict) else {}
    keep={}
    for key in ("cur_p","btc_pct","eth_pct","fng_num","fng_label","ma200d","btc_metrics",
                "btc_oversold_events","mvrv","stablecoin_metrics","derivatives","onchain","cdata"):
        if key in data: keep[key]=data[key]
    news=[]
    for raw in data.get("entries") or data.get("news") or []:
        item=raw[1] if isinstance(raw,(tuple,list)) and len(raw)==2 else raw
        if not isinstance(item,dict): continue
        news.append({k:str(item.get(src) or "")[:limit] for k,src,limit in (
            ("title","title",400),("source","source_name",120),("published","published",60),
            ("url","url",900),("summary","summary",700),("full_text","full_text",2500))})
        if len(news)>=12: break
    keep["news"]=news
    return keep

def _research_prompt(pipeline,title,source_text,urls,story=None):
    narration=[]
    if isinstance(story,dict):
        for section in ("opening","closing"):
            narration.extend(str(x.get("text") or "") for x in story.get(section,[]) if isinstance(x,dict))
        for slide in story.get("slides") or []:
            if isinstance(slide,dict):
                narration.extend(str(x.get("text") or "") for x in slide.get("dialogue") or [] if isinstance(x,dict))
    return """你是《幣看深潛》的嚴謹研究核對編輯。只依據本次輸入，不可用外部記憶補造事實。
節目：{pipeline}
主題：{title}
參考網址：
{urls}
研究原稿與當集數據：
{source}
既有口播（若有）：
{narration}
請輸出繁體中文 JSON，欄位 core_question、evidence_facts、analysis、claims_to_verify、
source_conflicts、editorial_recommendations、do_not_state_as_fact、overall_confidence、coverage_note。
evidence_facts 每筆含 claim/value/date_or_period/source/confidence；
analysis 每筆含 claim/reasoning/limitation；
claims_to_verify 每筆含 claim/why/verification_needed；
source_conflicts 每筆含 topic/difference/sources。
數字須附單位、日期/期間與口徑；引用只能使用輸入中存在的來源名稱或網址。
Daily：提出可強化腳本的研究角度與反方解釋。
Mini Story：只核對既有口播主張、數字、日期與因果，不可改寫或縮短原稿。
無依據欄位回傳空陣列；區分事實、分析、待查證；不得把相關性寫成因果。
""".format(pipeline=pipeline,title=title,urls="\n".join("- "+u for u in urls),
           source=source_text[:48000],narration="\n".join(narration)[:15000])

def run_research_assist(pipeline,title,source_text,story=None):
    urls=extract_urls(source_text)
    sync=_sync_notebook(pipeline,title,source_text,urls)
    report={"schema_version":2,"pipeline":pipeline,"topic_title":title,"source_url_count":len(urls),
            "source_urls":urls,"notebooklm_sync":sync,"research_provider":"none",
            "status":"degraded","research":{}}
    notebook_query = {"status": "skipped", "reason": "episode sources are not ready"}
    if sync.get("sources_ready") and os.getenv("NOTEBOOKLM_AUTH_JSON", "").strip():
        notebook_query = ask_notebooklm_research(
            os.getenv("NOTEBOOKLM_NOTEBOOK_ID", ""),
            _research_prompt(pipeline, title, source_text, urls, story),
            sync.get("source_ids") or [],
        )
    report["notebooklm_query"] = {
        key: value for key, value in notebook_query.items()
        if key not in ("answer", "research")
    }
    if notebook_query.get("answer"):
        report["notebooklm_attempt"] = {
            "status": notebook_query.get("status"),
            "answer": notebook_query.get("answer"),
            "references": notebook_query.get("references", []),
        }
    if notebook_query.get("status") == "success":
        report["research"] = notebook_query.get("research") or {}
        report["notebooklm_answer"] = notebook_query.get("answer", "")
        report["notebooklm_citations"] = notebook_query.get("references", [])
        report["research_provider"] = "notebooklm_py"
        report["status"] = "success"
    else:
        # Keep the existing provider as a resilient fallback. The report clearly
        # distinguishes Gemini fallback from an actual NotebookLM answer.
        try:
            raw = call_gemini(
                _research_prompt(pipeline, title, source_text, urls, story),
                max_output_tokens=6500, timeout=90, json_mode=True,
                models=["gemini-3.5-flash-lite"],
            )
            result = json.loads(raw or "{}")
            if not isinstance(result, dict):
                raise ValueError("研究報告不是 JSON object")
            report["research"] = result
            report["research_provider"] = "existing_ai_provider_fallback"
            report["status"] = "success"
            report["research_fallback_reason"] = notebook_query.get("reason", notebook_query.get("status"))
        except Exception as error:
            report["research_error"] = "{}: {}".format(type(error).__name__, error)[:900]
            report["research_fallback_reason"] = notebook_query.get("reason", notebook_query.get("status"))
            print("[Research Assist] NotebookLM/Gemini 研究核對未完成，影片流程繼續：" + report["research_error"])
    stem="daily" if pipeline=="daily" else "mini_story"
    Path(stem+"_research_assist.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    data=report["research"]
    lines=["# 幣看深潛｜{} 自動研究核對".format(pipeline),
           "- 狀態："+report["status"],"- NotebookLM 同步："+sync.get("status","unknown"),
           "- 主題："+title,"","## 核心問題",str(data.get("core_question") or "未能產生"),"","## 關鍵事實"]
    for x in data.get("evidence_facts") or []:
        lines.append("- {}｜{}｜{}｜{}".format(x.get("claim"),x.get("value"),x.get("date_or_period"),x.get("source")))
    lines.extend(["","## 待查證"])
    for x in data.get("claims_to_verify") or []: lines.append("- {}｜{}".format(x.get("claim"),x.get("why")))
    lines.extend(["","## 編輯建議"]); lines.extend("- "+str(x) for x in data.get("editorial_recommendations") or [])
    lines.extend(["","## 不應當成事實播報"]); lines.extend("- "+str(x) for x in data.get("do_not_state_as_fact") or [])
    notebook_attempt=report.get("notebooklm_attempt") or {}
    if notebook_attempt.get("answer"):
        lines.extend(["", "## NotebookLM 來源式回答",
                      "- 問答狀態："+str(notebook_attempt.get("status")),
                      str(notebook_attempt["answer"]), "", "### NotebookLM 來源引用"])
        for reference in notebook_attempt.get("references") or []:
            lines.append("- "+json.dumps(reference,ensure_ascii=False,default=str))
    lines.extend(["", "## 研究服務狀態",
                  "- NotebookLM 問答："+str(report.get("notebooklm_query",{}).get("status","unknown")),
                  "- 實際研究提供者："+str(report.get("research_provider","none"))])
    Path(stem+"_research_assist.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("[Research Assist] "+json.dumps({"pipeline":pipeline,"status":report["status"],
          "notebooklm_sync":sync.get("status"),"source_url_count":len(urls)},ensure_ascii=False))
    summary_path=os.getenv("GITHUB_STEP_SUMMARY","").strip()
    if summary_path:
        summary=["## 自動研究輔助｜{}".format(pipeline),
                 "- 研究核對：{}".format(report["status"]),
                 "- NotebookLM 來源同步：{}".format(sync.get("status","unknown")),
                 "- 參考網址：{} 筆".format(len(urls)),
                 "- 研究提供者：{}".format(report.get("research_provider","none"))]
        if sync.get("reason"): summary.append("- NotebookLM 狀態：{}".format(sync["reason"]))
        if report.get("research_error"): summary.append("- 研究錯誤：{}".format(report["research_error"]))
        summary.extend(["","研究報告已保存為本次 Workflow Artifact。"])
        with open(summary_path,"a",encoding="utf-8") as handle:
            handle.write("\n".join(summary)+"\n")
    return report

def run_daily_research_assist(mdata):
    payload=_daily_payload(mdata)
    return run_research_assist("daily","Daily｜當日市場與焦點新聞",json.dumps(payload,ensure_ascii=False,indent=2,default=str))

def run_mini_story_research_assist(material,story):
    """Sync Mini Story sources and deterministically audit narration traceability.

    Mini Story intentionally does not invoke Gemini/OpenRouter to rewrite its
    approved, SHA-256-bound script. This audit only flags numeric/date tokens
    in the narration that cannot be found in the source manuscript.
    """
    title=str((story or {}).get("topic_title") or (story or {}).get("yt_title") or "Mini Story 深度研究")
    source_text=str(material or "")
    urls=extract_urls(source_text)
    sync=_sync_notebook("mini_story",title,source_text,urls)
    narration=[]
    if isinstance(story,dict):
        for section in ("opening","closing"):
            narration.extend(str(x.get("text") or "") for x in story.get(section,[]) if isinstance(x,dict))
        for slide in story.get("slides") or []:
            if isinstance(slide,dict):
                narration.extend(str(x.get("text") or "") for x in slide.get("dialogue") or [] if isinstance(x,dict))
    spoken="\n".join(narration)
    token_pattern=re.compile(r"(?:20\d{2}[年./-]\d{1,2}(?:[月./-]\d{1,2}日?)?|\d[\d,]*(?:\.\d+)?(?:%|％|美元|美金|BTC|ETH|SOL|XRP|ADA|BNB|萬|億|千萬|百萬)?)")
    tokens=list(dict.fromkeys(token_pattern.findall(spoken)))
    normalized_source=re.sub(r"[,，\s]","",source_text)
    unmatched=[]
    matched=[]
    for token in tokens:
        normalized_token=re.sub(r"[,，\s]","",token)
        if normalized_token and normalized_token in normalized_source:
            matched.append(token)
        else:
            unmatched.append(token)
    research={
        "core_question":"Mini Story 口播中的數字與日期，是否能在 CHATGPT.TXT 原稿找到對應字串？",
        "evidence_facts":[],
        "analysis":[],
        "claims_to_verify":[
            {"claim":token,"why":"口播出現此數字／日期，但未找到可直接對應的原稿字串。",
             "verification_needed":"回查原始來源，確認數值、單位、日期、統計期間與口徑。"}
            for token in unmatched
        ],
        "source_conflicts":[],
        "editorial_recommendations":[
            "上片前優先人工核對所有未能在原稿定位的數字與日期。"
        ] if unmatched else [
            "數字與日期均能在原稿中找到相同字串；仍須確認原稿本身的原始來源與統計口徑。"
        ],
        "do_not_state_as_fact":[],
        "overall_confidence":"low" if unmatched else "medium",
        "coverage_note":"這是逐字字串可追溯性檢查，不代表已證明原始數據正確，也不代表 NotebookLM 已回傳研究答案。",
        "source_consistency":{
            "narration_numeric_date_token_count":len(tokens),
            "tokens_found_in_source":len(matched),
            "tokens_not_found_in_source":len(unmatched),
            "unmatched_tokens":unmatched,
        },
    }
    notebook_query = {"status": "skipped", "reason": "episode sources are not ready"}
    if sync.get("sources_ready") and os.getenv("NOTEBOOKLM_AUTH_JSON", "").strip():
        notebook_query = ask_notebooklm_research(
            os.getenv("NOTEBOOKLM_NOTEBOOK_ID", ""),
            _research_prompt("mini_story", title, source_text, urls, story),
            sync.get("source_ids") or [],
        )
    research["notebooklm_research"] = {
        "status": notebook_query.get("status", "unknown"),
        "report": notebook_query.get("research", {}),
        "answer": notebook_query.get("answer", ""),
        "citations": notebook_query.get("references", []),
        "reason": notebook_query.get("reason", ""),
        "note": "NotebookLM 研究只作旁證與編輯核對，不會改寫、縮短或覆蓋已核准旁白。",
    }
    report={
        "schema_version":2,"pipeline":"mini_story","topic_title":title,
        "source_url_count":len(urls),"source_urls":urls,
        "notebooklm_sync":sync,
        "research_provider":"notebooklm_py_plus_deterministic_source_audit"
            if notebook_query.get("status") == "success" else "deterministic_source_audit",
        "notebooklm_query_status":notebook_query.get("status"),
        "status":"completed","research":research,
    }
    Path("mini_story_research_assist.json").write_text(
        json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"
    )
    lines=[
        "# 幣看深潛｜Mini Story 自動研究核對",
        "- 狀態：完成（確定性來源比對，非 AI 問答）",
        "- NotebookLM 同步："+sync.get("status","unknown"),
        "- 主題："+title,
        "- 口播數字／日期："+str(len(tokens)),
        "- 原稿可定位："+str(len(matched)),
        "- 待核對："+str(len(unmatched)),
        "",
        "## 待核對項目",
    ]
    lines.extend("- "+item for item in unmatched)
    lines.extend(["","## 核對限制",research["coverage_note"]])
    notebook_result=research.get("notebooklm_research") or {}
    lines.extend(["","## NotebookLM 來源式研究",
                  "- 問答狀態："+str(notebook_result.get("status","unknown"))])
    if notebook_result.get("answer"):
        lines.append(str(notebook_result["answer"]))
    for reference in notebook_result.get("citations") or []:
        lines.append("- 引用："+json.dumps(reference,ensure_ascii=False,default=str))
    if notebook_result.get("reason"):
        lines.append("- 狀態說明："+str(notebook_result["reason"]))
    Path("mini_story_research_assist.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    summary_path=os.getenv("GITHUB_STEP_SUMMARY","").strip()
    if summary_path:
        summary=[
            "## 自動研究輔助｜Mini Story",
            "- 研究核對：completed（確定性來源比對）",
            "- NotebookLM 來源同步："+sync.get("status","unknown"),
            "- 口播數字／日期：{}；原稿可定位：{}；待核對：{}".format(len(tokens),len(matched),len(unmatched)),
            "- 報告已保存為本次 Workflow Artifact。",
        ]
        with open(summary_path,"a",encoding="utf-8") as handle:
            handle.write("\n".join(summary)+"\n")
    print("[Research Assist] "+json.dumps({
        "pipeline":"mini_story","status":"completed","notebooklm_sync":sync.get("status"),
        "numeric_tokens":len(tokens),"unmatched_tokens":len(unmatched),
    },ensure_ascii=False))
    return report
