"""Optional NotebookLM source sync and structured research assistance."""
import json
import os
from pathlib import Path
from scripts.ai_provider import call_gemini
from scripts.notebooklm_sync import NotebookApiError, NotebookClient, build_research_packet, extract_urls, refresh_access_token

def _sync_notebook(pipeline, title, source_text, urls):
    values=[os.getenv(k,"").strip() for k in (
        "NOTEBOOKLM_CLIENT_ID","NOTEBOOKLM_CLIENT_SECRET","NOTEBOOKLM_REFRESH_TOKEN",
        "NOTEBOOKLM_PROJECT_ID","NOTEBOOKLM_NOTEBOOK_ID")]
    if not all(values):
        return {"status":"skipped","reason":"NotebookLM credentials/notebook ID not configured"}
    try:
        client_id,secret,refresh,project,notebook=values
        client=NotebookClient(notebook,refresh_access_token(client_id,secret,refresh),project)
        existing=client.list_sources()
        old_urls={str(x.get("originalUrl") or "").rstrip("/") for x in existing}
        old_names={str(x.get("displayName") or "") for x in existing}
        packet,digest=build_research_packet(pipeline,title,source_text,urls)
        packet_name="幣看深潛｜自動製片｜{}｜{}｜{}".format(pipeline,title[:60],digest[:12])
        packet_added=False
        if packet_name not in old_names:
            client.create_text_source(packet,packet_name); packet_added=True
        added=skipped=0; failed=[]
        for i,url in enumerate(urls[:25],1):
            if url.rstrip("/") in old_urls:
                skipped+=1; continue
            try:
                client.create_url_source(url,"{}｜{}｜來源 {}".format(pipeline,title[:55],i)); added+=1
            except NotebookApiError as error:
                failed.append({"url":url,"error":str(error)[:400]})
        return {"status":"success" if not failed else "partial","notebook":client.notebook_name,
                "packet_added":packet_added,"added_urls":added,"skipped_urls":skipped,
                "failed_urls":failed,"source_count":len(urls)}
    except (NotebookApiError,OSError,ValueError) as error:
        return {"status":"unavailable","reason":"{}: {}".format(type(error).__name__,error)[:700]}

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
    report={"schema_version":1,"pipeline":pipeline,"topic_title":title,"source_url_count":len(urls),
            "source_urls":urls,"notebooklm_sync":sync,"research_provider":"none",
            "status":"degraded","research":{}}
    try:
        raw=call_gemini(_research_prompt(pipeline,title,source_text,urls,story),
                        max_output_tokens=6500,timeout=150,json_mode=True)
        result=json.loads(raw or "{}")
        if not isinstance(result,dict): raise ValueError("研究報告不是 JSON object")
        report["research"]=result; report["research_provider"]="existing_ai_provider"; report["status"]="success"
    except Exception as error:
        report["research_error"]="{}: {}".format(type(error).__name__,error)[:900]
        print("[Research Assist] 研究核對未完成，影片流程繼續："+report["research_error"])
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
            handle.write("\\n".join(summary)+"\\n")
    return report

def run_daily_research_assist(mdata):
    payload=_daily_payload(mdata)
    return run_research_assist("daily","Daily｜當日市場與焦點新聞",json.dumps(payload,ensure_ascii=False,indent=2,default=str))

def run_mini_story_research_assist(material,story):
    title=str((story or {}).get("topic_title") or (story or {}).get("yt_title") or "Mini Story 深度研究")
    return run_research_assist("mini_story",title,material,story=story)
