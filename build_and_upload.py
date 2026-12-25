import hashlib
import json
import os
import subprocess
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

import market_data
import chart_maker
import presentation
import script_writer
import media_engine
import broll_engine
import youtube_uploader
import daily_learner
from scripts.production_research import run_daily_research_assist
from scripts.research_context import build_research_context
from scripts.notebooklm_studio import attach_notebooklm_studio_pages, write_studio_report
from scripts.visual_director import apply_visual_direction, write_visual_direction_report
from scripts.production import is_test_mode, youtube_upload_enabled
from scripts.youtube_metadata import (
    build_funnel_short_description, with_reporting_disclaimer)
from scripts.orchestrator import require_publish_ready
from media.broll_policy import format_broll_attribution
from media.ffmpeg_utils import verify_media_output
from media.main_renderer import script_market_numbers_tagged
from media.production_core import ProductionCore


def _short_safety_check(short_render_status):
    """Shorts 渲染狀態的真實摘要，供 daily_shorts_status.json 與 QA gate 判讀。

    shorts_produced=false 時 run 必須明確失敗（第五輪，run 49108840641：
    安全區驗收其實有擋下出片，但 render_optional_output 把失敗吞成
    None、主流程繼續走完，run 報 success）。此 dict 只轉述狀態，不
    掩蓋失敗原因；QA 組據此把「Shorts 無產出」列為 hard failure。
    """
    status = dict(short_render_status or {})
    render_status = str(status.get("status") or "unknown")
    return {
        "status": render_status,
        "produced": render_status == "passed",
        "reason": status.get("reason"),
        "error_type": status.get("error_type"),
    }


def require_shorts_produced(short_report):
    """Shorts 無產出時 run 明確失敗（第五輪，run 49108840641）。

    short_report 須含 shorts_produced（bool）與 safety_check（含失敗
    原因）；產出為真時靜默通過，否則拋 RuntimeError 中斷 run。呼叫端
    在拋錯前先把 short_report 寫進 daily_shorts_status.json，讓 QA
    gate 也能據此把「Shorts 無產出」列為 hard failure。
    """
    report = dict(short_report or {})
    if report.get("shorts_produced"):
        return True
    # 時長閘門擋下（>45s）：不上傳 Shorts、明列 log，主片照常公開，
    # 不把整支日報打成失敗（2026-12-19 定版）。
    _gate_text = json.dumps(report, ensure_ascii=False)
    if "SHORTS_DURATION_GATE_SKIPPED" in _gate_text:
        print("::warning::[Shorts Duration Gate] Shorts 超過 45 秒上限，"
              "本次不上傳 Shorts；主片照常公開。詳見 daily_shorts_status.json")
        return True
    safety = dict(report.get("safety_check") or {})
    render = report.get("short_render")
    render_reason = render.get("reason") if isinstance(render, dict) else None
    reason = safety.get("reason") or render_reason or "未知原因"
    print(
        "::error::Daily Shorts 未產出成片，本次執行不可視為成功："
        f"{reason}"
    )
    raise RuntimeError(
        "Daily Shorts 未產出成片（shorts_produced=false）,"
        f"run 明確失敗；Shorts 渲染／驗收原因：{reason}"
    )


def _validate_video_output(path, label, production_core=None):
    """相容入口：統一使用共用 ffprobe 影音驗收。"""
    duration = (
        production_core.get_output_validation(path)["duration_seconds"]
        if production_core is not None else verify_media_output(path, require_audio=True)
    )
    size_bytes = os.path.getsize(path)
    result = {
        "path": os.path.basename(path),
        "duration_seconds": round(duration, 3),
        "size_bytes": size_bytes,
    }
    print(
        f"[Render QA] {label} 通過：{duration:.2f}s，"
        f"{size_bytes:,} bytes，影音串流完整。"
    )
    return result


def _broll_attribution(manifest):
    """相容入口：共用素材授權標註。"""
    return format_broll_attribution(manifest)


def build_daily_first_comment(sdata, mdata, show_dca):
    """本集首評論（唯一事實來源）：價格／漲跌／恐貪一律取劇本數字。

    與口播同一組數字；mdata 只傳給 script_market_numbers_tagged 作介面相容，
    絕不用渲染時重抓的數字——否則會寫出 +0.90% 這種與口播 +2.82%
    矛盾的數字（2026-12-13）。二選一不得提 DCA／定投／定期定額
    （Mo 2026-12-12 決定；模板見 youtube_uploader._build_engagement_comment）。
    劇本缺價或缺可分類的 % 時大聲失敗，不拿渲染時數字湊。
    抽取到的 % 帶語意標籤（TaggedPercent）：成交量增幅進首評論時寫
    「近30日現貨成交量 +52.65%」的中性句，不寫「強勢上漲」
    （run 49131675876）。
    """
    comment_price, comment_pct, comment_fng = script_market_numbers_tagged(sdata, mdata)
    if comment_pct is None:
        raise RuntimeError(
            "劇本未提供 BTC 24H 漲跌（首評論無法與口播同步）："
            "請確認劇本現價附近含有「（+2.82%）」這類寫法，"
            "不要用渲染時市場數據代替。"
        )
    return youtube_uploader._build_engagement_comment(
        comment_price, comment_pct, comment_fng, show_dca
    )


