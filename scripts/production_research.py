"""Optional NotebookLM source sync and structured research assistance."""
import concurrent.futures
import json
import os
import re
import time
from pathlib import Path
from scripts.ai_provider import call_gemini
from scripts.notebooklm_sync import NotebookApiError, NotebookClient, build_research_packet, extract_urls, refresh_access_token
from scripts.notebooklm_query import ask_notebooklm_research
from scripts.notebooklm_quality import evaluate_research_quality
from scripts.notebooklm_studio import generate_notebooklm_studio_deck, attach_notebooklm_studio_pages, write_studio_report

class ResearchBudgetExceeded(TimeoutError):
    """Research Assist 超過總預算：記錄後快速跳過，不拖慢 render。"""


def _research_budget_seconds(env_name, default):
    try:
        return max(0.05, float(os.getenv(env_name, "") or default))
    except (TypeError, ValueError):
        return float(default)


def _call_with_budget(fn, budget_seconds, label):
    """在總預算內執行 fn；逾時即拋 ResearchBudgetExceeded 讓流程繼續。

    第六輪 run 49162120923：Gemini invalid JSON 後 OpenRouter 多模型重試
    白耗 424 秒、研究核對總計約 7 分鐘且 degraded。Research Assist 是
    輔助核對、不是寫稿，失敗必須快速跳過。逾時的背景執行緒無法強制
    終止，會自行結束；主流程不再等它（daemon 執行緒不擋程序退出）。
    """
    executor = concurrent.futures.ThreadPoolExecutor(
        max_workers=1, thread_name_prefix="research-assist",
    )
    future = executor.submit(fn)
    try:
        return future.result(timeout=budget_seconds)
    except concurrent.futures.TimeoutError as error:
        raise ResearchBudgetExceeded(
            "{} 超過總預算 {:.0f} 秒，快速跳過（degraded，影片流程繼續）".format(
                label, budget_seconds,
            )
        ) from error
    finally:
        executor.shutdown(wait=False)


def _ask_notebooklm_with_budget(notebook_id, prompt, source_ids):
    """NotebookLM 問答總預算：逾時回 degraded dict，不拖慢 render。"""
    budget = _research_budget_seconds(
        "RESEARCH_ASSIST_NOTEBOOKLM_BUDGET_SECONDS", 180,
    )
    try:
        return _call_with_budget(
            lambda: ask_notebooklm_research(notebook_id, prompt, source_ids),
            budget,
            "Research Assist NotebookLM 問答",
        )
    except ResearchBudgetExceeded as error:
        print("[Research Assist] " + str(error))
        return {"status": "timeout", "reason": str(error), "research": {}}


def _notebooklm_sync_status(source_ids, failed_urls, sources_ready):
    """Never call an empty or still-indexing NotebookLM sync successful."""
    if not source_ids:
        return "unavailable" if failed_urls else "skipped"
    if failed_urls:
        return "partial"
    return "success" if sources_ready else "pending"


def _notebooklm_query_preflight(sync):
    """Distinguish source ingestion from an actual automated NotebookLM chat query."""
    sync = sync if isinstance(sync, dict) else {}
    if not sync.get("sources_ready"):
        return {
            "status": "skipped",
            "reason": "NotebookLM sources are not ready; automated Q&A was not run.",
        }
    if not os.getenv("NOTEBOOKLM_AUTH_JSON", "").strip():
        return {
            "status": "not_configured",
            "reason": (
                "NOTEBOOKLM_AUTH_JSON secret is not configured. Sources were synced, "
                "but no automated NotebookLM Q&A or Studio generation was run."
            ),
        }
    if not os.getenv("NOTEBOOKLM_NOTEBOOK_ID", "").strip():
        return {
            "status": "not_configured",
            "reason": "NOTEBOOKLM_NOTEBOOK_ID is not configured.",
        }
    return None