def assemble_daily_description(*, highlights_block, broll_credits, v_desc):
    """組裝每日主片說明欄：重點→說明欄本文（章節／數據／hashtag）→素材署名。

    署名（B-roll 授權清單）動輒上萬字，放最前面會把章節／數據／hashtag
    擠出 YouTube 5,000 字上限之外（run 49108840641：說明欄 17,422 字，
    章節在第 16,336 字才出現，上傳截斷後全部遺失）。要點在前、署名在後，
    截斷也只會吃掉署名尾巴。
    """
    return with_reporting_disclaimer(
        (f"{highlights_block}\n\n" if highlights_block else "")
        + f"{v_desc}"
        + (f"{broll_credits}" if broll_credits else "")
    )


def build_daily_publish_bundle(*, main_render, short_video_path, yt_title,
                               yt_description, short_title, first_comment,
                               main_video_id, today_str, broll_credits):
    """組裝並寫出本集 publish_bundle.json（測試／正式模式同一份內容）。

    只寫檔案，不連 YouTube、不上傳、不發首評論：測試模式呼叫它不會
    產生任何真實發佈副作用；正式模式在上傳完成後再以真實影片 ID
    覆寫一次（Shorts 說明欄的主片連結才會是真的）。
    章節沿用 renderer 的 chapter_lines（validate_chapters 會驗第一章
    00:00、遞增、至少 3 章）；首評論由呼叫端傳入
    build_daily_first_comment 的結果，直接上傳、bundle、雲端一鍵發佈
    三路共用同一則。
    回傳 write_publish_bundle 寫出的 bundle dict。
    """
    main_video_url = f"https://www.youtube.com/watch?v={main_video_id}"
    # 說明首句取 Shorts 成片實際長度（run 49131675876：寫「50 秒快訊」
    # 實際僅 10.872s）。量不到時不寫秒數，絕不寫推測數字。
    short_duration = (
        youtube_uploader.probe_media_duration_seconds(short_video_path)
        if short_video_path else None
    )
    # 說明第一行必須主片連結，免責在連結之後（2026-12-19 定版）。
    short_description = build_funnel_short_description(
        main_video_url,
        f"{youtube_uploader.build_short_description_intro(today_str, short_duration)}\n\n"
        + broll_credits
        + "本內容為公開資訊整理，不構成投資建議。加密貨幣波動劇烈，請審慎評估風險。\n"
        "#Shorts #比特幣 #BTC #以太幣 #ETH #幣看深潛",
    )
    # 字幕證據生產端（Mo 2026-12-25）：由實際燒入 subs.ass 產
    # subtitle_evidence.json 傳入 bundle；frame_checks 未逐張
    # 親眼填寫前 reasons 非空，公開 fail-closed，不假裝通過。
    from media.subtitle_evidence import produce_for_bundle
    _sub_path, _sub_reasons = produce_for_bundle(
        "subs.ass", layout_preset="broadcast_ass", pipeline="daily")
    return youtube_uploader.write_publish_bundle(
        subtitle_evidence=_sub_path,
        subtitle_gate_reasons=_sub_reasons,
        pipeline_type="daily",
        main_video_path="daily_main.mp4",
        short_video_path="daily_short.mp4" if short_video_path else None,
        thumb_path="daily_thumb.jpg",
        main_title=yt_title,
        main_description=yt_description,
        short_title=short_title,
        short_description=short_description,
        tags=["比特幣", "加密貨幣", "BTC", "ETH", "SOL", "技術分析", "均線", "RSI", "幣看深潛"],
        first_comment=first_comment,
        chapters=main_render["chapter_lines"].splitlines(),
        meaning_gate_reasons=[
            r for r in (main_render.get("presentation_gate_reasons") or [])
            if "meaningless" in r],
    )



def main():
    # ── 基本時間與模式設定 ──────────────────────────────────────
    # 素材事前備好、渲染只組裝（Mo 的 standing rule）：Daily 渲染一律只用
    # 本地素材庫（每週 collector 工作流累積，Actions cache 還原），不在渲染
    # 時對外查 Pixabay——即時配素材就是 49065438435 喝咖啡片段重選的根因。
    # 可用 BROLL_LOCAL_ONLY=0 明確關閉（例如備料流程）；預設為本地優先。
    os.environ.setdefault("BROLL_LOCAL_ONLY", "1")
    tw_tz = ZoneInfo("Asia/Taipei")
    now_tw = datetime.now(tw_tz)
    today_str = now_tw.strftime("%Y年%m月%d日")
    is_test = is_test_mode()
    reuse_script = os.environ.get("REUSE_SCRIPT", "").strip().lower() == "true"
    show_dca = (now_tw.weekday() == 4) or (now_tw.day == 26)
    OUTRO_DURATION = 12.0
    OUTRO_PAUSE = 2.5
    SLIDE_COUNT = 15 if show_dca else 14

    config = {
        "is_test": is_test,
        "show_dca": show_dca,
        "today_str": today_str,
        "OUTRO_DURATION": OUTRO_DURATION,
        "OUTRO_PAUSE": OUTRO_PAUSE,
        "SLIDE_COUNT": SLIDE_COUNT,
        "reuse_script": reuse_script,
    }

    print(f"=== 幣看深潛啟動 [{today_str}] (測試模式: {is_test}, DCA帳本: {show_dca}, 重用劇本: {reuse_script}) ===")
    if reuse_script:
        print("[REUSE_SCRIPT] 快取存在時跳過 Gemini，只跑語音、簡報與渲染。")

    # ── 1. 抓取所有市場數據與 DCA 帳本 ─────────────────────────
    print("[1/5] 抓取即時市場數據、鏈上指標與最新新聞...")
    mdata = market_data.fetch_all_market_data(now_tw, is_test)
    dca_data = (
        market_data.fetch_optional_dca_data(mdata["spot_prices"]["BTC"], now_tw)
        if show_dca else {}
    )
    if show_dca and not dca_data:
        show_dca = False
        config["show_dca"] = False
        config["SLIDE_COUNT"] = 14
        print("[DCA] 本集略過 DCA 附加段落；核心市場分析、腳本與影片仍會繼續製作。")
    daily_learner.prepare_learning_insights()

    # ── 2. 生成各類數據視覺化圖表 ─────────────────────────────
    print("[2/5] 生成技術分析與走勢圖表...")
    tech_charts, tech_chart_dir = chart_maker.generate_technical_charts(
        mdata["daily_histories"]["BTC"],
        mdata["btc_metrics"],
        mdata["btc_oversold_events"],
    )
    chart_paths = {
        "price": tech_charts["price"],
        "rsi": tech_charts["rsi"],
        "dual": chart_maker.generate_dual_chart(mdata["cdata"]),
        "bars": chart_maker.generate_bars_chart(mdata["cdata"]),
    }
    if show_dca and dca_data:
        try:
            chart_paths["dca"] = chart_maker.generate_dca_chart(dca_data["portfolio"], now_tw)
        except Exception as error:
            print(
                "[DCA] DCA chart generation failed; omitting the optional DCA "
                f"segment and continuing the daily episode: {error}"
            )
            dca_data = {}
            show_dca = False
            config["show_dca"] = False
            config["SLIDE_COUNT"] = 14

    # ── 3. 呼叫 Gemini AI 產製逐字稿與對話腳本 ────────────────
    print("[3/5] NotebookLM 來源同步與自動研究核對...")
    research_report = run_daily_research_assist(mdata)
    config["research_context"] = build_research_context(
        research_report, max_chars=18000
    )
    research_context_audit = json.loads(config["research_context"])
    config["research_assist_status"] = research_report.get("status")
    config["research_provider"] = research_report.get("research_provider", "none")
    print("[Research Handoff] " + json.dumps({
        "provider": config["research_provider"],
        "status": config["research_assist_status"],
        "quality": (research_report.get("research_quality") or {}).get("status", "unknown"),
        "score": (research_report.get("research_quality") or {}).get("score"),
        "citation_count": len(research_report.get("notebooklm_citations") or []),
        "context_chars": len(config["research_context"]),
        "context_truncated": bool(research_context_audit.get("context_truncated")),
    }, ensure_ascii=False))
    print("[3/5] 呼叫 Gemini 生成雙人對話腳本與摘要...")
    sdata = script_writer.generate_script(mdata, dca_data, config)
    if reuse_script:
        # 包裝（縮圖／說明欄／首評論）數據與口播一致：以劇本 facts
        # 覆蓋渲染時重抓的即時行情，避免宣稱不一致（2026-12-25）。
        mdata, _aligned = script_writer.align_packaging_market_data(mdata, sdata)
        print("[Packaging Data] reuse_script 包裝數據"
              + (f"已對齊劇本 facts：BTC {mdata.get('cur_p')}／{mdata.get('btc_pct')}%" if _aligned
                 else "無 BTC 現價 fact，沿用即時行情（公開前須人工核對）"))
    # 發布閘門接線（第 5 項補接）：淡日 preview_only，或包裝 QA／差異化檢查
    # 阻擋時，跳過所有 YouTube 上傳，只保留 GitHub Release 預覽。
    _packaging_check = sdata.get("packaging_check") or {}
    publish_block_reasons = list(_packaging_check.get("block_reasons") or [])
    if sdata.get("publish_recommendation") == "preview_only":
        publish_block_reasons.insert(
            0, str((sdata.get("publish_decision") or {}).get("reason") or "發布建議為 preview_only"))
    publish_blocked = bool(
        sdata.get("publish_recommendation") == "preview_only"
        or _packaging_check.get("publish_blocked")
    )
    # 發布閘門擋的是「公開」：unlisted/private 是給 Mo 驗收的預覽
    # 上傳，擋掉只會讓驗收無片可看（2026-12-25 日報 run
    # 51678668542：標題關鍵詞「美元碰」誤判，unlisted 上傳被擋、
    # run 卻報 success）。比照 Presentation Gate／嚴格審查閘門：
    # 不公開警告放行並保留理由，public 才阻擋；理由寫進
    # publish_block_reasons 供公開前複核，不得默默消失。
    if publish_blocked and (is_test
                            or youtube_uploader.env_privacy_status() != "public"):
        print("[Publish Gate] 警告（公開時將阻擋，不公開驗收上傳放行）："
              + "；".join(publish_block_reasons))
        publish_blocked = False
    elif publish_blocked:
        print("[Publish Gate] 跳過 YouTube 上傳，只保留 GitHub Release 預覽："
              + "；".join(publish_block_reasons))
    studio_report = research_report.get("notebooklm_studio") or {}
    print("[NotebookLM Studio] Daily production status: " + json.dumps({
        "status": studio_report.get("status", "unknown"),
        "page_count": studio_report.get("page_count", 0),
        "reason": studio_report.get("reason", ""),
        "provider": studio_report.get("provider", ""),
    }, ensure_ascii=False))
    # Daily only borrows Studio pages whose text matches a specific narrated scene.
    studio_report["pages"] = []
    studio_asset_path = "notebooklm_studio/daily"
    if studio_report.get("status") == "success" and os.path.isdir(studio_asset_path):
        import fitz
        pdf_path = studio_report.get("pdf_path")
        if pdf_path and os.path.isfile(pdf_path):
            document = fitz.open(pdf_path)
            pages = []
            for page_index, page in enumerate(document):
                image_path = os.path.join(studio_asset_path, "page_{:02d}.png".format(page_index + 1))
                if os.path.isfile(image_path):
                    pages.append({"page": page_index + 1, "text": page.get_text("text") or "",
                                  "title": next((line.strip() for line in (page.get_text("text") or "").splitlines() if line.strip()), ""),
                                  "image_path": image_path})
            document.close()
            studio_report["pages"] = pages
            matches = attach_notebooklm_studio_pages(sdata.get("visual_slides") or [], studio_report)
            if not matches and studio_report.get("status") == "success":
                studio_report["status"] = "no_scene_matches"
                studio_report["reason"] = "Studio deck was generated, but no page passed the scene relevance threshold."
            print("[NotebookLM Studio] Daily scene matches: {}".format(len(matches)))
            write_studio_report(studio_report, "daily")
    visual_direction_report = apply_visual_direction(
        sdata.get("visual_slides") or [], pipeline="daily"
    )
    write_visual_direction_report(visual_direction_report, "visual_direction_daily.json")
    print("[Visual Director] Daily scene plans: {}".format(
        visual_direction_report.get("scene_count", 0)
    ))
    print("[Visual Director] Daily visual diversity: {}".format(
        json.dumps(visual_direction_report.get("diagnostics") or {}, ensure_ascii=False)
    ))
    editorial_chart_dir = tempfile.TemporaryDirectory(prefix="daily_editorial_charts_")
    # 相鄰投影片不得用同一張圖（Daily 第六輪，項目 2；見
    # generate_editorial_chart_deduped）：非圖表頁會中斷相鄰關係（上一張圖
    # 不再被連續持有），故一併重設 prev_chart_sha256。
    prev_chart_sha256 = None
    for slide_index, slide in enumerate(sdata.get("visual_slides") or [], 1):
        chart_spec = slide.get("chart_spec") if isinstance(slide, dict) else None
        if not isinstance(chart_spec, dict) or not chart_spec.get("dataset"):
            prev_chart_sha256 = None
            continue
        try:
            chart_path, chart_sha256 = chart_maker.generate_editorial_chart_deduped(
                chart_spec, slide, mdata,
                os.path.join(editorial_chart_dir.name, f"editorial_{slide_index:02d}.png"),
                prev_sha256=prev_chart_sha256,
            )
            if chart_path:
                slide["chart_path"] = chart_path
                slide["visual_type"] = "chart"
                slide["composition"] = "chart_support"
                print(
                    f"[Editorial Chart] S{slide_index}｜"
                    f"{chart_spec.get('dataset')} / {chart_spec.get('chart_type')}｜{chart_path}"
                )
            prev_chart_sha256 = chart_sha256
        except Exception as error:
            print(f"[Editorial Chart] S{slide_index} 略過：{type(error).__name__}: {error}")
            prev_chart_sha256 = None
    if sdata.get("slide_count"):
        config["SLIDE_COUNT"] = int(sdata["slide_count"])

    # ── 4. 語音合成、簡報渲染與 FFmpeg 影音多工合成 ───────────
    print("[4/5] 渲染 1080p 主片與 9:16 Shorts 短片...")
    production_core = ProductionCore("daily", broll_engine=broll_engine)
    short_render_validation = {}
    short_render_status = {}
    short_video_path = production_core.render_optional_output(
        lambda: media_engine.render_short_video(
            sdata, mdata, config, production_core=production_core
        ),
        "short.mp4",
        "Daily Shorts",
        validate=lambda path: short_render_validation.update(
            result=_validate_video_output(path, "每日 Shorts", production_core)
        ),
        on_status=lambda payload: short_render_status.update(payload),
    )
    if short_video_path:
        print(f"[Shorts] 短片渲染完成：{short_video_path}")
        # Persist a stable artifact immediately. A later main-video QA failure
        # must not erase the independently completed Shorts deliverable.
        import shutil
        shutil.copyfile(short_video_path, "daily_short.mp4")
    else:
        short_render_status.setdefault("label", "Daily Shorts")
        short_render_status.setdefault("status", "failed_or_no_output")
        short_render_status.setdefault("reason", "No short_video_path returned")
    short_report = {
        "schema_version": 1,
        "pipeline": "daily",
        "main_render_completed": False,
        "main_render_status": "pending",
        "short_render": short_render_status,
        "short_validation": short_render_validation.get("result"),
        "publishable_short_file": bool(short_video_path and os.path.isfile(short_video_path)),
        # 第五輪：狀態必須真實、可供 QA gate 判讀。shorts_produced=false
        # 時 run 在下方明確失敗，不再報 success。
        "shorts_produced": bool(short_video_path and os.path.isfile(short_video_path)),
        "safety_check": _short_safety_check(short_render_status),
        "short_upload": {"status": "pending_main_render", "video_id": None},
    }
    def _write_short_report():
        with open("daily_shorts_status.json", "w", encoding="utf-8") as status_file:
            json.dump(short_report, status_file, ensure_ascii=False, indent=2)
            status_file.write("\n")
        print("[Daily Shorts Status] " + json.dumps(short_report, ensure_ascii=False))
    _write_short_report()

    try:
        main_render = media_engine.render_main_video(
            sdata, mdata, dca_data, chart_paths, config,
            production_core=production_core,
        )
        short_report["main_render_completed"] = True
        short_report["main_render_status"] = "passed"
        _write_short_report()
        # 正式產出三斷言（Mo 2026-12-16）：簡報技巧覆蓋率 100%、
        # 照片幕佔比上限、planner violations——正式模式擋公開
        # （只留預覽），test mode 只警告不擋驗收流程。
        _gate_reasons = list(
            main_render.get("presentation_gate_reasons") or [])
        if _gate_reasons:
            # 斷言擋的是「公開」：unlisted/private 是給 Mo 驗收的
            # 預覽上傳，擋掉只會讓驗收無片可看（2026-12-17 日報
            # 重跑被擋、Mo 等不到不公開連結）。public 才阻擋。
            if is_test or youtube_uploader.env_privacy_status() != "public":
                print("[Presentation Gate] 警告（公開時將阻擋，"
                      "不公開驗收上傳放行）："
                      + "；".join(_gate_reasons))
            else:
                publish_block_reasons.extend(
                    f"呈現斷言未過：{r}" for r in _gate_reasons)
                publish_blocked = True
                print("[Presentation Gate] 已阻擋 YouTube 上傳，只保留預覽："
                      + "；".join(_gate_reasons))
    except Exception as main_render_error:
        short_report["main_render_status"] = "failed"
        short_report["main_render_error"] = {
            "type": type(main_render_error).__name__,
            "message": str(main_render_error),
        }
        if short_video_path and os.path.isfile(short_video_path):
            try:
                if youtube_upload_enabled(default=True, test_mode=is_test) and not publish_blocked:
                    standalone_youtube = youtube_uploader.build_youtube_client()
                    standalone_description = with_reporting_disclaimer(
                        f"{today_str} 幣圈市場主題快訊。\n\n"
                        "本短片為獨立內容；今日主片尚未通過製作驗收，因此暫不提供主片連結。\n\n"
                        "本內容為公開資訊整理，不構成投資建議。加密貨幣波動劇烈，請審慎評估風險。\n"
                        "#Shorts #比特幣 #BTC #以太幣 #ETH #幣看深潛"
                    )
                    standalone_id = youtube_uploader.upload_short_video(
                        standalone_youtube,
                        short_path=short_video_path,
                        main_video_id=None,
                        cur_p=mdata["cur_p"],
                        fng_num=mdata["fng_num"],
                        today_str=today_str,
                        short_title=youtube_uploader.build_daily_short_title(sdata),
                        description=standalone_description,
                        max_duration_seconds=45.0,
                        asset="Daily Shorts（主片失敗時獨立發布）",
                        privacy_status=youtube_uploader.env_privacy_status(),
                    )
                    short_report["short_upload"] = {
                        "status": "uploaded_standalone", "video_id": standalone_id,
                        "reason": "main_render_failed",
                    }
                else:
                    short_report["short_upload"] = {
                        "status": "not_attempted_upload_disabled", "video_id": None,
                        "reason": ("[Publish Gate] " + "；".join(publish_block_reasons)) if publish_blocked
                        else "TEST_MODE 或 ENABLE_YOUTUBE_UPLOAD=false",
                    }
            except Exception as short_upload_error:
                short_report["short_upload"] = {
                    "status": "failed", "video_id": None,
                    "error": {"type": type(short_upload_error).__name__, "message": str(short_upload_error)},
                }
                print(
                    "::warning::Daily Shorts 已保留成品，但主片失敗後的獨立上傳也失敗："
                    f"{type(short_upload_error).__name__}: {short_upload_error}"
                )
        _write_short_report()
        raise
    finally:
        tech_chart_dir.cleanup()
        editorial_chart_dir.cleanup()


    # Both outputs are registered by their renderers; the core owns the episode aggregate.
    broll_report = production_core.write_broll_episode_report("daily_broll_manifest.json")
    production_core.write_broll_audit_report("daily_broll_audit.json", broll_report)
    broll_manifest = broll_report["source_assets"]
    broll_credits = _broll_attribution(broll_manifest)

    # 上傳前先確認主片與 Shorts 的影音檔案完整性；技術檔案不合格時禁止上傳。
    # 主片驗收為必要條件；Shorts 無產出時 run 在此明確失敗（第五輪，
    # run 49108840641：安全區驗收擋下出片後主流程仍走完、run 報 success），
    # 不再靜默略過後仍顯示 Success；狀態寫入 daily_shorts_status.json。
    render_validation = {
        "main": _validate_video_output(main_render.get("output_path"), "每日主片", production_core),
    }
    if short_video_path:
        render_validation["short"] = short_render_validation["result"]
    # Shorts 產出狀態要寫進主 manifest，讓 QA gate 看得到 Shorts 缺席：
    # 沒有成片時 shorts_produced=false，run 必須失敗，不能報 success
    # （run 49108840641：short_visual 僅 6.43s 無音軌，卻仍 success）。
    # short 渲染回傳的 shorts_produced／safety_check（Shorts 組保證真實狀態）
    # 優先採用；沒有時以實際檔案是否存在判定。
    if "shorts_produced" in short_render_status:
        shorts_produced = bool(short_render_status.get("shorts_produced"))
    else:
        shorts_produced = bool(short_video_path and os.path.isfile(short_video_path))
    shorts_status = {
        "shorts_produced": shorts_produced,
        "safety_check": short_render_status.get("safety_check"),
        "render_status": short_render_status.get("status"),
        "reason": short_render_status.get("reason"),
        "output_path": short_video_path,
    }
    short_report["shorts_produced"] = shorts_produced
    _write_short_report()
    # 將兩支實際成片的 ffprobe 結果回寫各自視覺報告及整集素材報告。
    production_core.audit_outputs(
        "main_broll_manifest.json",
        {"main": {"path": main_render.get("output_path"), "tolerance": 1.25}},
        shorts_status=shorts_status,
    )
    if short_video_path and os.path.exists("short_broll_manifest.json"):
        production_core.audit_outputs(
            "short_broll_manifest.json",
            {"short": {"path": short_video_path, "tolerance": 0.35}},
        )
    # The aggregate daily asset inventory has no single visual/narration timeline.
    # Main and Shorts have already been audited independently above; do not overwrite
    # their richer per-output QA records with a partial aggregate-manifest audit.
    # ── 5. 上傳 YouTube、發布留言與播放清單歸類 ───────────────
    # 標題／說明欄／Shorts 標題先在 QA 閘門前組好：測試模式要在閘門前
    # 預寫 publish_bundle.json（見下方），需要這些欄位。
    # audit_episode 只讀 sdata（見 daily_learner），移到閘門前後不影響內容。
    yt_title = sdata.get("yt_title") or main_render["video_title"]
    yt_highlights = sdata.get("yt_highlights") or []
    highlights_block = "\n".join(yt_highlights) if yt_highlights else ""
    # 章節只採用 renderer 依實際 TTS 時長算出的時間軸。
    # script_writer 的字數／固定字速估算會與動態語速後的真實音訊偏移，
    # 並可能讓說明欄第一個時間戳不是 00:00，導致 YouTube 不建立章節。
    yt_description = assemble_daily_description(
        highlights_block=highlights_block,
        broll_credits=broll_credits,
        v_desc=main_render["v_desc"],
    )
    short_title = youtube_uploader.build_daily_short_title(sdata)
    if is_test:
        # 測試模式預寫 publish_bundle.json（run 49093969374 教訓）：
        # QA 閘門失敗時流程在 require_publish_ready 中斷，根本走不到
        # 步驟 5 尾巴的 bundle，artifact 因此缺 publish_bundle.json，
        # 首評論模板無從驗收。預寫只產檔案、不觸發任何上傳／發佈
        #（build_daily_publish_bundle 只寫 publish_bundle.json），
        # 內容與正式模式同一份（差別只在主片連結是 PREVIEW_NO_UPLOAD）。
        # 只限測試模式：正式模式 QA 未過時不留 bundle，publish_youtube
        # 的「無 bundle＝禁止上傳」fail-closed 保護必須保留。
        # 預寫失敗只警告、不掩蓋 QA 閘門本身的裁決。
        try:
            _preview_comment = build_daily_first_comment(sdata, mdata, show_dca)
            build_daily_publish_bundle(
                main_render=main_render,
                short_video_path=short_video_path,
                yt_title=yt_title,
                yt_description=yt_description,
                short_title=short_title,
                first_comment=_preview_comment,
                main_video_id="PREVIEW_NO_UPLOAD",
                today_str=today_str,
                broll_credits=broll_credits,
            )
            # youtube_metadata.txt 同樣在 QA 閘門後的 else 分支才寫，QA 未過的
            # 測試 run artifact 也缺它（與 publish_bundle 同一問題）。
            # 與閘門後 else 分支同一寫法（主片、覆寫），內容與閘門通過的
            # 測試 run 完全相同；正式模式仍在閘門後覆寫。
            youtube_uploader._write_metadata("主片", yt_title, yt_description, "w")
        except Exception as bundle_error:
            print(
                "::warning::測試模式預寫 publish_bundle.json 失敗，"
                f"artifact 將缺首評論驗收檔：{type(bundle_error).__name__}: {bundle_error}"
            )
    require_publish_ready("production_qa_report.json", pipeline="daily",
                          privacy_status=youtube_uploader.env_privacy_status())
    # Shorts 無產出＝run 明確失敗（第五輪，run 49108840641）：安全區驗收
    # 失敗已被 render_optional_output 記進 short_render_status，這裡不再
    # 讓流程帶著 publishable_short_file=false 繼續上傳主片、最後報
    # success。先寫狀態檔（shorts_produced=false＋失敗原因），QA 組據此
    # 列為 hard failure；再拋錯中斷 run。主片成品仍在工作目錄，可供驗收。
    if not short_report.get("shorts_produced"):
        _write_short_report()
    require_shorts_produced(short_report)
    audit = daily_learner.audit_episode(sdata.get("full_script", ""), "subs.ass", is_test, sdata)
    # 內容品質警告與渲染完整性分開記錄；編輯警告不會阻擋已完整的影片產製。
    audit["render_status"] = "passed"
    audit["rendered_assets"] = render_validation

    # 首評論先算好：直接上傳與 bundle 共用同一則劇本數字首評論，
    # 不再讓上傳路徑各自用渲染時 mdata 重算（那正是上輪 +0.90% 的來源）。
    first_comment = build_daily_first_comment(sdata, mdata, show_dca)
    # 正式製片預設上傳；TEST_MODE 永遠只產生預覽，不觸發 YouTube OAuth 或上傳。
    # 發布閘門已阻擋（preview_only 或包裝／差異化檢查未通過）時同樣不上傳。
    enable_yt = youtube_upload_enabled(default=True, test_mode=is_test) and not publish_blocked
    upload_result = {}
    if enable_yt:
        print("[5/5] 上傳至 YouTube 並發布頻道互動...")
        youtube = youtube_uploader.build_youtube_client()
        upload_result = youtube_uploader.upload_episode_outputs(
            youtube,
            main_video_path=main_render["output_path"],
            thumb_path=main_render["thumb_path"],
            main_title=yt_title,
            main_description=yt_description,
            tags=["比特幣", "加密貨幣", "BTC", "ETH", "SOL", "技術分析", "均線", "RSI", "幣看深潛"],
            show_dca=show_dca,
            cur_p=mdata["cur_p"],
            btc_pct=mdata["btc_pct"],
            fng_num=mdata["fng_num"],
            is_test=is_test,
            short_video_path=short_video_path,
            short_title=short_title,
            today_str=today_str,
            short_description_suffix=broll_credits,
            short_max_duration_seconds=45.0,
            short_asset="Daily Shorts",
            engagement_comment=first_comment,
            privacy_status=youtube_uploader.env_privacy_status(),
        )
        main_video_id = upload_result["main_video_id"]
    else:
        if publish_blocked:
            print("[5/5] [Publish Gate] 已阻擋 YouTube 上傳，只保留成片供 GitHub Releases 預覽："
                  + "；".join(publish_block_reasons))
        else:
            print("[5/5] ENABLE_YOUTUBE_UPLOAD!=true，完全跳過 YouTube 授權與上傳，保留成片供 GitHub Releases 預覽。")
        main_video_id = "PREVIEW_NO_UPLOAD"
        youtube_uploader._write_metadata("主片", yt_title, yt_description, "w")

    # 把最後的 YouTube 上傳結果回寫同一份 Shorts 狀態報告，區分「未渲染」與「未上傳」。
    if enable_yt:
        short_uploaded = bool(upload_result.get("short_uploaded"))
        short_upload_status = {
            "status": "uploaded" if short_uploaded else (
                "not_attempted_no_valid_render" if not short_video_path else "failed_or_skipped"
            ),
            "video_id": upload_result.get("short_video_id"),
            "error": upload_result.get("short_upload_error"),
            "reason": None if short_uploaded else (
                "沒有合格的短影音成品" if not short_video_path
                else "YouTube uploader 回傳 short_uploaded=false；請查看 Daily Shorts 上傳警告"
            ),
        }
    else:
        short_upload_status = {
            "status": "not_attempted_upload_disabled",
            "video_id": None,
            "reason": ("[Publish Gate] " + "；".join(publish_block_reasons)) if publish_blocked
            else "TEST_MODE 或 ENABLE_YOUTUBE_UPLOAD=false",
        }
    short_report["short_upload"] = short_upload_status
    with open("daily_shorts_status.json", "w", encoding="utf-8") as status_file:
        json.dump(short_report, status_file, ensure_ascii=False, indent=2)
        status_file.write("\n")
    print("[Daily Shorts Upload Status] " + json.dumps(short_upload_status, ensure_ascii=False))

    # 輸出標準化發佈清單，供雲端一鍵發佈腳本（publish_preview_to_youtube.py）使用。
    # 測試模式已在 QA 閘門前預寫過一次（內容相同，主片連結同為
    # PREVIEW_NO_UPLOAD）；正式模式在此以真實影片 ID 覆寫。
    build_daily_publish_bundle(
        main_render=main_render,
        short_video_path=short_video_path,
        yt_title=yt_title,
        yt_description=yt_description,
        short_title=short_title,
        first_comment=first_comment,
        main_video_id=main_video_id,
        today_str=today_str,
        broll_credits=broll_credits,
    )

    # 確保產出標準預覽檔名供 GitHub Releases 發布
    import shutil
    if os.path.exists(main_render["output_path"]):
        shutil.copyfile(main_render["output_path"], "daily_main.mp4")
    if short_video_path and os.path.exists(short_video_path):
        shutil.copyfile(short_video_path, "daily_short.mp4")
    if os.path.exists(main_render["thumb_path"]):
        shutil.copyfile(main_render["thumb_path"], "daily_thumb.jpg")

    daily_learner.archive_episode(
        is_test=is_test,
        upload_id=main_video_id,
        mdata=mdata,
        sdata=sdata,
        audit=audit,
    )
    print("=== 全流程執行完畢！ ===")


if __name__ == "__main__":
    main()