def _notebooklm_execution_mode(sync, query):
    """Expose exactly which NotebookLM capabilities ran for this episode."""
    query_status = str((query or {}).get("status") or "unknown")
    if query_status == "success":
        return "source_sync_and_grounded_query"
    if query_status in ("not_configured", "skipped"):
        return "source_sync_only" if (sync or {}).get("source_ids") else "unavailable"
    return "source_sync_and_query_attempted"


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
        deadline = __import__("time").monotonic() + max(0, int(os.getenv("NOTEBOOKLM_SOURCE_READY_TIMEOUT", "60")) )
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
        sync_status = _notebooklm_sync_status(source_ids, failed, ready)
        return {
            "status": sync_status,
            "reason": (
                "No NotebookLM sources were available for this episode."
                if sync_status == "skipped" else
                "NotebookLM sources are still processing; research query was skipped."
                if sync_status == "pending" else ""
            ),
            "notebook": client.notebook_name,
            "packet_added": packet_added,
            "added_urls": added,
            "skipped_urls": skipped,
            "failed_urls": failed,
            "source_count": len(source_ids),
            "source_url_count": len(urls),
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
    """Fixed editorial contract: NotebookLM researches; the production pipeline edits."""
    narration=[]
    if isinstance(story,dict):
        for section in ("opening","closing"):
            narration.extend(str(x.get("text") or "") for x in story.get(section,[]) if isinstance(x,dict))
        for slide in story.get("slides") or []:
            if isinstance(slide,dict):
                narration.extend(str(x.get("text") or "") for x in slide.get("dialogue") or [] if isinstance(x,dict))
    return """你是《幣看深潛》的首席研究編輯與事實查核員。你的工作不是摘要新聞，而是把本次來源整理成可供專業 YouTube 節目編輯使用的「研究底稿」。
只依據本次輸入，不可用外部記憶補造事實。
【最高原則】
1. 只使用本次筆記本中指定的當集來源；來源沒有寫的內容一律標示「來源未提供／無法確認」，不得使用模型記憶補足。
2. 嚴格分開「來源明確記載的事實」「根據事實推導的分析」「尚待驗證的推測」。不能把推論寫成事實。
3. 每項重要數字必須附單位、時間點或統計期間、計算口徑；不可把不同期間、幣種、名目金額或百分比混為一談。
4. 每個關鍵事實及重大結論都要提供可回查的來源引用；不可捏造來源名稱、網址、作者、日期或引用內容。
5. 主動找出來源之間的矛盾、資料缺口、過時資訊、利益立場及相關性不等於因果的風險。
6. 不確定就明確寫不確定，不要為了完整而猜測。輸出只能是合法 JSON，不要加 Markdown code fence 或前後解說。

【固定研究整理流程】
A. 來源盤點：整理來源名稱、發布日期、來源類型（官方公告／數據／研究報告／新聞／評論）、涵蓋期間；辨識重複轉載，勿把多家轉載同一稿當成多個獨立證據。
B. 事件重建：依時間排序重要事件，說明背景、參與者、事件關係與已知／未知之處。
C. 證據核對：整理可量化數據、比較基準、來源口徑、支持與反對證據；如來源彼此不一致，列出差異，不可自行選一個當真。
D. 深度分析：回答「發生什麼、為何重要、可能影響誰、影響如何傳導、有哪些替代解釋、什麼條件下結論會失效」。
E. 編輯轉譯：提出 3 至 5 個最值得觀眾理解的重點，優先挑選能形成因果脈絡、數據比較、時間線或決策判斷的內容，而非逐篇重述新聞。
F. 反方檢查：列出最強反證、尚未證實的因果、容易誤讀的數據、不能當成事實播報的說法，以及後續值得追蹤的指標。

【節目與本集資料】
節目流程：{pipeline}
本集主題：{title}
參考網址清單：
{urls}
研究原稿與當集數據：
{source}
既有核准口播（若有，只供核對，不可改寫）：
{narration}

【輸出 JSON 結構】
必須包含以下欄位：
- research_version：固定字串 "3.0"
- core_question：一句話指出本集最重要、可被證據回答的問題
- source_inventory：陣列，每筆含 source、published_at、source_type、coverage、independence_note
- event_timeline：陣列，每筆含 date、event、source、certainty
- evidence_facts：陣列，每筆含 claim、value、unit、date_or_period、methodology、source、confidence
- analysis：陣列，每筆含 claim、reasoning、supporting_evidence、counter_evidence、limitation
- source_conflicts：陣列，每筆含 topic、difference、sources、resolution_status
- claims_to_verify：陣列，每筆含 claim、why、verification_needed、priority
- editorial_recommendations：陣列，3 至 5 筆；每筆含 angle、why_it_matters、evidence_to_show、visual_form（data／comparison／timeline／process／quote）、narrative_role
- alternative_scenarios：陣列，每筆含 scenario、trigger、what_would_change
- do_not_state_as_fact：陣列，每筆含 claim、reason
- watchlist：陣列，每筆含 indicator、why、what_to_watch、source
- overall_confidence：high／medium／low
- coverage_note：說明資料覆蓋範圍與主要限制

【Daily 編輯規則】
Daily 需要把當日市場數據與新聞連成脈絡。避免逐條唸新聞；優先找出市場變化、催化因素、資金／鏈上／衍生品證據之間是否互相支持。至少提供一個合理反方解釋，並指出未來 24 小時至數週可追蹤的指標（只有來源有支持時才填具體數值）。編輯建議必須能轉成不同的簡報版型，不可每頁都只做標題加條列。

【Mini Story 編輯規則】
只核對既有口播主張、數字、日期、單位、統計期間與因果關係；不得改寫、縮短、重排或覆蓋核准口播。明確指出哪些句子有來源支持、哪些只有部分支持、哪些無法確認。NotebookLM 研究只作旁證與編輯核對，不得成為改稿指令。

【未知值與格式規則】
沒有證據的陣列回傳 []；沒有把握的字串寫「無法確認」；confidence 只能用 high／medium／low。所有引用必須可對應本次筆記本實際來源。不得產生投資買賣建議，不得把價格預測包裝成確定事實。
""".format(pipeline=pipeline,title=title,urls="\n".join("- "+u for u in urls),
           source=source_text[:48000],narration="\n".join(narration)[:15000])

def run_research_assist(pipeline,title,source_text,story=None):
    urls=extract_urls(source_text)
    sync=_sync_notebook(pipeline,title,source_text,urls)
    report={"schema_version":3,"pipeline":pipeline,"topic_title":title,"source_url_count":len(urls),
            "source_urls":urls,"notebooklm_sync":sync,"research_provider":"none",
            "status":"degraded","research":{}}
    notebook_query = _notebooklm_query_preflight(sync)
    if notebook_query is None:
        notebook_query = _ask_notebooklm_with_budget(
            os.getenv("NOTEBOOKLM_NOTEBOOK_ID", ""),
            _research_prompt(pipeline, title, source_text, urls, story),
            sync.get("source_ids") or [],
        )
    report["notebooklm_query"] = {
        key: value for key, value in notebook_query.items()
        if key not in ("answer", "research")
    }
    report["notebooklm_execution_mode"] = _notebooklm_execution_mode(sync, notebook_query)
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
        gemini_budget = _research_budget_seconds(
            "RESEARCH_ASSIST_GEMINI_BUDGET_SECONDS", 120,
        )
        report["research_budget"] = {
            "gemini_fallback_budget_seconds": gemini_budget,
            "gemini_attempt_timeout_seconds": 45,
        }
        try:
            raw = _call_with_budget(
                lambda: call_gemini(
                    _research_prompt(pipeline, title, source_text, urls, story),
                    max_output_tokens=6500, timeout=45, json_mode=True,
                    models=["gemini-3.5-flash-lite"],
                ),
                gemini_budget,
                "Research Assist Gemini/OpenRouter 備援",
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
    studio_report = {
        "status": "skipped",
        "pipeline": pipeline,
        "pages": [],
        "reason": notebook_query.get("reason") or "NotebookLM Q&A did not return a usable cited answer.",
    }
    if notebook_query.get("status") == "success":
        studio_report = generate_notebooklm_studio_deck(
            os.getenv("NOTEBOOKLM_NOTEBOOK_ID", ""),
            sync.get("source_ids") or [],
            pipeline,
            title,
        )
        write_studio_report(studio_report, pipeline)
    report["notebooklm_studio"] = {
        key: value for key, value in studio_report.items()
        if key != "pages"
    }
    report["research_quality"] = evaluate_research_quality(
        report.get("research"), report.get("notebooklm_citations") or []
    )
    stem="daily" if pipeline=="daily" else "mini_story"
    Path(stem+"_research_assist.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    data=report["research"]
    lines=["# 幣看深潛｜{} 自動研究核對".format(pipeline),
           "- 狀態："+report["status"],"- NotebookLM 同步："+sync.get("status","unknown"),
           "- NotebookLM 自動問答："+str(notebook_query.get("status","unknown")),
           "- NotebookLM 執行模式："+report["notebooklm_execution_mode"],
           "- 主題："+title,
           "- 實際研究提供者："+str(report.get("research_provider","none")),
           "- NotebookLM Studio："+str((report.get("notebooklm_studio") or {}).get("status","unknown"))+
             "（頁數 "+str((report.get("notebooklm_studio") or {}).get("page_count",0))+"）",
           "- 結構／引用品質："+str((report.get("research_quality") or {}).get("status","unknown"))+
             "（"+str((report.get("research_quality") or {}).get("score",0))+"/100；僅為可追溯性診斷）",
           "","## 核心問題",str(data.get("core_question") or "未能產生"),"","## 關鍵事實"]
    for x in data.get("evidence_facts") or []:
        lines.append("- {}｜{}｜{}｜{}".format(x.get("claim"),x.get("value"),x.get("date_or_period"),x.get("source")))
    lines.extend(["","## 待查證"])
    for x in data.get("claims_to_verify") or []: lines.append("- {}｜{}".format(x.get("claim"),x.get("why")))
    quality = report.get("research_quality") or {}
    if quality.get("issues"):
        lines.extend(["","## 品質檢查提醒"])
        lines.extend("- "+str(item) for item in quality.get("issues") or [])
    lines.extend(["","## 編輯建議"])
    for item in data.get("editorial_recommendations") or []:
        lines.append("- "+json.dumps(item,ensure_ascii=False,default=str) if isinstance(item,dict) else "- "+str(item))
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
                 "- NotebookLM 自動問答：{}".format(notebook_query.get("status","unknown")),
                 "- NotebookLM 執行模式：{}".format(report["notebooklm_execution_mode"]),
                 "- 參考網址：{} 筆".format(len(urls)),
                 "- 研究提供者：{}".format(report.get("research_provider","none")),
                 "- 研究品質診斷：{}（{}/100）".format(
                     (report.get("research_quality") or {}).get("status","unknown"),
                     (report.get("research_quality") or {}).get("score",0)),
                 "- NotebookLM 引用數：{}".format(len(report.get("notebooklm_citations") or [])),
                 "- NotebookLM Studio：{}；簡報頁數：{}；狀態說明：{}".format(
                     (report.get("notebooklm_studio") or {}).get("status", "unknown"),
                     (report.get("notebooklm_studio") or {}).get("page_count", 0),
                     (report.get("notebooklm_studio") or {}).get("reason", "無")
                 )]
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
    notebook_query = _notebooklm_query_preflight(sync)
    if notebook_query is None:
        notebook_query = _ask_notebooklm_with_budget(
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
    research["research_quality"] = evaluate_research_quality(
        notebook_query.get("research") or {}, notebook_query.get("references") or []
    )
    studio_report = {
        "status": "skipped",
        "pipeline": "mini_story",
        "pages": [],
        "reason": notebook_query.get("reason") or "NotebookLM Q&A did not return a usable cited answer.",
    }
    if notebook_query.get("status") == "success":
        studio_report = generate_notebooklm_studio_deck(
            os.getenv("NOTEBOOKLM_NOTEBOOK_ID", ""),
            sync.get("source_ids") or [],
            "mini_story",
            title,
        )
        matches = attach_notebooklm_studio_pages(
            story.get("slides") or [], studio_report
        )
        if not matches and studio_report.get("status") == "success":
            studio_report["status"] = "no_scene_matches"
            studio_report["reason"] = "Studio deck was generated, but no page passed the scene relevance threshold."
        print("[NotebookLM Studio] Mini Story scene matches: {}".format(len(matches)))
        write_studio_report(studio_report, "mini_story")
    research["notebooklm_studio"] = {
        key: value for key, value in studio_report.items()
        if key != "pages"
    }
    report={
        "schema_version":3,"pipeline":"mini_story","topic_title":title,
        "source_url_count":len(urls),"source_urls":urls,
        "notebooklm_sync":sync,
        "research_provider":"notebooklm_py_plus_deterministic_source_audit"
            if notebook_query.get("status") == "success" else "deterministic_source_audit",
        "notebooklm_query_status":notebook_query.get("status"),
        "notebooklm_execution_mode":_notebooklm_execution_mode(sync, notebook_query),
        "status":"completed","research":research,
    }
    Path("mini_story_research_assist.json").write_text(
        json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"
    )
    lines=[
        "# 幣看深潛｜Mini Story 自動研究核對",
        "- 狀態：完成（確定性來源比對，非 AI 問答）",
        "- NotebookLM 同步："+sync.get("status","unknown"),
        "- NotebookLM 自動問答："+str(notebook_query.get("status","unknown")),
        "- NotebookLM 執行模式："+report["notebooklm_execution_mode"],
        "- 主題："+title,
        "- 口播數字／日期："+str(len(tokens)),
        "- 原稿可定位："+str(len(matched)),
        "- 待核對："+str(len(unmatched)),
        "",
        "## 待核對項目",
    ]
    lines.extend("- "+item for item in unmatched)
    lines.extend(["",
        "- 研究品質診斷："+str((research.get("research_quality") or {}).get("status","review"))+
          "（"+str((research.get("research_quality") or {}).get("score",0))+"/100）",
        "## 核對限制",research["coverage_note"]])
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
            "- NotebookLM 自動問答："+str(notebook_query.get("status","unknown")),
            "- NotebookLM 執行模式："+report["notebooklm_execution_mode"],
            "- 口播數字／日期：{}；原稿可定位：{}；待核對：{}".format(len(tokens),len(matched),len(unmatched)),
            "- 報告已保存為本次 Workflow Artifact。",
        ]
        with open(summary_path,"a",encoding="utf-8") as handle:
            handle.write("\n".join(summary)+"\n")
    print("[Research Assist] "+json.dumps({
        "pipeline":"mini_story","status":"completed","notebooklm_sync":sync.get("status"),
        "notebooklm_query_status":notebook_query.get("status"),
        "notebooklm_execution_mode":report["notebooklm_execution_mode"],
        "numeric_tokens":len(tokens),"unmatched_tokens":len(unmatched),
    },ensure_ascii=False))
    return report
