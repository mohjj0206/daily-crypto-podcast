"""每日主影片的腳本時間軸、旁白、投影片與成片合成。"""

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
from contextlib import nullcontext

from media.production_telemetry import record_stage
from media.card_text_budget import SlideBudgetSkipped
from scripts.notebooklm_studio import write_visual_usage_report
from media.tts import DAILY_TTS_PROFILE

from media.ffmpeg_utils import verify_media_output
from media.episode_assembly import assemble_episode_segments
from media.branding import DAILY_INTRO_SECONDS, HOOK_CARD_SECONDS, insert_clip_at_offset, opening_plan, ENDING_CTA_TITLE, build_intro_animation_filter, ensure_voice_subscribe_cta, create_intro_frame, hook_card_title, prepare_intro_audio, probe_video_frame_count, render_intro_with_hook_card
from media.timeline import NarrationTimeline
from media.subtitles import allocate_single_line_caption_events, build_caption_lines, clean_caption_text, split_caption_by_pixel_width, split_caption_sentences, validate_caption_timeline, validate_caption_widths
from media.slide_motion import (
    infer_transition_relation, resolve_slide_motion, resolve_slide_transition)
from media.production_core import ProductionCore
from media.production_plan import ProductionPlan
from media.broll_query import build_search_queries
from scripts.mini_story_checkpoint import StoryCheckpoint


def _bgm_credit():
    """背景音樂授權標示（CC BY 需署名）；無自訂墊音時回空字串。"""
    try:
        from media.audio import bgm_attribution_text
        return bgm_attribution_text()
    except Exception:
        return ""


def _daily_coin_context(title, body):
    """Only show coin marks when a specific asset is central to this slide."""
    title_text = str(title or "").upper()
    body_text = str(body or "").upper()
    assets = (
        ("BTC", r"\bBTC\b|比特幣"),
        ("ETH", r"\bETH\b|以太坊|以太幣"),
        ("SOL", r"\bSOL\b|SOLANA"),
        ("XRP", r"\bXRP\b|瑞波"),
        ("ADA", r"\bADA\b|CARDANO|艾達"),
        ("BNB", r"\bBNB\b|幣安幣"),
    )
    selected = [
        ticker for ticker, pattern in assets
        if re.search(pattern, title_text, re.IGNORECASE)
    ]
    if not selected:
        selected = [
            ticker for ticker, pattern in assets
            if len(re.findall(pattern, body_text, re.IGNORECASE)) >= 2
        ]
    return " ".join(selected[:2])


def _verify_rendered_video_duration(video_path, expected_duration, tolerance=1.25):
    """Backward-compatible wrapper for final MP4 stream and timeline validation."""
    return verify_media_output(
        video_path, expected_duration=expected_duration, tolerance=tolerance
    )


# 預算降級狀態集合（run 49124385830 教訓）：repaired／skipped 才算降級。
# not_checked 是「預算結論沒有量測支撐」（遙測 0 元素），不是降級——不計入
# 連續降級計數，但它也中斷連續降級鏈（既非 ok 也非降級，連續性無法成立）；
# 只有 ok 能把計數歸零後重新累計，not_checked 同樣歸零。
BUDGET_DEGRADED_STATUSES = frozenset({"repaired", "skipped"})


def _track_consecutive_budget_degraded(count, budget_status):
    """預算降級連續計數：回傳 (new_count, should_fail_run)。

    repaired／skipped 計入連續降級，連續 ≥3 張回傳 should_fail_run=True；
    ok 或 not_checked 把計數歸零。主迴圈與測試共用同一份邏輯，不得各自重寫
    計數規則（否則演練驗的不是主迴圈跑的規則）。
    """
    if str(budget_status or "ok") in BUDGET_DEGRADED_STATUSES:
        count = int(count or 0) + 1
        return count, count >= 3
    return 0, False


def _write_slide_budget_placeholder(idx, duration, frame_count, title, audit_path, reason):
    """單張投影片預算修復失敗時的佔位頁：深底靜幀＋skip audit row。

    佔位影片維持正確解析度／幀數／時長（無聲），讓後續組裝與逐頁 audit 完整性
    檢查繼續通過；該頁內容缺失以 budget_status=skipped 如實記錄，不靜默。
    回傳佔位影片路徑（與正常頁同名 p{idx}.mp4）。
    """
    output_path = "p{}.mp4".format(int(idx))
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i",
            "color=c=0x1a2c47:s=1920x1080:r=30:d={:.3f}".format(max(0.1, float(duration))),
            "-frames:v", str(max(1, int(frame_count))),
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path,
        ],
        check=True, capture_output=True, timeout=120,
    )
    skip_row = {
        "slide": int(idx),
        "passed": False,
        # 佔位影片沒有真實版面幾何可量測：layout_check 明確標 not_checked，
        # 不得讓「沒量到」在下游被讀成通過（Daily 第五輪驗收 run 49131675876）。
        "layout_check": "not_checked",
        "layout_check_reason": "佔位影片無真實版面幾何可量測",
        "renderer": "revideo",
        "renderer_version": "budget-placeholder",
        "layout": "skipped",
        "title": str(title or ""),
        "media_role": "native",
        "budget_status": "skipped",
        "budget_actions": [str(reason or "")],
        "slide_metadata": {
            "effective_layout": "skipped", "renderer": "revideo",
            "title": str(title or ""),
        },
        "text_layout": {
            "layout": "skipped", "elements": [], "element_count": 0,
            "overlap_count": 0,
            "empty_required_content": ["slide_skipped_budget_repair_failed"],
            "overflow_findings": [], "small_text_count": 0,
            "low_contrast_count": 0, "unknown_contrast_count": 0,
        },
        "resolution": "1920x1080",
        "duration_seconds": round(float(duration), 3),
        "frame_count": max(1, int(frame_count)),
    }
    with open(audit_path, "a", encoding="utf-8") as audit_file:
        audit_file.write(json.dumps(skip_row, ensure_ascii=False) + "\n")
    return output_path


def _embed_chapters_and_revalidate(production_core, video_path, chapter_entries, expected_duration, label="Daily Main"):
    """章節內嵌後重新驗收並更新登記。

    章節內嵌（-c copy 重混）會就地改寫 output.mp4，母帶驗收登記的檔案
    大小/mtime 隨即失效；run 49090080339 因此在上傳前最終驗收被
    get_output_validation 拒絕（Validated output changed after acceptance）。
    內嵌成功後重新驗收並更新登記，讓後續驗收比對的是含章節的最終成品；
    重新驗收失敗就拋錯、讓渲染失敗（成品真的不合時間軸）。內嵌失敗時
    檔案未變，原登記仍有效，回傳 False。
    """
    from media.audio import embed_chapters_into_mp4 as _embed_chapters

    try:
        chapter_mux = _embed_chapters(video_path, chapter_entries)
    except Exception as error:
        print(f"[Chapters] 警告：章節內嵌失敗：{error}，描述欄章節仍有效。")
        return False
    print(f"[Chapters] 內嵌章節進 mp4：{chapter_mux}")
    if chapter_mux.get("status") != "ok":
        print(f"[Chapters] 警告：章節未寫進 mp4（{chapter_mux.get('reason')}），描述欄章節仍有效。")
        return False
    production_core.validate_output(
        video_path, label, expected_duration=expected_duration
    )
    print("[Chapters] 章節內嵌後已重新驗收並更新登記。")
    return True



def _resolve_daily_broll_query(planned_item, title, body, layout, presentation):
    """Prefer a valid authored visual query; otherwise rebuild it from the full scene narration."""
    planned_item = planned_item if isinstance(planned_item, dict) else {}
    dialogue = planned_item.get("dialogue") or planned_item.get("narration") or ""
    if isinstance(dialogue, (list, tuple)):
        dialogue = " ".join(
            str(item.get("text") or "") if isinstance(item, dict)
            else str(item[-1] or "") if isinstance(item, (list, tuple)) and item
            else str(item or "")
            for item in dialogue
        )
    scene_body = " ".join(part for part in (str(body or ""), str(dialogue or "")) if part.strip())
    authored_query = str(
        planned_item.get("visual_query") or planned_item.get("broll_query") or ""
    ).strip()
    contextual_query = str(presentation.assign_broll_query({
        "title": title, "body": scene_body, "layout": layout,
        "role": planned_item.get("role", ""),
    }) or "").strip()
    # LLM-authored queries in the latest Daily run repeatedly collapsed to
    # generic "financial market chart" footage. Prefer the title/narration-derived
    # scene query; retain authored wording only as a secondary fallback.
    def query_specificity(value):
        generic = {
            "financial", "market", "markets", "chart", "crypto", "cryptocurrency",
            "bitcoin", "blockchain", "trading", "technology", "digital", "asset",
            "assets", "global", "finance", "stock", "exchange", "desk", "monitor",
            "monitors", "ticker", "trader", "computer", "screen", "screens",
            "wall", "street", "peaceful", "calm", "home", "relaxing", "market", "chart",
        }
        terms = set(re.findall(r"[a-z0-9]+", str(value or "").lower()))
        return len(terms - generic)

    candidates = sorted(
        [
            candidate for candidate in (contextual_query, authored_query)
            if candidate and query_specificity(candidate) >= 2
        ],
        key=lambda value: (query_specificity(value), value == contextual_query),
        reverse=True,
    )
    title_text = str(title or "")
    seen = set()
    for candidate_index, candidate in enumerate(candidates):
        key = candidate.casefold()
        if not candidate or key in seen:
            continue
        seen.add(key)
        # Chinese prose can trigger unrelated translated expansion rules (e.g. 質押
        # becoming corporate-finance footage). Treat CJK query text as invalid.
        if re.search(r"[\u3400-\u9fff\uf900-\ufaff]", candidate):
            continue
        # A specific slide title is a stronger topic signal than a long narration
        # body. Reject an authored query when it contradicts that title, then use
        # the deterministic title+narration query below.
        title_topic_contracts = (
            (r"槓桿|清算|爆倉|保證金", r"loan|lending|collateral|liquidation|margin|leveraged|derivatives"),
            (r"抵押|借款|貸款|質押借款", r"loan|lending|collateral"),
            (r"挖礦|礦工|算力|礦場", r"mining|miner|hashrate"),
        )
        if any(
            re.search(title_pattern, title_text)
            and not re.search(query_pattern, candidate, re.IGNORECASE)
            for title_pattern, query_pattern in title_topic_contracts
        ):
            continue
        queries = build_search_queries(candidate, max_queries=6)
        if queries:
            return ", ".join(queries[:4])
    return ""


# 現價必須認中文寫法（劇本常寫「比特幣站回47,795美元」而非「BTC 47,795美元」），
# 且要搜全部投影片（價格不一定在第 1 頁），不能只看 slides[0]。
_SCRIPT_PRICE_RE = re.compile(
    r"(?:BTC|比特幣|現價|站回|收回|報價|報收|來到|現在|目前)[^0-9]{0,8}([\d,]+(?:\.\d+)?)\s*(?:美元|USD)",
    re.IGNORECASE,
)
_SCRIPT_PCT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*%")
# 恐貪寫法多變：「恐懼貪婪指數7」「恐懼貪婪指數 7」「恐懼與貪婪指數今天只有7」、
# 「恐慌貪婪指數7」（恐慌／恐懼兩種寫法都常見）。標籤與數字之間可能隔著
# 「指數」「今天只有」等詞（2026-12-13：舊正則要求數字緊貼「恐懼貪婪」，
# 「恐懼貪婪指數7」抓不到，回 None）。
_SCRIPT_FNG_RE = re.compile(
    # 「指數12月23日是10」必須先吃掉日期，否則誤抓「12月」的 12
    # （2026-12-24 hook卡/縮圖寫12、旁白10 的根因）。
    r"恐[懼慌][與]?貪婪(?:指數)?\s*(?:\d{1,2}月\d{1,2}日)?\s*"
    r"(?:是|為|只剩|只有|僅剩|僅|剩|今天只有|目前)?\s*(\d{1,3})"
    r"|FNG[^0-9]{0,8}(\d{1,3})",
    re.IGNORECASE,
)


# % 數字的語意線索（run 49131675876 根因：_SCRIPT_PCT_RE 只抓數字不看語意，
# 「近30日現貨成交量激增 52.65%」被當成 24H 漲幅，四處模板跟著錯）。
# 分類只看 % 前後 40 字內的線索；成交量線索優先於漲跌線索（同一句可同時
# 提到成交量與價格，例如「成交量激增 52.65%，價格卻下跌了 27.20%」）。
_VOLUME_CUES = ("成交量", "現貨成交", "交易量", "放量", "換手")
_PRICE_CUES = ("漲跌", "漲幅", "跌幅", "價格變化", "收漲", "收跌", "上漲", "下跌", "漲", "跌")
_PERIOD_24H_RE = re.compile(r"24\s*(?:小時|H|hr)")
_PERIOD_DAYS_RE = re.compile(r"近\s*(\d+)\s*日")


def _classify_script_percent(text, match):
    """給劇本裡抓到的 % 數字貼語意標籤。回傳 TaggedPercent；
    數字本身解析失敗回 None；線索不足時 kind 為 unknown（呼叫端跳過，
    絕不預設它是漲幅）。"""
    from scripts.formatting import (
        PCT_KIND_PRICE_CHANGE_24H,
        PCT_KIND_SPOT_VOLUME_CHANGE,
        PCT_KIND_UNKNOWN,
        TaggedPercent,
    )

    try:
        value = float(match.group(1))
    except ValueError:
        return None
    start, end = match.span()
    window_before = text[max(0, start - 40):start]
    window_after = text[end:end + 12]
    window = window_before + match.group(0) + window_after
    # 1. 成交量語意：% 緊鄰成交量表述。
    if any(cue in window for cue in _VOLUME_CUES):
        days = _PERIOD_DAYS_RE.search(window_before)
        if _PERIOD_24H_RE.search(window_before):
            label = "24H現貨成交量"
        elif days:
            label = f"近{days.group(1)}日現貨成交量"
        else:
            label = "現貨成交量"
        return TaggedPercent(value, PCT_KIND_SPOT_VOLUME_CHANGE, label)
    # 2. 歷史約定：% 緊貼在現價後的括號內（「47,795美元（+2.82%）」），
    # 視為 24H 漲跌。只認「美元／USD→左括號→%」之間無其他文字的寫法。
    if re.search(r"(?:美元|USD)\s*[（(]\s*[+-]?$", window_before):
        return TaggedPercent(value, PCT_KIND_PRICE_CHANGE_24H, "24H")
    # 2.5 明確帶符號且標 24 小時（「44,826美元（24小時-4.39%）」）：
    # 符號本身就是方向，不需漲跌字；舊邏輯因無漲跌字判 unknown 跳過，
    # 後面抓到口播「跌4.39%」無符號正數，縮圖/說明符號反轉
    # （2026-12-22 日報實例，12-21 說明欄同型）。
    if match.group(1)[:1] in "+-" and _PERIOD_24H_RE.search(window_before):
        return TaggedPercent(value, PCT_KIND_PRICE_CHANGE_24H, "24H")
    # 3. 價格漲跌語意：% 緊鄰漲跌表述。
    if any(cue in window for cue in _PRICE_CUES):
        # 無符號數字方向由最近的漲/跌字決定（「24小時跌4.39%」是 -4.39）。
        if match.group(1)[:1] not in "+-":
            if window_before.rfind("跌") > window_before.rfind("漲"):
                value = -abs(value)
        if _PERIOD_24H_RE.search(window_before):
            label = "24H"
        else:
            days = _PERIOD_DAYS_RE.search(window_before)
            label = f"近{days.group(1)}日價格" if days else "24H"
        return TaggedPercent(value, PCT_KIND_PRICE_CHANGE_24H, label)
    return TaggedPercent(value, PCT_KIND_UNKNOWN, "")


def _find_tagged_percent(text, start, end):
    """在 text[start:end] 內依序找第一個「可分類」的 % 數字。
    語意不明（unknown）的 % 直接跳過，不回傳——模板不得預設它是漲幅；
    全部不明時回 None。"""
    from scripts.formatting import PCT_KIND_UNKNOWN

    for match in _SCRIPT_PCT_RE.finditer(text, start, end):
        tagged = _classify_script_percent(text, match)
        if tagged is None or tagged.kind == PCT_KIND_UNKNOWN:
            continue
        return tagged
    return None


def _script_search_texts(sdata):
    """劇本全部可搜文字：每張投影片的標題＋內文，後面接全稿。"""
    sdata = sdata if isinstance(sdata, dict) else {}
    texts = []
    slides = sdata.get("visual_slides")
    if not isinstance(slides, list):
        slides = sdata.get("slides")
    if isinstance(slides, list):
        for slide in slides:
            if not isinstance(slide, dict):
                continue
            texts.append(" ".join(
                str(slide.get(key) or "") for key in ("title", "body")
            ))
    full_script = str(sdata.get("full_script") or "")
    if full_script:
        texts.append(full_script)
    return texts


def _is_btc_spot_fact_entity(entity):
    """facts 實體是否為 BTC 現價（2026-12-26 教訓）：劇本寫的是
    「BTC現價約」，精確比對「BTC現價」漏認，包裝退回口播正則抓到
    Zcash 806。正規化去空白與尾綴「約」後只認 BTC現價／比特幣現價，
    盤中最高／成本／結算等其他 BTC 價格實體一律不認。"""
    normalized = "".join(str(entity or "").split()).replace("　", "")
    while normalized.endswith("約"):
        normalized = normalized[:-1]
    return normalized in ("BTC現價", "比特幣現價")


def script_market_numbers_tagged(sdata, mdata=None):
    """單一事實來源（2026-12-13 修復 B 輪開場價格自相矛盾）：
    Hook 卡、縮圖數據條與首評論的 BTC 現價／漲跌／恐懼貪婪一律取劇本
    （旁白唸的同一組數字），絕不能用渲染時重抓的 mdata。同一支影片只能有
    一組現價。劇本裡找不到現價時直接 raise（大聲失敗），不再靜默退回
    渲染時市場數據——靜默退回就是 49065438435 出現 $47,912 vs $47,795
    兩個現價的根因。漲跌／恐貪找不到時回 None（呼叫端顯示「資料未取得」，
    不拿渲染時數字湊）。
    回傳 (price_value, tagged_pct, fng_num)：tagged_pct 是 TaggedPercent
    （帶 kind／label 語意標籤），找不到可分類的 % 時為 None。
    run 49131675876 教訓：舊版只回裸數字，模板一律當成 24H 漲幅，
    「近30日現貨成交量激增 52.65%」就被四處寫成 BTC 漲幅。
    """
    # 結構化 facts 優先（2026-12-25 日報）：第一張投影片標題
    # 「比特幣昨天衝到49,975美元」被正則誤抓成現價，縮圖／說明欄／
    # hook 卡寫 BTC $49,975（24H +0.00%），口播現價卻是 48,346
    # ＋2.6%。facts 有 BTC 現價／24 小時漲幅就以它為單一事實來源。
    _facts = (sdata or {}).get("facts") if isinstance(sdata, dict) else None
    _fact_price = _fact_pct = None
    for _fact in _facts or []:
        if not isinstance(_fact, dict):
            continue
        _entity = str(_fact.get("entity") or "")
        _value = _fact.get("value")
        if not isinstance(_value, (int, float)) or isinstance(_value, bool):
            continue
        if _is_btc_spot_fact_entity(_entity):
            _fact_price = float(_value)
        elif "".join(_entity.split()).startswith("BTC") and "24小時漲" in _entity:
            _fact_pct = float(_value)
    # 2026-12-26 日報教訓：facts 把 Zcash 現價 806 誤標成「BTC現價」，
    # 縮圖／說明欄／首評論全寫 BTC $806，口播 BTC 是 49,400。facts
    # 現價必須與口播裡的 BTC 價位同量級（差 25% 內）才採信；對不上
    # 就丟棄該 fact，退回下方口播正則，絕不讓誤標數字上包裝。
    if _fact_price is not None:
        _btc_candidates = []
        for _text in _script_search_texts(sdata):
            for _m in _SCRIPT_PRICE_RE.finditer(_text):
                _ctx = _text[max(0, _m.start() - 6):_m.end()]
                if any(cue in _ctx for cue in ("衝到", "摸到", "最高", "盤中高", "高點")):
                    continue
                try:
                    _v = float(_m.group(1).replace(",", ""))
                except ValueError:
                    continue
                if _v >= 10000:
                    _btc_candidates.append(_v)
        if _btc_candidates and not any(
                abs(_fact_price - _v) <= 0.25 * _v for _v in _btc_candidates):
            print(f"[Packaging] facts BTC現價 {_fact_price:g} 與口播 BTC "
                  f"價位 {_btc_candidates[:3]} 差異過大，疑似誤標其他幣，"
                  "丟棄改用口播現價。")
            _fact_price = None
    if _fact_price is not None:
        from scripts.formatting import PCT_KIND_PRICE_CHANGE_24H, TaggedPercent
        _tagged = (TaggedPercent(_fact_pct, PCT_KIND_PRICE_CHANGE_24H, "24H")
                   if _fact_pct is not None else None)
        _fng = None
        for _text in _script_search_texts(sdata):
            _m = _SCRIPT_FNG_RE.search(_text)
            if _m:
                try:
                    _c = int(_m.group(1) or _m.group(2))
                except (TypeError, ValueError):
                    continue
                if 0 <= _c <= 100:
                    _fng = _c
                    break
        return _fact_price, _tagged, _fng
    texts = _script_search_texts(sdata)
    price_value, fng_num = None, None
    price_match = None
    price_text = None
    # 同量級守衛（2026-12-26）：投影片 body 已被抽樣改寫、49,400 句
    # 被跳過時，正則第一個命中是 Zcash「現在約806美元」。先掃全稿
    # BTC 量級價位（>=10,000）取中位數當基準，候選與基準差 >25%
    # 跳過，防抓其他幣現價當 BTC。
    _btc_levels = []
    for _text in texts:
        for _m in _SCRIPT_PRICE_RE.finditer(_text):
            _ctx = _text[max(0, _m.start() - 6):_m.end()]
            if any(cue in _ctx for cue in
                   ("衝到", "摸到", "最高", "盤中高", "高點")):
                continue
            try:
                _v = float(_m.group(1).replace(",", ""))
            except ValueError:
                continue
            if _v >= 10000:
                _btc_levels.append(_v)
    _btc_ref = None
    if _btc_levels:
        _sorted = sorted(_btc_levels)
        _btc_ref = _sorted[len(_sorted) // 2]
    for text in texts:
        for match in _SCRIPT_PRICE_RE.finditer(text):
            # 衝到／摸到／最高／盤中高是高點不是現價，跳過找下一個。
            _context = text[max(0, match.start() - 6):match.end()]
            if any(cue in _context for cue in
                   ("衝到", "摸到", "最高", "盤中高", "高點")):
                continue
            try:
                candidate = float(match.group(1).replace(",", ""))
            except ValueError:
                continue
            if _btc_ref is not None and abs(candidate - _btc_ref) > 0.25 * _btc_ref:
                print(f"[Packaging] 口播候選價 {candidate:g} 與全稿 BTC "
                      f"價位 {_btc_ref:g} 差異過大，疑似其他幣，跳過。")
                continue
            price_value, price_match, price_text = candidate, match, text
            break
        if price_value is not None:
            break
    if price_value is None:
        raise RuntimeError(
            "劇本未提供 BTC 現價（Hook／縮圖／首評論無法與口播同步）："
            "請確認劇本標題或內文含有「比特幣站回47,795美元」這類寫法，"
            "不要用渲染時市場數據代替。"
        )
    # 漲跌必須是「現價附近」的那個 %（同一句，如「47,795美元（+2.82%）」），
    # 不能隨便抓全稿第一個 %（可能是別的指標）。先在現價後 80 字內找，
    # 找不到再掃全部文字；語意不明（unknown）的 % 跳過不取，絕不預設漲幅。
    tagged_pct = None
    if price_match is not None and price_text:
        tagged_pct = _find_tagged_percent(
            price_text, price_match.end(), price_match.end() + 80
        )
    if tagged_pct is None:
        for text in texts:
            tagged_pct = _find_tagged_percent(text, 0, len(text))
            if tagged_pct is not None:
                break
    for text in texts:
        fng_match = _SCRIPT_FNG_RE.search(text)
        if fng_match:
            matched = fng_match.group(1) or fng_match.group(2)
            try:
                candidate_fng = int(matched)
            except (TypeError, ValueError):
                candidate_fng = None
            # 恐貪指數合理範圍 0–100；超出就當成誤抓（例如年份），繼續往下找。
            if candidate_fng is not None and 0 <= candidate_fng <= 100:
                fng_num = candidate_fng
                break
    return price_value, tagged_pct, fng_num


def script_market_numbers(sdata, mdata=None):
    """舊 3-tuple 介面（保留給舊測試／舊呼叫端）：
    pct 只在語意是 24H 價格漲跌時回數值；成交量增幅／語意不明時回 None，
    呼叫端不得再把它當漲幅用。新程式請用 script_market_numbers_tagged。"""
    from scripts.formatting import PCT_KIND_PRICE_CHANGE_24H

    price_value, tagged_pct, fng_num = script_market_numbers_tagged(sdata, mdata)
    pct_value = (
        tagged_pct.value
        if tagged_pct is not None and tagged_pct.kind == PCT_KIND_PRICE_CHANGE_24H
        else None
    )
    return price_value, pct_value, fng_num


def build_hook_stat_line(price_text, pct_value, fng_num):
    """Hook 卡數據行（價格／漲跌／恐貪），與說明欄數據塊、縮圖數據條、
    首評論共用同一組帶標籤數字（四處一致的單一出口）。
    成交量增幅不寫進價格括號，改以「・近30日現貨成交量 +52.65%」並列；
    語意不明時只寫價格，不斷言漲跌。price_text 是已格式化的現價
    （例如 "$47,758"），pct_value 是 TaggedPercent／裸 float／None。"""
    from scripts.formatting import (
        PCT_KIND_SPOT_VOLUME_CHANGE,
        normalize_pct_arg,
    )

    tagged = normalize_pct_arg(pct_value)
    parts = []
    if price_text:
        if tagged is not None and tagged.kind == PCT_KIND_SPOT_VOLUME_CHANGE:
            parts.append(f"BTC {price_text}")
            parts.append(tagged.display_text())
        elif tagged is not None:
            parts.append(f"BTC {price_text}（{tagged.signed_text}）")
        else:
            parts.append(f"BTC {price_text}")
    if isinstance(fng_num, (int, float)):
        parts.append(f"恐慌貪婪 {int(fng_num)}")
    return "・".join(parts)


def _final_spoken_chars(dialogues):
    """最終實際口播字數：spoken_char_count 計全部對話。

    與劇本階段的 spoken_chars 差別在於此處的 dialogues 已含渲染器補的
    結尾致意句（見 render_main_video），且同一函式也是驗收重算的口徑。
    """
    from scripts.content_integrity import dialogue_char_count

    return dialogue_char_count(dialogues)


def build_daily_description(*, today_str, slide_count, chapter_lines,
                            price_value, pct_value, fng_num):
    """每日主片說明欄（v_desc）：數據塊與口播同一數字源。

    run 49108840641 教訓：說明欄曾寫 mdata 渲染時數字 BTC $47,641／
    ETH $1,469（+0.26%），與口播／標題／首評論的 $47,795／$1,463
    （+1.84%）矛盾；ETH／均線／RSI 在整個 artifact 內無來源。從此
    說明欄數據只取 script_market_numbers 的劇本數字（BTC 現價／24H
    漲跌／恐貪）；劇本沒有 ETH 價格，ETH 數據塊直接刪除，不拿渲染時
    數字湊。DCA／定投／帳本一律不寫（Mo 2026-12-12 決定：ledger 不用）。
    呼叫端傳入的必須已是劇本數字——本函式不讀 mdata。
    pct_value 是 TaggedPercent／裸 float／None：24H 價格漲跌寫
    「BTC 現價：$47,795（24H +2.82%）」；成交量增幅寫
    「BTC 現價：$47,758 • 近30日現貨成交量 +52.65%」，絕不把成交量
    增幅寫進價格括號、絕不標 24H；語意不明時只寫現價。
    章節宣稱只取 chapter_lines 本身的實際章數（單一來源）：圖卡不保證
    每張都有章節邊界——與前一章間隔未滿 10 秒的圖卡（含續頁）併入前
    一章（YouTube 章節最短 10 秒；run 49162120923：28 張圖卡只有
    20 張建邊界，舊文案卻宣稱「依28張圖卡時間對齊」，與實際不符）。
    slide_count 僅保留參數相容，不再用來宣稱對齊張數。
    """
    from scripts.formatting import (
        PCT_KIND_SPOT_VOLUME_CHANGE,
        format_usd,
        normalize_pct_arg,
    )

    tagged = normalize_pct_arg(pct_value)
    if tagged is not None:
        if tagged.kind == PCT_KIND_SPOT_VOLUME_CHANGE:
            btc_line = (
                f"BTC 現價：{format_usd(price_value)}"
                f" • {tagged.display_text()}"
            )
        else:
            btc_line = (
                f"BTC 現價：{format_usd(price_value)}"
                f"（24H {tagged.signed_text}）"
            )
    else:
        btc_line = f"BTC 現價：{format_usd(price_value)}"
    if fng_num is not None:
        btc_line += f" • 恐懼貪婪指數 {fng_num}"
    chapter_count = len([
        line for line in str(chapter_lines or "").splitlines() if line.strip()
    ])
    return (
        f"歡迎收聽【幣看深潛｜每日晨報】！本集由「以太喵」與「比特汪」以報導與整理研究新聞的角色，為您彙整 {today_str} 最新市場指標與網路公開重點議題，"
        f"帶你透過多空理性打折視角掌握幣圈脈動！本內容為教育與研究整理，不構成投資建議；數據來自公開來源，請自行查核。頻道以長期持有為核心，不鼓勵盲目短線或高槓桿交易。\n\n"
        f"⏱️ 本集簡報章節（共{chapter_count}章，依圖卡開頭時間對齊；與前一章間隔未滿10秒的圖卡會併入前一章）：\n{chapter_lines}\n\n"
        f"📊 本集數據（與口播一致）：\n{btc_line}\n\n"
        f"⚠️ 免責聲明：\n本頻道所有內容均為網路公開資訊與市場數據整理分享，不構成任何形式之投資建議或買賣邀約。加密貨幣市場波動劇烈，投資前請務必自行研究並審慎評估風險。\n\n"
        f"#比特幣 #加密貨幣 #區塊鏈 #BTC #ETH #SOL #技術分析 #均線 #RSI #恐慌指數 #幣看深潛"
        f"{_bgm_credit()}"
    )


def select_daily_chapter_indexes(slide_start_times, slide_titles, slide_count,
                                 *, has_intro_video, intro_animation_duration):
    """依投影片開頭選章節邊界（YouTube 章節最短 10 秒）。

    一般規則：與上一章間隔 ≥10 秒才設邊界。但上一章若是（續）頁、而
    新卡是新主題，上一章必須讓位：把（續）頁併回前一章（續頁本就屬於
    前一主題），新主題卡開頭一定要有邊界——否則整張新卡的內容會被包進
    前一張（續）章節（run 49108840641：92.352s「恐懼貪婪指數7」、
    166.56s「錢週一到週三進」無邊界）。讓位後新章與再前一章仍須 ≥10
    秒，否則維持原狀，不製造更短的章節；00:00 首章永遠不讓位。
    回傳 chapter_indexes（投影片編號清單，含第 1 張）。
    """
    chapter_indexes = [1] if has_intro_video else []

    def _title(number):
        try:
            return str(slide_titles[number - 1] or "")
        except (IndexError, TypeError):
            return ""

    for slide_number in range(2, slide_count + 1):
        start = slide_start_times[slide_number]
        previous_start = (
            slide_start_times[chapter_indexes[-1]] if chapter_indexes else 0.0
        )
        if round(start) - round(previous_start) >= 10:
            chapter_indexes.append(slide_number)
            continue
        title = _title(slide_number)
        if title.endswith("（續）") or not chapter_indexes:
            continue
        last_title = _title(chapter_indexes[-1])
        if not last_title.endswith("（續）"):
            continue
        if len(chapter_indexes) >= 2:
            before_last_start = slide_start_times[chapter_indexes[-2]]
        elif has_intro_video:
            before_last_start = intro_animation_duration
        else:
            before_last_start = 0.0
        if round(start) - round(before_last_start) < 10:
            continue
        chapter_indexes[-1] = slide_number
    return chapter_indexes


# 章節標題是公開文字（說明欄／bundle／mp4 內嵌三處共用）：內部節目名
# 不得外露（Mo 2026-12-12：「Mini Story」是內部名稱，公開名「幣圈小
# 故事」），投影片代號（SLIDE_3／段落 3）也不是觀眾看得懂的標題。
_PUBLIC_CHAPTER_TITLE_REPLACEMENTS = (
    (re.compile(r"mini[\s_-]*story", re.IGNORECASE), "幣圈小故事"),
    (re.compile(r"book[\s_-]*deep[\s_-]*dive", re.IGNORECASE), "好書導讀"),
    (re.compile(r"special[\s_-]*topic", re.IGNORECASE), "特別企劃"),
    (re.compile(r"daily[\s_-]*morning[\s_-]*report", re.IGNORECASE), "每日晨報"),
)


def public_chapter_title(title):
    """把圖卡標題清成可公開的章節標題（內部名稱換公開名、去代號）。"""
    cleaned = str(title or "").strip()
    for pattern, public_name in _PUBLIC_CHAPTER_TITLE_REPLACEMENTS:
        cleaned = pattern.sub(public_name, cleaned)
    cleaned = re.sub(r"^SLIDE_\d+\s*[:：]?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^段落\s*\d+\s*[:：]?\s*", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ：:｜|-")
    return cleaned or "本集重點"


def build_daily_chapters(slide_start_times, slide_titles, slide_count, *,
                         has_intro_video, intro_animation_duration,
                         outro_start_seconds, video_duration_seconds):
    """章節清單單一來源：回傳 (chapter_entries, chapter_lines)。

    chapter_entries 是 [(start_seconds, title), ...]，供 mp4 ffmetadata
    內嵌；chapter_lines 是同一份清單的「MM:SS 標題」文字，供說明欄與
    publish_bundle。兩者在此一次生成、逐條對應，不在下游各算一份。

    邊界規則（YouTube：首章 00:00、至少 3 章、每章至少 10 秒，任一章
    太短整組不建立）：
    - 首章固定 00:00（有片頭是「主題動畫片頭」，無片頭是第 1 張圖卡）。
    - 不再設 15 秒處的「本集主題導讀」章：首卡約 19.56 秒才上屏，
      導讀章只有約 4.5 秒，本身就違反最短 10 秒，會拖垮整組章節；
      片頭＋主題銜接併入首章。
    - 圖卡邊界由 select_daily_chapter_indexes 選：與前一章間隔未滿
      10 秒的圖卡（含續頁）不建邊界、併入前一章——硬建會讓前一章
      短於 10 秒（run 49162120923 圖卡持有最短 8.53 秒）。因此章節數
      不等於圖卡數，說明欄宣稱必須寫實際章數（build_daily_description
      由 chapter_lines 計數），不得宣稱依全部圖卡對齊。
    - 片尾章同樣要與前一章間隔 ≥10 秒且本身 ≥10 秒才建，否則併入
      前一章，不製造不合格章節。
    """
    chapter_indexes = select_daily_chapter_indexes(
        slide_start_times,
        slide_titles,
        slide_count,
        has_intro_video=has_intro_video,
        intro_animation_duration=intro_animation_duration,
    )

    def _title(number):
        try:
            return public_chapter_title(slide_titles[number - 1])
        except (IndexError, TypeError):
            return public_chapter_title("")

    if has_intro_video:
        chapter_entries = [(0.0, "主題動畫片頭")]
    else:
        chapter_entries = [(0.0, _title(1))]
    for slide_number in chapter_indexes:
        start = slide_start_times[slide_number]
        if round(start) - round(chapter_entries[-1][0]) < 10:
            continue
        chapter_entries.append((start, _title(slide_number)))
    outro_start = float(outro_start_seconds)
    outro_length = float(video_duration_seconds) - outro_start
    if (round(outro_start) - round(chapter_entries[-1][0]) >= 10
            and outro_length >= 10):
        chapter_entries.append((outro_start, "片尾互動與推薦影片"))

    def _fmt_chapter(sec):
        sec = max(0, min(int(round(sec)), int(round(video_duration_seconds))))
        minutes, seconds = divmod(sec, 60)
        return f"{minutes:02d}:{seconds:02d}"

    chapter_lines = "\n".join(
        f"{_fmt_chapter(start)} {title}" for start, title in chapter_entries
    )
    return chapter_entries, chapter_lines


def render_main_video(sdata, mdata, dca_data, chart_paths, config, *, dependencies):
    # Lazy import avoids media_engine <-> main_renderer import recursion.
    from media.story_capture import render_slide_video
    from media.revideo_renderer import REVIDEO_RENDERER_VERSION

    render_started_at = time.monotonic()
    # Never let a prior invocation's last audit row satisfy the current slide.
    with open("daily_slide_layout_audit.jsonl", "w", encoding="utf-8"):
        pass
    Image = dependencies["Image"]
    ImageDraw = dependencies["ImageDraw"]
    ImageFont = dependencies["ImageFont"]
    OpenCC = dependencies["OpenCC"]
    ThreadPoolExecutor = dependencies["ThreadPoolExecutor"]
    sync_playwright = dependencies["sync_playwright"]
    MAIN_VIDEO_WIDTH = dependencies["MAIN_VIDEO_WIDTH"]
    MAIN_VIDEO_HEIGHT = dependencies["MAIN_VIDEO_HEIGHT"]
    VIDEO_FPS = dependencies["VIDEO_FPS"]
    VIDEO_CRF = dependencies["VIDEO_CRF"]
    kw_pat = dependencies["kw_pat"]
    punct_pat = dependencies["punct_pat"]
    _daily_thumb_hook = dependencies["_daily_thumb_hook"]
    _draw_impact_thumb = dependencies["_draw_impact_thumb"]
    broll_engine = dependencies["broll_engine"]
    calculate_slide_durations = dependencies["calculate_slide_durations"]
    compute_slide_reveal_timestamps = dependencies["compute_slide_reveal_timestamps"]
    create_outro_audio = dependencies["create_outro_audio"]
    create_outro_frame = dependencies["create_outro_frame"]
    create_outro_video = dependencies["create_outro_video"]
    mux_speaker_avatars = dependencies["mux_speaker_avatars"]
    extract_dialogues_and_slide_anchors = dependencies["extract_dialogues_and_slide_anchors"]
    fmt_ass_t = dependencies["fmt_ass_t"]
    get_system_font_path = dependencies["get_system_font_path"]
    mix_voice_with_bed = dependencies["mix_voice_with_bed"]
    presentation = dependencies["presentation"]
    script_writer = dependencies["script_writer"]
    synth_audio_segment = dependencies["synth_audio_segment"]
    production_core = dependencies.get("production_core") or ProductionCore(
        "daily", broll_engine=broll_engine
    )
    is_test = config["is_test"]
    show_dca = config["show_dca"]
    today_str = config["today_str"]
    outro_duration = config["OUTRO_DURATION"]
    outro_pause = config["OUTRO_PAUSE"]
    slide_count = len(sdata.get("visual_slides") or []) or config["SLIDE_COUNT"]
    full_script = sdata["full_script"]
    dialogues, slide_anchor_positions = extract_dialogues_and_slide_anchors(
        full_script, slide_count, visual_slides=sdata.get("visual_slides")
    )
    # Give the final spoken beat a real editorial sign-off before the reusable
    # outro animation; do not leave the programme ending on an unfinished
    # analysis sentence. 第七輪小修（結尾 CTA 段，僅此處）：收尾口播一律
    # 含語音訂閱 CTA，不只結尾卡文字（media.branding.ensure_voice_subscribe_cta）。
    dialogues = ensure_voice_subscribe_cta(dialogues)
    # Daily 與 Mini Story 在進入媒體執行前，先轉成同一份節目中立 ProductionPlan。
    production_plan = ProductionPlan.from_daily(sdata, dialogues, title=today_str)
    # 同集 B-Roll 輪換從乾淨狀態開始，避免跨集重複。
    production_core.begin_episode(plan=production_plan)
    main_broll_scope = production_core.begin_broll_output("main")

    # Daily 與 Mini Story 共用內容定址檢查點：同一日期的逐頁內容／時間軸相同才重用，
    # 已完成 TTS 與投影片可跨 workflow run 接續，不會把不同日期或不同畫面混在一起。
    checkpoint = StoryCheckpoint(
        {"topic_title": today_str},
        enabled=not is_test,
        pipeline="daily",
        identity={"pipeline": "daily", "date": today_str},
        batch_size=3,
    )
    checkpoint.restore()
    os.environ["MINI_STORY_TTS_CACHE_DIR"] = checkpoint.tts_cache_dir

    # 1. 配音合成：每句 TTS 以內容雜湊保存；失敗時先提交已完成語音再中止。
    # 跨對話音高夾限：先依對話順序算好每句的起始音高，平行合成時每句帶入
    # 自己的起始音高，相鄰句跳變不再超過 3.0st（2026-12-13 重測：8.41st）。
    dialogue_pitch_plan = presentation.plan_dialogue_pitches(dialogues)
    try:
        results = production_core.synthesize_segments(
            enumerate(dialogues),
            lambda item: synth_audio_segment(
                item, "seg", voice_profile=DAILY_TTS_PROFILE,
                prev_pitch_st=dialogue_pitch_plan[item[0]] if item[0] < len(dialogue_pitch_plan) else None,
            ),
            max_workers=5,
            context="Daily Main",
        )
    except Exception:
        checkpoint.flush(force=True)
        raise
    checkpoint.flush(force=True)

    # 逐句留下播報設計紀錄：語速之外，追蹤情緒分布、角色與實際音檔秒數。
    from collections import Counter
    voice_segments = []
    for segment_index, (dialogue_role, dialogue_text) in enumerate(dialogues):
        emotion = presentation.infer_emotion(str(dialogue_text or ""))
        voice_segments.append({
            "segment": segment_index + 1,
            "speaker": str(dialogue_role or ""),
            "emotion": emotion,
            "text": str(dialogue_text or ""),
            "tts_text": presentation.pronounce_for_tts(str(dialogue_text or "")),
            "duration_seconds": next(
                (round(float(row[3]), 3) for row in results if int(row[0]) == segment_index),
                None,
            ),
        })
    voice_report = {
        "schema_version": 1,
        "pipeline": "daily_main",
        "tts_engine": "Google Cloud Text-to-Speech",
        "speaking_rate": DAILY_TTS_PROFILE.get("speaking_rate"),
        "uniform_audio_rate": DAILY_TTS_PROFILE.get("uniform_audio_rate"),
        "voice_by_role": {"男": "cmn-TW-Wavenet-B", "女": "cmn-TW-Wavenet-A"},
        "fallback_voice_by_role": {"男": "cmn-TW-Standard-B", "女": "cmn-TW-Standard-A"},
        "audio_config_pitch_by_role": {"男": 0.0, "女": 0.0},
        "ssml_pitch_by_emotion": {
            name: style.get("pitch") for name, style in presentation._EMOTION.items()
        },
        "pitch_control": "SSML prosody pitch + audioConfig role pitch",
        "emotion_counts": dict(Counter(item["emotion"] for item in voice_segments)),
        "segment_count": len(voice_segments),
        # 口播字數唯一口徑（run 49108840641：pipeline 稱 3,438、驗收自算
        # 3,477，差 39 字）：以 spoken_char_count 計最終實際口播對話
        # （含渲染器補的結尾致意句），不是劇本檔原文。39 字＝結尾致意
        # 30 字（渲染器在劇本外補的兩句）＋段落內空白 9 字（驗收用 raw
        # len 計入，spoken_char_count 不計空白）。驗收用同一函式重算
        # 本檔 segments 的 text 欄位，應得到同一數字。
        "spoken_chars": _final_spoken_chars(dialogues),
        "segments": voice_segments,
    }
    with open("daily_voice_delivery_audit.json", "w", encoding="utf-8") as report_file:
        json.dump(voice_report, report_file, ensure_ascii=False, indent=2)
        report_file.write("\n")
    print("[Daily Voice Delivery] " + json.dumps({
        "speaking_rate": voice_report["speaking_rate"],
        "emotion_counts": voice_report["emotion_counts"],
        "segments": len(voice_segments),
        "spoken_chars": voice_report["spoken_chars"],
        "report": "daily_voice_delivery_audit.json",
    }, ensure_ascii=False))
    # 劇本階段寫的 content_integrity_report.json 只有劇本字數
    # （tts_chars_pending=True）；TTS 完成後以後製實測字數更新它，
    # 讓 QA 報告的口播字數與實際播出的對話一致。找不到前置報告時
    # update_integrity_report 只會警告並略過，不影響渲染。
    try:
        from scripts.content_integrity import update_integrity_report

        update_integrity_report(
            stages={
                "spoken_chars": voice_report["spoken_chars"],
                "final_spoken_chars": voice_report["spoken_chars"],
                "tts_chars_pending": False,
            },
        )
    except Exception as integrity_error:  # noqa: BLE001 - 驗收數字更新失敗不應中斷成片
        print(
            "[Content Integrity] 口播字數後製更新失敗（不影響成片）："
            f"{type(integrity_error).__name__}: {integrity_error}"
        )

    # 1.2x 只改變 TTS 生成的實際音檔長度；後續字幕、主持人區間、簡報錨點
    # 一律使用 ffprobe 回傳的每句真實秒數，絕不以 1/1.2 推算或縮放時間軸。
    invalid_tts_segments = [
        (idx, float(dur)) for idx, _fn, _line, dur in results
        if not math.isfinite(float(dur)) or float(dur) <= 0
    ]
    if invalid_tts_segments:
        raise RuntimeError(
            f"Daily TTS 產生無效音檔長度，拒絕建立不同步時間軸：{invalid_tts_segments}"
        )
    expected_speech_duration = sum(float(dur) for _idx, _fn, _line, dur in results)
    print(
        f"[Daily TTS Sync] Google speaking_rate={DAILY_TTS_PROFILE['speaking_rate']:.2f}x｜"
        f"實際口播={expected_speech_duration:.3f}s｜"
        f"逐句音檔={len(results)}｜字幕／簡報將使用實測音檔秒數。"
    )

    # 持有拆分（驗收項目 14／6，2026-12-13）：單張投影片口播超過 30 秒就
    # 在 plan 層拆成多頁（只在口播片段邊界切，不切斷一句話）。拆分後
    # sdata["visual_slides"]、slide_anchor_positions、slide_count 一起換新，
    # 下游的 slide_start_times／slide_durations／reveal 時間軸／章節都按
    # 新頁數重算；口播本身（dialogues／字幕）完全不動。切不開的頁如實
    # 列在報告裡，不硬湊。注意：production_plan 在拆分前已按舊頁數建立，
    # 其 scenes 僅供驗證與摘要（production_core 沒有任何讀取
    # _production_plan 的地方），不影響渲染。
    planned_visual_slides = sdata.get("visual_slides") or []
    if planned_visual_slides:
        dialogue_durations = [
            float(dur) for _idx, _fn, _line, dur in sorted(results, key=lambda row: row[0])
        ]
        split_slides, split_anchors, split_report = presentation.split_long_slide_pages(
            planned_visual_slides,
            dialogue_durations=dialogue_durations,
            slide_anchors=[
                slide_anchor_positions[number] for number in range(1, slide_count + 1)
            ],
            total_speech_duration=expected_speech_duration,
        )
        if split_report["pages_added"]:
            sdata["visual_slides"] = split_slides
            slide_anchor_positions = {
                number + 1: position for number, position in enumerate(split_anchors)
            }
            slide_count = len(split_slides)
        print("[Slide Hold Split] " + json.dumps(split_report, ensure_ascii=False))

    # 2. 片頭片尾音樂
    create_outro_audio(outro_duration, outro_pause)
    has_intro_video = os.path.exists("info.mp4") and os.path.exists("info.mp3")
    # 開頭順序（Mo 2026-12-16 10:43）：hook 卡 4 秒 → 重點段旁白
    # 8–15 秒 → 插入品牌片頭 10 秒 → 簡報接著繼續（不重複重點段）。
    intro_animation_duration = DAILY_INTRO_SECONDS
    topic_bridge_duration = 0.0
    hook_dur = HOOK_CARD_SECONDS if has_intro_video else 0.0
    opening = opening_plan([float(dur) for _, _, _, dur in results]) \
        if has_intro_video else None
    key_segments = opening["key_point_segments"] if opening else 0
    key_dur = opening["key_point_seconds"] if opening else 0.0
    speech_total = sum(float(dur) for _, _, _, dur in results)
    intro_dur = 0.0
    if has_intro_video:
        intro_dur = prepare_intro_audio(
            "info.mp3", "intro_cut.mp3",
            target_duration=intro_animation_duration, fade_duration=0.6,
            sample_rate=24000, channels=1, bitrate="64k",
            loop_source=True,
        )
        prepare_intro_audio(
            "info.mp3", "hook_music.mp3", target_duration=hook_dur,
            fade_duration=0.6, sample_rate=24000, channels=1,
            bitrate="64k", loop_source=True)
        print(f"[Intro] 開頭順序 hook {hook_dur:.0f}s → 重點段 "
              f"{key_dur:.1f}s（{key_segments} 句）→ 品牌片頭 "
              f"{intro_dur:.1f}s → 簡報")
    intro_video_duration = hook_dur + key_dur + intro_dur
    _seg_files = [fn for _, fn, _, _ in results]
    audio_segments = (
        ((["hook_music.mp3"] + _seg_files[:key_segments]
          + ["intro_cut.mp3"] + _seg_files[key_segments:])
         if intro_dur > 0 else _seg_files)
        + ["outro_pause.mp3", "outro_music.mp3"]
    )
    production_core.assemble_audio_segments(
        audio_segments,
        "audio_list.txt",
        "podcast.mp3",
        absolute_paths=False,
        context="Daily Main",
    )

    # 3. 建立主片字幕與投影片時間點
    cc = OpenCC("s2twp")
    ass_head = (
        f"[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        f"PlayResX: {MAIN_VIDEO_WIDTH}\nPlayResY: {MAIN_VIDEO_HEIGHT}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,66,&H00FFFFFF,&H000000FF,&H00000000,"
        # BorderStyle=3 不透明底襯盒＋邊距 360 避開 310px 主持
        # （2026-12-22 整片審計：字幕無底襯不可讀、主持放大）
        "&H99000000,0,0,0,0,100,100,0,0,3,3,0,2,360,360,60,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )

    narration_timeline = NarrationTimeline(start_time=hook_dur)
    cur_t, evs = narration_timeline.cursor, []
    subtitle_timeline = []
    narration_segments = []
    speech_elapsed = narration_timeline.elapsed
    slide_start_times = {}
    slide_speech_start_times = {}
    speaker_intervals = narration_timeline.speaker_intervals
    caption_font = ImageFont.truetype(get_system_font_path(), 66)
    caption_measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    caption_max_width = MAIN_VIDEO_WIDTH - 480
    for _pos, (idx, _, txt, dur) in enumerate(results):
        if has_intro_video and _pos == key_segments:
            narration_timeline.advance(intro_dur)  # 插入品牌片頭
        role = dialogues[idx][0]
        speaker = "F" if role in ("女", "F") else "M"
        cur_t = narration_timeline.cursor
        speech_elapsed = sum(float(d) for _, _, _, d in results[:_pos])
        narration_segments.append(
            production_core.append_narration_segment(
                narration_timeline, role, dur, txt, idx + 1
            )
        )
        speaker_start = narration_timeline.cursor - float(dur)
        speaker_end = narration_timeline.cursor

        for slide_number, anchor_position in slide_anchor_positions.items():
            anchor_dialogue_index = int(anchor_position)
            if idx == anchor_dialogue_index:
                fractional_offset = anchor_position - anchor_dialogue_index
                slide_start_times[slide_number] = (
                    cur_t + dur * fractional_offset
                )
                slide_speech_start_times[slide_number] = (
                    speech_elapsed + dur * fractional_offset
                )
        # OpenCC 可能把「比特汪」轉成「位元汪」，轉換後必須再跑角色名正規化。
        tw_txt = presentation.display_text(cc.convert(txt))

        def _measure_main_caption(value):
            box = caption_measure.textbbox((0, 0), value, font=caption_font)
            return box[2] - box[0]

        sub_segments = build_caption_lines(
            tw_txt,
            _measure_main_caption,
            caption_max_width,
            wrap_fn=lambda chunk: split_caption_by_pixel_width(
                caption_measure, chunk, caption_font, caption_max_width
            ),
        )

        sub_segments = [re.sub(r'\s+', ' ', segment).strip() for segment in sub_segments if segment.strip()]
        caption_width_audit = validate_caption_widths(
            caption_measure, sub_segments, caption_font, caption_max_width,
            label="Daily Main",
        )
        # 所有節目共用同一個逐行字幕時間分配器；一個事件只輸出一行。
        timed_segments = allocate_single_line_caption_events(
            sub_segments,
            cur_t,
            cur_t + dur,
            # A small per-line dwell bias prevents short captions from flashing
            # past the spoken phrase, while the complete segment still ends on
            # the exact ffprobe-measured TTS boundary.
            weight_fn=lambda segment: len(presentation.pronounce_for_tts(segment)) + 3.0,
        )
        for index, (segment, segment_cur, sub_end) in enumerate(timed_segments):
            sub_txt = clean_caption_text(segment)
            if not sub_txt:
                continue

            # 每日節目字幕維持一致純白樣式，移除不完整的局部關鍵字變色提醒。
            hl = sub_txt
            if idx == results[-1][0] and index == len(sub_segments) - 1:
                # 最後一句在進入片尾前淡出，避免結尾字幕殘留在片尾畫面。
                hl = r"{\fad(0,600)}" + hl
            hl = r"{\an2\pos(960,1062)}" + hl
            evs.append(f"Dialogue: 0,{fmt_ass_t(segment_cur)},{fmt_ass_t(sub_end)},Default,,0,0,0,,{{\\q2}}{hl}")
            subtitle_timeline.append({
                "segment": len(subtitle_timeline) + 1,
                "start_seconds": round(segment_cur, 3),
                "end_seconds": round(sub_end, 3),
                "text": sub_txt,
            })
            segment_cur = sub_end

    speech_end_t = narration_timeline.cursor
    # 字幕必須從片頭結束點連續覆蓋到最後一句 TTS 的實際結束點。
    # 1.2x 後若音檔秒數、字幕時鐘或逐句順序有落差，立即停止而不是輸出錯配成片。
    subtitle_check = validate_caption_timeline(
        subtitle_timeline, hook_dur, narration_timeline.cursor,
        tolerance=0.025,
        allowed_gaps=[(hook_dur + key_dur, hook_dur + key_dur + intro_dur)]
        if has_intro_video else [],
    )
    print(
        f"[Daily TTS Sync] 字幕完整性已驗證："
        f"{subtitle_check['start_seconds']:.3f}s–{subtitle_check['end_seconds']:.3f}s｜"
        f"{subtitle_check['event_count']} 個非空字幕事件，"
        f"覆蓋 {subtitle_check['covered_seconds']:.3f}s 實際口播。"
    )
    # The loop's last assignment was made before appending its final TTS segment.
    # Refresh elapsed time from the completed authoritative timeline so slide,
    # outro, chapter, and final mux durations all include the last spoken segment.
    speech_elapsed = speech_total

    if set(slide_start_times) != set(range(1, slide_count + 1)):
        raise RuntimeError(
            "Not all slide anchors were mapped to synthesized dialogue: "
            f"{sorted(slide_start_times)}."
        )
    with open("subs.ass", "w", encoding="utf-8") as f:
        f.write(ass_head + "\n".join(evs))

    if has_intro_video:
        # 片頭主標直接取本集編輯主題，不再固定顯示相同品牌口號。
        intro_topic = (
            sdata.get("editorial_lead")
            or sdata.get("core_conflict")
            or (
                (sdata.get("slide_news_details") or [{}])[0].get("slide_title")
                if sdata.get("slide_news_details") else ""
            )
            or (sdata.get("visual_slides") or [{}])[0].get("title")
            or "今日加密貨幣市場深度解析"
        )
        intro_topic = script_writer.clean_slide_title(str(intro_topic)).strip()[:30]
        create_intro_frame(
            MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT, get_system_font_path,
            title="《幣看深潛》",
            subtitle="以太喵 × 比特汪｜加密資產深度解析",
            title_font_size=60, subtitle_font_size=48,
            # Keep all essential branding text inside the upper 80% safe area.
            # The lower 20% is reserved for platform/subtitle/host overlays.
            title_y=690, subtitle_y=770,
            inner_frame={"rectangle": (606, 74, 1314, 620), "color": "#fbbf24", "width": 6},
            accent_lines=(
                {"coordinates": (60, 60, 270, 60), "color": "#38bdf8", "width": 3},
                {"coordinates": (1650, 840, 1860, 840), "color": "#38bdf8", "width": 3},
            ),
        )

    # 4. 組裝投影片內容清單
    today_fng = mdata["today_fng"]
    yest_fng = mdata["yest_fng"]
    fng_num = mdata["fng_num"]
    sentiment_slide = ""
    if today_fng:
        if yest_fng:
            fng_yesterday = int(yest_fng["value"])
            fng_change = fng_num - fng_yesterday
            fng_direction = "升高" if fng_change > 0 else "降低" if fng_change < 0 else "持平"
            sentiment_slide = (
                f"最新公布 {today_fng.get('data_date_utc', '日期未提供')} UTC："
                f"{fng_num}（{today_fng['value_classification']}）\n"
                f"前次：{fng_yesterday}，{fng_direction} {abs(fng_change)} 點｜"
                f"來源：{today_fng.get('source', '未知')}"
            )
        else:
            sentiment_slide = (
                f"最新公布 {today_fng.get('data_date_utc', '日期未提供')} UTC："
                f"{fng_num}（{today_fng['value_classification']}）｜"
                f"來源：{today_fng.get('source', '未知')}"
            )
    else:
        sentiment_slide = ""

    planned_slides = sdata.get("visual_slides") or []
    if planned_slides:
        slides_cfg = [
            (
                item.get("title") or f"分鏡 {index}",
                item.get("accent") or "#fbbf24",
                item.get("body") or "",
                item.get("chart"),
            )
            for index, item in enumerate(planned_slides, 1)
        ]
    if not planned_slides:
        slide_news_details = sdata["slide_news_details"]
        slide_news = sdata["slide_news"]
        news_slides = [
            (
                presentation.display_text(script_writer.clean_slide_title(slide_news_details[index]["slide_title"])),
                "#fbbf24",
                slide_news[index],
                "compare",
            )
            for index in range(3)
        ]
        condition_slides = [
            (f"未來 24 小時（今日至明晨）觀察條件 {index + 1}", "#f472b6", condition, "focus")
            for index, condition in enumerate(sdata["slide_24h_conditions"])
        ]
        slides_cfg = [
            ("今日核心衝突", "#38bdf8", presentation.opening_conflict_body(mdata), "summary"),
        ]
        if show_dca:
            slides_cfg.append(
                ("BTC 長期定投（DCA）模擬帳本成績單", "#fbbf24", sdata["dca_slide_body"], "dca")
            )
        slides_cfg += [
            ("市場情緒｜恐慌與貪婪指數", "#38bdf8", sentiment_slide, "gauge"),
            (
                "BTC 動態｜均線、RSI 與歷史超賣",
                "#38bdf8",
                f"{mdata['s1']}\n{mdata['btc_oversold_report']}",
                "btc_rsi",
            ),
            ("ETH 動態｜日線均線與 RSI", "#a78bfa", mdata["eth_slide"], "dual"),
        ] + news_slides + [
            ("六大主流幣｜報價與指標總表", "#34d399", cc.convert(mdata["coins_summary"]), None),
            ("六大主流幣｜24H 漲跌幅", "#34d399", "即時報價、漲跌幅與 RSI 對照", "bars"),
            (
                "BTC 價格結構與關鍵攻防",
                "#a78bfa",
                f"{mdata['btc_technical_report']}\n{mdata['eth_technical_report']}",
                "btc_structure",
            ),
        ] + condition_slides + [
            ("24小時策略｜先驗證、再行動", "#fbbf24", "核對價格與均線、量能結構及市場情緒。\n依可驗證訊號控管部位，避免追高殺低。", "focus"),
        ]
        dynamic_titles = script_writer.align_slide_titles(
            sdata.get("slide_titles"),
            mdata,
            show_dca,
            sdata.get("slide_news_details"),
            sdata.get("slide_24h_conditions"),
        )
        slides_cfg = [
            (dynamic_titles[index] if index < len(dynamic_titles) else title, color, body, ctype)
            for index, (title, color, body, ctype) in enumerate(slides_cfg)
        ]

    # 5. Playwright 渲染動畫投影片
    # 投影片 clip 長度以純口播時間軸算（品牌片頭另行插入切開），
    # 不把插入的片頭秒數灌進第一張圖卡。
    slide_durations = calculate_slide_durations(
        slide_speech_start_times, speech_elapsed, 0.0, slide_count, outro_pause
    )
    short_slide_timings = [
        {"slide": index, "duration_seconds": round(float(duration), 3)}
        for index, duration in enumerate(slide_durations, 1)
        if float(duration) < 2.0
    ]
    if short_slide_timings:
        print(
            "[Slide Timing QA] 偵測到小於 2 秒的投影片停留時間；保留真實 TTS 錨點，不以固定秒數覆蓋同步："
            + str(short_slide_timings)
        )
    # 依真實 TTS 子音檔秒數，算出每頁各重點節點的揭示時間點（音畫對齊 <0.1s）。
    slide_reveal_map = compute_slide_reveal_timestamps(
        results, slide_anchor_positions, slide_count, sdata.get("visual_slides")
    )
    # 簡報節點與 TTS 時間必須一對一；不允許缺少對應時退回整頁平均揭示。
    for slide_number, slide in enumerate(sdata.get("visual_slides") or [], 1):
        timeline = slide.get("_body_timeline") or []
        reveal_times = slide_reveal_map.get(slide_number) or []
        if not timeline or len(timeline) != len(reveal_times):
            raise RuntimeError(
                f"第 {slide_number} 張簡報的文字節點與口播時間軸不匹配："
                f"nodes={len(timeline)}, timestamps={len(reveal_times)}；停止輸出錯配影片。"
            )
    spoken_by_index = {idx: line for idx, _fn, line, _dur in results}
    for slide_number, slide in enumerate(sdata.get("visual_slides") or [], 1):
        for node, reveal_at in zip(slide.get("_body_timeline") or [], slide_reveal_map[slide_number]):
            source_line = spoken_by_index.get(node.get("dialogue_index"), "")
            print(
                f"[Slide Sync] S{slide_number} +{reveal_at:.2f}s｜"
                f"畫面：{node.get('text', '')}｜"
                f"對應口播：{source_line[:100]}"
            )
    print(f"[Slide Sync] {slide_count} 張簡報已完成文字節點／TTS 時間一對一驗證。")
    evidence_fallbacks = sum(
        1 for slide in (sdata.get("visual_slides") or [])
        if (slide.get("_visual_number_alignment") or {}).get("status") == "fallback"
    )
    print(
        f"[Slide Evidence Sync] 數字口播一致性："
        f"{slide_count - evidence_fallbacks}/{slide_count} 頁通過；"
        f"{evidence_fallbacks} 頁已自動退回口播證據版型。"
    )
    dca_snapshot = mdata.get("dca_snapshot") or {}
    dca_return_pct = dca_snapshot.get("roi_pct")
    if dca_return_pct is None and show_dca:
        dca_return_pct = (dca_data.get("usd_view") or {}).get("roi_pct")
    fng_tone = (
        "negative" if fng_num <= 40 else "positive" if fng_num >= 60 else "neutral"
    ) if fng_num is not None else "neutral"
    ticker_items = [
        {
            "label": "BTC",
            "value": presentation.format_usd(mdata["cur_p"]),
            "detail": f"{mdata['btc_pct']:+.2f}% 24H",
            "tone": "positive" if mdata["btc_pct"] >= 0 else "negative",
        },
        {
            "label": "ETH",
            "value": presentation.format_usd(mdata["spot_prices"]["ETH"]),
            "detail": f"{mdata['eth_pct']:+.2f}% 24H",
            "tone": "positive" if mdata["eth_pct"] >= 0 else "negative",
        },
    ]
    if fng_num is not None:
        ticker_items.append({
            "label": "恐慌貪婪指數",
            "value": str(fng_num),
            "detail": str(today_fng["value_classification"]) if today_fng else "",
            "tone": fng_tone,
        })
    ticker_items.append({
            "label": "DCA 實戰帳本",
            "value": (
                presentation.format_metric(dca_return_pct, "percent")
                if dca_return_pct is not None else "沿用最近紀錄"
            ),
            "detail": (
                f"美元總值 {presentation.format_metric(dca_snapshot.get('current_value', 0), 'price')}"
                if dca_snapshot else "沒有新成交也沿用上次部位"
            ),
            "tone": (
                "neutral" if dca_return_pct is None
                else "positive" if float(dca_return_pct) >= 0 else "negative"
            ),
        })
    mvrv_info = mdata.get("mvrv") or {}
    market_zone = mvrv_info.get("zone") or ""
    slide_insights = {
        "mvrv_available": bool(mvrv_info.get("mvrv_type") == "z_score" and mvrv_info.get("value") is not None),
        "mvrv": presentation.format_metric(mvrv_info["value"], "mvrv") if mvrv_info.get("value") is not None else "",
        "mvrv_name": mvrv_info.get("display_name", "MVRV Z-Score"),
        "zone": market_zone,
        "mvrv_pct": mvrv_info.get("bar_pct", 40),
        "support": presentation.format_metric(mdata["btc_metrics"]["support"], "price"),
        "resistance": presentation.format_metric(mdata["btc_metrics"]["resistance"], "price"),
        "rsi": f"{mdata['btc_rsi']}",
        "sma": (
            f"100日 {presentation.format_metric(float(mdata['ma100d']), 'price')} / "
            f"200日 {presentation.format_metric(float(mdata['ma200d']), 'price')}"
        ),
        "headline": market_zone if market_zone else "先看價格確認",
        "detail": (
            f"帳本 {presentation.format_metric(dca_return_pct, 'percent')}"
            if dca_return_pct is not None else "部位沿用最近一筆有效紀錄"
        ),
    }

    main_visual_timeline = []
    write_visual_usage_report("daily", main_visual_timeline, status="in_progress")
    revideo_enabled = os.getenv("REVIDEO_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    playwright_context = nullcontext(None) if revideo_enabled else sync_playwright()
    with playwright_context as playwright:
        browser = None if revideo_enabled else playwright.chromium.launch()
        try:
            # 同一集不得連續多幕同一版型（2026-12-13 修復 14 張全 impact_quote）。
            # 比對上一頁「實際渲染的版型」（prev_render_layout），而不只是
            # plan 版型：上一頁可能被 resolve_episode_branch 從 plan 版型
            # 換到另一分支（例如 metric_cards → news_highlight），觀眾看到
            # 的是渲染版型；只比 plan 版型時，下一頁會與上一頁渲染版型重複
            # （第五輪：XRP 續頁 metric_cards 被解析成 evidence 後，下一頁
            # Ledger 又是 news_highlight／evidence，連續兩幕同一模板）。
            prev_resolved_layout = None
            prev_render_layout = None
            prev_episode_branch = None
            prev_slide_title_base = None
            daily_chapter_index = 0
            # 預算降級連續計數（run 49124385830 教訓）：repaired／skipped 都算降級，
            # 連續 ≥3 張才讓 run 失敗；單張絕對不能終止整輪。
            consecutive_budget_degraded = 0
            for idx, (title, color, body, ctype) in enumerate(slides_cfg, 1):
                # Apply title cleanup at the final render boundary as well: model
                # output may bypass earlier editorial normalization on this path.
                title = presentation.display_text(script_writer.clean_slide_title(title))
                body = presentation.display_text(body)
                planned_item = planned_slides[idx - 1] if planned_slides and idx - 1 < len(planned_slides) else {}
                chart_path = planned_item.get("chart_path") or (
                    chart_paths.get("dca") if ctype == "dca"
                    else chart_paths.get("bars") if ctype == "bars"
                    else chart_paths.get("dual") if ctype == "dual"
                    else chart_paths.get("price") if ctype == "btc_structure"
                    else chart_paths.get("rsi") if ctype == "btc_rsi"
                    else None
                )
                slide_motion = resolve_slide_motion(idx, planned_item.get("motion"))
                if slide_motion == "static":
                    # Daily 主片不可因上游分鏡標記而退化成長時間靜止畫面。
                    slide_motion = resolve_slide_motion(idx)
                # 轉場只在章節邊界（合理性 (j)）：標題換章（續頁不算）或
                # planned_item 顯式 chapter_boundary；非邊界硬切。
                title_base = str(title or "").replace("（續）", "").strip()
                chapter_boundary = bool(
                    planned_item.get("chapter_boundary")
                    or planned_item.get("is_chapter_start")
                    or idx == 1
                    or (title_base and prev_slide_title_base is not None
                        and title_base != prev_slide_title_base))
                if title_base:
                    prev_slide_title_base = title_base
                if chapter_boundary:
                    daily_chapter_index += 1
                slide_transition = resolve_slide_transition(
                    idx, planned_item.get("transition"),
                    chapter_boundary=chapter_boundary,
                    relation=(planned_item.get("transition_relation")
                              or infer_transition_relation(planned_item)),
                    chapter_index=daily_chapter_index or 1)
                semantic_layout = presentation.assign_daily_layout(
                    {"title": title, "body": body, "chart": ctype, "role": planned_item.get("role", "")},
                    idx - 1,
                )
                layout = planned_item.get("layout") or semantic_layout
                # 拆分（續）頁的版型由 split_long_slide_pages 依該 chunk 內容
                # 指定（_split_visual_variant）：目的是讓續頁畫面真的換一張，
                # 不是同一卡片換一行字。指定版型時跳過「引言版型被語意版型
                # 蓋掉」的規則，否則續頁會被推導回原頁同一版型（run
                # 49108840641 連續 6 張 impact_quote 就是這樣來的）。
                split_variant = str(planned_item.get("_split_visual_variant") or "").strip()
                if split_variant:
                    layout = split_variant
                elif layout in {"impact_quote", "quote_impact", "quote", "hero", "summary"} and semantic_layout != "quote_impact":
                    layout = semantic_layout
                if layout == "chart_spotlight" and not (chart_path or ctype == "gauge"):
                    layout = "impact_quote"
                # 同一集不得連續多幕同一版型：若本頁解析版型與上一頁相同，
                # 依內容改選下一個支援的版型；內容不足時維持原版型（寧可重複，
                # 不硬湊）。不只引言版型才守（2026-12-13：兩張 news_highlight
                # 連續也曾重複）。上一頁的「渲染版型」也要比：它可能已被
                # resolve_episode_branch 從 plan 版型換走，觀眾看到的是渲染
                # 版型，不是 plan 字串。
                if layout == prev_resolved_layout or layout == prev_render_layout:
                    layout = presentation.alternate_daily_layout(
                        {"title": title, "body": body, "chart": ctype}, layout
                    )
                prev_resolved_layout = layout
                # 為解析出的版型補齊結構化內容：劇本的 visual_elements 經常是空的，
                # 版型 builder 拿不到 cards／bars／events／label+value 就全部退回
                # impact_quote（B 輪 14 張全同一版型）。補齊內容只取自本頁標題與
                # 口播短句，不捏造新數字、新主張；已有欄位絕不覆蓋。此處合成後，
                # 時間軸項目與投影片渲染共用同一份 visual_elements。
                visual_elements = presentation.synthesize_visual_elements(
                    layout, title, body, planned_item.get("visual_elements") or {}
                )

                # The resolved Daily layout is a renderer decision, not a model-only
                # hint. Forward it as an explicit canonical layout so distinct
                # cards, timelines, comparisons, and evidence pages survive normalization.
                daily_layout_type_aliases = {
                    "impact_quote": "quote_impact",
                    "quote_impact": "quote_impact",
                    "versus_clash": "versus_split",
                    "versus_split": "versus_split",
                    "timeline_steps": "timeline",
                    "timeline": "timeline",
                    "timeline_visual": "timeline",
                    "process_flow": "process_flow",
                    "bar_comparison": "bar_comparison",
                    "metric_spotlight": "metric_spotlight",
                    "metric_cards": "metric_cards",
                    "news_highlight": "news_highlight",
                }
                resolved_layout_type = (
                    daily_layout_type_aliases.get(layout)
                    or planned_item.get("layout_type")
                    or ""
                )
                resolved_layout_explicit = bool(
                    planned_item.get("_layout_type_explicit")
                    or daily_layout_type_aliases.get(layout)
                )

                # B-Roll：優先根據「本頁實際播報標題＋內文」即時產生搜尋詞，
                # 不再依賴上游可能不存在的 planned_item["broll_query"]。
                visual_type = str(planned_item.get("visual_type") or "broll").lower()
                if visual_type in ("illustration", "vector"):
                    visual_type = "broll"
                broll_query = _resolve_daily_broll_query(
                    planned_item, title, body, layout, presentation
                )
                # 有正式數據圖表時讓圖表成為主視覺；不以素材庫背景搶走資訊焦點。
                use_native_data_visual = visual_type in ("chart", "native") and bool(chart_path or ctype == "gauge")
                preferred_image_types = ("photo",)
                slide_duration = float(slide_durations[idx - 1])
                chart_fingerprint = ""
                if chart_path and os.path.isfile(chart_path):
                    with open(chart_path, "rb") as chart_file:
                        chart_fingerprint = hashlib.sha256(chart_file.read()).hexdigest()
                scene_cache_spec = {
                    "title": title,
                    "body": body,
                    "chart_type": ctype,
                    "chart_sha256": chart_fingerprint,
                    "planned_item": planned_item,
                    "layout": layout,
                    "motion": slide_motion,
                    "transition": slide_transition,
                    "visual_type": visual_type,
                    "visual_query": broll_query,
                    "ticker_items": ticker_items,
                    "insights": slide_insights,
                    "today": today_str,
                    "visual_style": sdata.get("visual_style") or presentation.visual_style_for_format(sdata.get("format_id")),
                    "gauge_value": fng_num,
                    "accent": color,
                    "dca_caption": sdata.get("dca_slide_caption", "") if ctype == "dca" else "",
                    "renderer_contract": REVIDEO_RENDERER_VERSION,
                }
                scene_cache_key = checkpoint.scene_key(
                    scene_cache_spec,
                    slide_duration,
                    slide_reveal_map.get(idx) or [],
                    max(1, round(slide_duration * VIDEO_FPS)),
                )
                cached_entry = checkpoint.load_scene_entry(idx, scene_cache_key)
                if cached_entry:
                    cached_record = cached_entry.get("scene_record") or {}
                    cached_timeline = cached_record.get("timeline")
                    cached_layout_audit = cached_record.get("layout_audit")
                    # 快取場景是整段 mp4 重用：上一輪選進去的 B-roll 會原封
                    # 不動再上片。第五輪（run 49108840641 用 reuse_script）：
                    # 快取場景若含有黑名單或視覺未過 0.22 的素材，必須放
                    # 棄快取、重新渲染，否則被拒素材會跨集一直重用。
                    blocked_broll, blocked_reason = production_core.broll_record_has_blocked_asset(
                        cached_entry.get("broll_record") or {}
                    )
                    if (
                        not isinstance(cached_timeline, dict)
                        or not isinstance(cached_layout_audit, dict)
                        or not (cached_layout_audit.get("slide_metadata") or {}).get("effective_layout")
                        or not isinstance(cached_layout_audit.get("typography"), dict)
                        or not isinstance(cached_layout_audit.get("occupancy"), dict)
                        or cached_layout_audit.get("renderer") != "revideo"
                        or cached_layout_audit.get("renderer_version") != REVIDEO_RENDERER_VERSION
                        or blocked_broll
                    ):
                        if blocked_broll:
                            print(
                                f"[Daily Checkpoint] 第 {idx} 頁快取場景含有已拒素材"
                                f"（{blocked_reason}），放棄快取、重新渲染。"
                            )
                        else:
                            print(f"[Daily Checkpoint] 第 {idx} 頁快取缺少時間軸或逐頁視覺觀察紀錄，重新渲染。")
                    else:
                        shutil.copy2(cached_entry["path"], f"p{idx}.mp4")
                        cached_layout_audit = dict(cached_layout_audit)
                        cached_layout_audit["cache_reused"] = True
                        with open("daily_slide_layout_audit.jsonl", "a", encoding="utf-8") as audit_file:
                            audit_file.write(json.dumps(cached_layout_audit, ensure_ascii=False) + "\n")
                        print("[SLIDE_LAYOUT_AUDIT] " + json.dumps(cached_layout_audit, ensure_ascii=False))
                        production_core.restore_broll_output_records(
                            cached_entry.get("broll_record") or {}
                        )
                        main_visual_timeline.append(dict(cached_timeline))
                        # 快取頁不重算版型，但相鄰分支判斷仍要計入，否則下一頁
                        # 的去重會漏算快取頁而連續重複。
                        cached_render_layout = str(
                            (cached_timeline.get("layout_type")
                             or cached_timeline.get("layout") or "")
                        )
                        main_visual_timeline[-1]["render_layout"] = cached_render_layout
                        main_visual_timeline[-1]["episode_branch"] = (
                            presentation.episode_branch_for_layout(cached_render_layout)
                        )
                        prev_episode_branch = main_visual_timeline[-1]["episode_branch"]
                        # 快取頁的渲染版型同樣要計入去重狀態，否則下一頁的
                        # 交替檢查會拿兩頁前的渲染版型來比（與 prev_episode_branch
                        # 同一道理：快取頁不重算版型，但狀態仍要往前帶）。
                        prev_render_layout = cached_render_layout
                        print(
                            f"[Daily Checkpoint] 重用第 {idx}/{slide_count} 頁："
                            f"{os.path.basename(cached_entry['path'])}；略過 B-Roll 搜尋與投影片渲染。"
                        )
                        continue
                slide_broll_scope = production_core.begin_broll_output(f"daily_main_s{idx}")
                broll_path = None
                broll_search_context = broll_query or ""
                manifest_before = list(production_core.get_broll_manifest())
                if broll_query and not use_native_data_visual and visual_type != "native":
                    print(f"[Pixabay B-Roll] 第 {idx} 頁依分鏡意圖搜尋（{visual_type}）：{broll_query}")
                    # 搜尋同時使用本頁標題、分鏡意圖與正文，避免只依賴抽象 visual_query。
                    # Only pass validated English visual queries to the shared policy.
                    # Chinese title/body text is already used to derive the query above.
                    # Round-7 minimal wiring: a named hand-prepared entity
                    # (塞勒/參議院/聯準會/高盛) prepends its entity phrase so
                    # the pinned real photo can match; generic queries alone
                    # lost the entity and real photos never reached the film.
                    pinned_query = broll_engine.pinned_entity_query_for_text(
                        title + " " + body
                    )
                    broll_search_context = (
                        f"{pinned_query}, {broll_query}" if pinned_query else broll_query
                    )
                    broll_path = production_core.resolve_scene_asset(
                        broll_search_context,
                        slide_durations[idx - 1],
                        orientation=broll_engine.HORIZONTAL,
                        clip_seconds=4.0,
                        max_clips=min(24, max(12, int(math.ceil(slide_duration / 4.0)))),
                        context=f"Daily Main S{idx}",
                        image_types=preferred_image_types,
                        motion=slide_motion,
                        cache_success=False,
                    )
                    if broll_path:
                        print(
                            f"[Pixabay B-Roll] 第 {idx} 頁已下載素材："
                            f"{os.path.basename(broll_path)}"
                        )
                    else:
                        # Pixabay 是畫面加值素材，不是主片必要依賴。
                        # API 暫時故障、搜尋無結果或下載失敗時，保留本頁原生動態簡報，
                        # 不重複套用舊素材，也不因此中止整支影片。
                        print(
                            f"[Pixabay B-Roll] 第 {idx} 頁未取得素材；"
                            "本頁改用原生動態簡報繼續渲染，不重複舊素材。"
                        )

                manifest_after = list(production_core.get_broll_manifest())
                slide_assets = manifest_after[len(manifest_before):]
                clip_seconds_used = sum(
                    max(0.0, float(item.get("segment_seconds") or 0.0))
                    for item in slide_assets
                )
                if broll_path and any(item.get("segment_seconds") is not None for item in slide_assets):
                    pixabay_seconds = min(slide_duration, clip_seconds_used)
                else:
                    # A successful image-motion reel covers the whole slide; a video reel
                    # reports its actual clip seconds and excludes its native-motion tail.
                    pixabay_seconds = slide_duration if broll_path else 0.0
                # Round-7 minimal wiring: hand-prepared (pinned) seconds are
                # counted separately from generic Pixabay seconds so the
                # audit manual_visual_asset_seconds can be > 0 (it was
                # structurally 0: Daily never wrote the field).
                manual_visual_seconds = broll_engine.manual_seconds_from_manifest(
                    slide_assets, slide_duration
                )
                pixabay_seconds = max(0.0, pixabay_seconds - manual_visual_seconds)
                native_fallback_seconds = max(
                    0.0, slide_duration - pixabay_seconds - manual_visual_seconds
                )
                broll_type_timeline = {}
                if slide_assets:
                    # The shared manifest marks image records explicitly; video
                    # records carry real segment_seconds without an image marker.
                    broll_type_timeline = {
                        "pixabay_video_seconds": round(sum(
                            max(0.0, float(asset.get("segment_seconds") or 0.0))
                            for asset in slide_assets
                            if asset.get("segment_seconds") is not None
                            and asset.get("asset_type") != "image"
                        ), 3),
                        "pixabay_image_seconds": round(sum(
                            max(0.0, float(asset.get("segment_seconds") or 0.0))
                            for asset in slide_assets
                            if asset.get("segment_seconds") is not None
                            and asset.get("asset_type") == "image"
                            and not asset.get("hand_prepared")
                        ), 3),
                    }

                if layout == "versus_clash":
                    if "利多" in body or "風險" in body:
                        compare_positive, compare_risk = script_writer.split_news_summary(body)
                    else:
                        body_lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
                        compare_positive = body_lines[0] if body_lines else title
                        compare_risk = body_lines[1] if len(body_lines) > 1 else ""
                else:
                    compare_positive, compare_risk = ("", "")

                notebooklm_slide_path = planned_item.get("notebooklm_slide_path")
                studio_visual_eligible = bool(
                    notebooklm_slide_path and not broll_path
                    and visual_type not in ("chart", "native")
                    and layout not in {
                        "chart_spotlight", "metric_cards", "metric_spotlight",
                        "bar_comparison",
                    }
                )
                slide_composition = (
                    "none" if visual_type in ("chart", "native")
                    else "split_panel" if (
                        studio_visual_eligible
                        or (
                            planned_item.get("composition") == "split_panel"
                            and layout in {"comparison", "evidence", "process"}
                        )
                    )
                    else "full_bleed"
                )
                visual_asset_source = (
                    "Pixabay" if broll_path
                    else "NotebookLM Studio" if studio_visual_eligible
                    else "native_fallback"
                )

                slide_start = float(slide_start_times[idx])
                main_visual_timeline.append({
                    "segment": idx,
                    "start": round(slide_start, 3),
                    "end": round(slide_start + slide_duration + (
                        intro_dur if has_intro_video
                        and slide_start < hook_dur + key_dur
                        < slide_start + slide_duration else 0.0), 3),
                    "duration_seconds": round(slide_duration, 3),
                    "orientation": "horizontal",
                    "source": "Pixabay" if pixabay_seconds + manual_visual_seconds > 0 else "native_fallback",
                    "pixabay_seconds": round(pixabay_seconds, 3),
                    "manual_visual_asset_seconds": round(manual_visual_seconds, 3),
                    "manual_visual_asset_ids": sorted({
                        str(item.get("pinned_id") or item.get("asset_id") or "")
                        for item in slide_assets if item.get("hand_prepared")
                    }),
                    "manual_visual_asset_count": sum(
                        1 for item in slide_assets if item.get("hand_prepared")
                    ),
                    **broll_type_timeline,
                    "native_fallback_seconds": round(native_fallback_seconds, 3),
                    "asset_count": len(slide_assets),
                    "clip_count": sum(1 for item in slide_assets if item.get("segment_seconds") is not None),
                    "motion": slide_motion,
                    "transition": slide_transition,
                    "asset_ids": sorted({
                        str(item.get("asset_id") or "")
                        for item in slide_assets if str(item.get("asset_id") or "").strip()
                    }),
                    "query": broll_search_context or broll_query or "",
                    "title": title,
                    "slide_text": title + " " + body,
                    "layout": layout,
                    "layout_type": resolved_layout_type,
                    "_layout_type_explicit": resolved_layout_explicit,
                    "highlight_keywords": planned_item.get("highlight_keywords") or [],
                    "visual_elements": visual_elements,
                    "visual_type": visual_type,
                    "composition": slide_composition,
                    "visual_asset_source": visual_asset_source,
                    "notebooklm_slide_attached": bool(notebooklm_slide_path),
                    "notebooklm_visual_selected": studio_visual_eligible,
                    "notebooklm_slide_page": planned_item.get("notebooklm_slide_page"),
                    "notebooklm_slide_score": planned_item.get("notebooklm_slide_score"),
                    "notebooklm_slide_sha256": planned_item.get("notebooklm_slide_sha256"),
                    "overlay_text": planned_item.get("overlay_text") or "",
                    "emphasis_words": planned_item.get("emphasis_words") or [],
                    "reveal_count": len(slide_reveal_map.get(idx) or []),
                })

                story_lines = [line.strip() for line in body.splitlines() if line.strip()]
                story_flow_steps = []
                story_metrics = []
                story_chart = None
                visual_elements = visual_elements if isinstance(visual_elements, dict) else {}
                if isinstance(visual_elements, dict):
                    for step in (visual_elements.get("steps") or []):
                        if isinstance(step, dict):
                            label = str(step.get("label") or step.get("title") or "").strip()
                            detail = str(step.get("detail") or step.get("body") or "").strip()
                            story_flow_steps.append((label + "：" if label else "") + detail if detail else label)
                        elif str(step).strip():
                            story_flow_steps.append(str(step).strip())

                # Convert the editorial design schema into the shared renderer's
                # native visual primitives. Previously these fields were passed
                # through but ignored, so Daily's named layouts collapsed into
                # almost identical headline + text-card pages.
                # Preserve the semantic layout identifier end-to-end. The former
                # generic aliases ("data", "metrics", "evidence", "comparison")
                # were not all understood by normalize_slide_design and silently
                # collapsed otherwise distinct Daily scenes into quote cards.
                story_layout_hint = {
                    "process_flow": "process_flow",
                    "timeline_steps": "timeline",
                    "timeline_visual": "timeline",
                    "versus_clash": "versus_clash",
                    "versus_split": "versus_clash",
                    "impact_quote": "impact_quote",
                    "quote_impact": "impact_quote",
                    "chart_spotlight": "chart_spotlight",
                    "bar_comparison": "bar_comparison",
                    "metric_spotlight": "metric_spotlight",
                    "metric_cards": "metric_cards",
                    "news_highlight": "news_highlight",
                }.get(layout, layout)

                if layout in {"metric_spotlight", "metric_cards"}:
                    if layout == "metric_spotlight":
                        label = str(visual_elements.get("label") or "").strip()
                        value = str(visual_elements.get("value") or "").strip()
                        detail = str(visual_elements.get("context") or "").strip()
                        comparison_label = str(visual_elements.get("comparison_label") or "").strip()
                        comparison_value = str(visual_elements.get("comparison_value") or "").strip()
                        if label and value:
                            story_metrics.append({"label": label, "value": value, "detail": detail})
                        if comparison_label and comparison_value:
                            story_metrics.append({
                                "label": comparison_label,
                                "value": comparison_value,
                                "detail": str(visual_elements.get("period") or ""),
                            })
                    else:
                        for card in (visual_elements.get("cards") or [])[:4]:
                            if not isinstance(card, dict):
                                continue
                            label = str(card.get("label") or "").strip()
                            value = str(card.get("value") or "").strip()
                            detail = "｜".join(
                                part for part in (
                                    str(card.get("trend") or "").strip(),
                                    str(card.get("detail") or "").strip(),
                                ) if part
                            )
                            if label and value:
                                story_metrics.append({"label": label, "value": value, "detail": detail})
                elif layout == "bar_comparison":
                    bars = [
                        item for item in (visual_elements.get("bars") or [])
                        if isinstance(item, dict) and item.get("label")
                        and isinstance(item.get("numeric_value"), (int, float))
                    ]
                    if len(bars) >= 2:
                        story_chart = {
                            "unit": str(bars[0].get("unit") or ""),
                            "points": [
                                {"label": str(item["label"]), "value": float(item["numeric_value"])}
                                for item in bars[:4]
                            ],
                        }
                        story_lines = [
                            "｜".join(part for part in (
                                str(item.get("period") or "").strip(),
                                str(item.get("detail") or "").strip(),
                            ) if part)
                            for item in bars[:4]
                        ]
                        story_lines = [line for line in story_lines if line]
                elif layout in {"timeline", "timeline_steps", "timeline_visual"}:
                    events = [
                        item for item in (visual_elements.get("events") or [])
                        if isinstance(item, dict) and item.get("title")
                    ]
                    if len(events) >= 2:
                        story_lines = [
                            "｜".join(part for part in (
                                str(item.get("time") or "").strip(),
                                str(item.get("title") or "").strip(),
                                str(item.get("detail") or "").strip()[:54],
                            ) if part)
                            for item in events[:4]
                        ]
                elif layout == "news_highlight":
                    story_lines = [
                        str(visual_elements.get("headline") or "").strip(),
                        str(visual_elements.get("excerpt") or "").strip()[:100],
                        str(visual_elements.get("takeaway") or "").strip(),
                    ]
                    story_lines = [line for line in story_lines if line]
                elif layout in {"quote_impact", "impact_quote"}:
                    story_lines = [
                        str(item).strip()
                        for item in (visual_elements.get("supporting_points") or [])
                        if str(item).strip()
                    ]
                elif layout in {"versus_clash", "versus_split"}:
                    left = visual_elements.get("left_points") or []
                    right = visual_elements.get("right_points") or []
                    left_text = "；".join(str(item).strip() for item in left if str(item).strip())
                    right_text = "；".join(str(item).strip() for item in right if str(item).strip())
                    story_lines = [value for value in (left_text or compare_positive, right_text or compare_risk) if value]

                if ctype == "gauge" and fng_num is not None and not story_metrics:
                    story_metrics.append({
                        "label": "恐懼與貪婪指數",
                        "value": str(fng_num),
                        "detail": "滿分 100",
                    })
                slide_data = {
                    "big": title,
                    "lines": story_lines,
                    "flow_steps": story_flow_steps,
                    "metrics": story_metrics,
                    "chart": story_chart,
                    "layout": story_layout_hint,
                    "label": f"幣看深潛｜每日晨報　{today_str}",
                    "title": title,
                    "topic_title": str(sdata.get("video_title") or sdata.get("topic_title") or sdata.get("title") or today_str),
                    "_narration_text": str(planned_item.get("_narration_text") or planned_item.get("narration_text") or body),
                    "highlights": (
                        [] if layout == "versus_clash"
                        else [line for line in body.splitlines() if line.strip()]
                    ),
                    "body": body,
                    "chart_path": chart_path,
                    "chart_type": ctype,
                    "gauge_value": fng_num,
                    "caption": sdata.get("dca_slide_caption", "") if ctype == "dca" else "",
                    "accent": color,
                    "compact": ctype == "dca",
                    # 投影片渲染用解析出的版型（非劇本 plan 的 layout_type）：plan
                    # 常常全寫 quote_impact，解析版型才是內容決定的真實版型。
                    "layout_type": resolved_layout_type or planned_item.get("layout_type") or "",
                    "_layout_type_explicit": planned_item.get("_layout_type_explicit", False),
                    "highlight_keywords": planned_item.get("highlight_keywords") or [],
                    "visual_elements": visual_elements,
                    "visual_direction": planned_item.get("visual_direction") or {},
                    "narrative_role": planned_item.get("narrative_role") or "",
                    "visual_style": sdata.get("visual_style") or presentation.visual_style_for_format(sdata.get("format_id")),
                    "compare_positive": compare_positive,
                    "compare_risk": compare_risk,
                    "ticker_items": ticker_items,
                    "overlay_text": planned_item.get("overlay_text") or "",
                    "emphasis_words": planned_item.get("emphasis_words") or [],
                    "insights": slide_insights,
                    "insight_labels": {"mvrv": mvrv_info.get("display_name", "MVRV Z-Score")},
                    "broll_path": broll_path,
                    "notebooklm_slide_path": notebooklm_slide_path,
                    "_visual_asset_path": notebooklm_slide_path if studio_visual_eligible else chart_path,
                    "_visual_asset_source": (
                        "notebooklm_studio" if studio_visual_eligible
                        else "native" if chart_path or visual_type in ("chart", "native")
                        else "native"
                    ),
                    "notebooklm_motion": planned_item.get("notebooklm_motion") or "",
                    "visual_direction": planned_item.get("visual_direction") or {},
                    "narrative_role": planned_item.get("narrative_role") or "",
                    "visual_beat": planned_item.get("visual_beat") or "",
                    "visual_type": visual_type,
                    "composition": slide_composition,
                    "visual_query": broll_query,
                    "motion": slide_motion,
                    "transition": slide_transition,
                    "visual_prompt": planned_item.get("visual_prompt") or "",
                    "overlay_duration": max(
                        0.1,
                        slide_durations[idx - 1] - (outro_pause if idx == slide_count else 0.0),
                    ),
                    "reveal_timestamps": slide_reveal_map.get(idx),
                }
                # 內文只剩標題本身的引言頁（_quote_body_duplicates_title）：
                # 改走 episode.tsx 的 quote 分支，它會隱藏重複的標題列
                # （duplicateQuoteTitle），畫面只留一次標題，不再「標題＋
                # 中央重複同一標題的空框」。內容層已無 distinct 句可補，
                # 這是殘留情形的最後防線。
                if planned_item.get("_quote_body_duplicates_title") and str(
                    slide_data.get("layout") or ""
                ) in {"quote_impact", "impact_quote"}:
                    slide_data["layout"] = "quote"
                # 以 Revideo 實際分支驗收相鄰多樣性：plan 字串不同不代表成品
                # 不同（quote_impact 與 impact_quote 在 episode.tsx 走同一條
                # 預設引言分支；metric_spotlight 換 metric_cards 也同分支）。
                # 與上一頁同分支時，依內容改用支援的分支；內容不足時如實保留。
                _temporal_words = ("時間線", "歷程", "演進", "此前", "隨後", "之後", "同日", "階段")
                _branch_context = title + " " + body
                _has_temporal = any(
                    word in _branch_context for word in _temporal_words
                ) or bool(re.search(r"(?:19|20)\d{2}年|\d{1,2}月\d{1,2}日", _branch_context))
                _contrast_words = ("然而", "但是", "相反", "另一方面", "差異", "比較", "對比", "多空", "利多", "風險")
                _has_contrast = any(word in _branch_context for word in _contrast_words)
                render_layout, render_branch = presentation.resolve_episode_branch(
                    str(slide_data.get("layout") or ""),
                    prev_branch=prev_episode_branch,
                    has_chart_points=bool(story_chart and (story_chart.get("points") or [])),
                    has_metrics=bool(story_metrics),
                    has_flow_steps=len(story_flow_steps) >= 2,
                    has_temporal=_has_temporal,
                    has_contrast=_has_contrast,
                    line_count=len(story_lines),
                )
                if render_layout != slide_data.get("layout"):
                    print(
                        f"[Slide Layout] 第 {idx} 張與上一頁同分支，"
                        f"依內容改用 {render_layout}（{render_branch}）。"
                    )
                    slide_data["layout"] = render_layout
                    slide_data["layout_type"] = daily_layout_type_aliases.get(
                        render_layout, render_layout
                    )
                    slide_data["_layout_type_explicit"] = True
                # 逐句口播時間軸交給 Revideo 疊層計畫：長頁（>45 秒／重點）在
                # B-roll 場景改走 beats 逐句重點輪播，而非一張靜態重點撐全頁。
                # 時間為頁內相對秒數；沒有 B-roll 的原生場景不會使用。
                slide_data["_narration_segments"] = [
                    segment for segment in (
                        {
                            "text": str(item.get("text") or ""),
                            "start": round(max(0.0, float(item.get("start_seconds") or 0.0) - slide_start), 3),
                            "duration": round(
                                min(float(item.get("end_seconds") or 0.0), slide_start + slide_duration)
                                - max(float(item.get("start_seconds") or 0.0), slide_start), 3,
                            ),
                        }
                        for item in (narration_segments or [])
                        if float(item.get("end_seconds") or 0.0) > slide_start
                        and float(item.get("start_seconds") or 0.0) < slide_start + slide_duration
                    )
                    if segment["duration"] > 0 and segment["text"].strip()
                ]
                main_visual_timeline[-1]["render_layout"] = render_layout
                main_visual_timeline[-1]["episode_branch"] = render_branch
                prev_episode_branch = render_branch
                prev_render_layout = render_layout
                print(
                    f"[Slide Render] {idx}/{slide_count}｜"
                    f"口播對齊時長 {slide_durations[idx - 1]:.2f}s｜"
                    f"Pixabay={'已套用' if broll_path else '無素材'}｜"
                    f"重點揭示 {slide_reveal_map.get(idx, [])}"
                )
                try:
                    production_core.render_scene(
                        f"daily-{idx:03d}",
                        lambda: render_slide_video(
                            idx,
                            slide_data,
                            slide_durations[idx - 1],
                            slide_reveal_map.get(idx) or [],
                            broll_path,
                            browser,
                            f"Daily｜{today_str}｜第 {idx} 頁",
                            coin_context=_daily_coin_context(title, body),
                            frame_count=max(1, round(slide_durations[idx - 1] * VIDEO_FPS)),
                            output_path=f"p{idx}.mp4",
                            audit_path="daily_slide_layout_audit.jsonl",
                        ),
                        output_path=f"p{idx}.mp4",
                        context="Daily Main",
                    )
                except SlideBudgetSkipped as skipped:
                    # 單張投影片預算修復失敗：以佔位影片＋skip audit row 繼續，
                    # 不終止整輪；後續流程（audit 讀取、checkpoint）與正常頁相同。
                    _write_slide_budget_placeholder(
                        idx, slide_durations[idx - 1],
                        max(1, round(slide_durations[idx - 1] * VIDEO_FPS)),
                        title, "daily_slide_layout_audit.jsonl", str(skipped))
                    print(
                        "[Daily Slide Budget Skip] 第 {} 張文案預算修復失敗，"
                        "改用佔位影片繼續：{}".format(idx, skipped))
                # Count a Studio page only after this scene has rendered successfully.
                write_visual_usage_report("daily", main_visual_timeline, status="in_progress")
                broll_records = production_core.get_broll_scope(slide_broll_scope)
                try:
                    with open("daily_slide_layout_audit.jsonl", "r", encoding="utf-8") as audit_file:
                        audit_rows = [line for line in audit_file if line.strip()]
                    rendered_layout_audit = json.loads(audit_rows[-1]) if audit_rows else None
                except (OSError, json.JSONDecodeError, IndexError):
                    rendered_layout_audit = None
                if not isinstance(rendered_layout_audit, dict) or int(rendered_layout_audit.get("slide") or 0) != idx:
                    raise RuntimeError(f"Daily 第 {idx} 頁缺少對應的逐頁簡報觀察紀錄，禁止寫入不完整快取。")
                # 預算降級連續計數：repaired／skipped 都算降級，連續 ≥3 張才失敗。
                # not_checked 不算降級、但中斷連續鏈（見 _track_consecutive_budget_degraded）。
                consecutive_budget_degraded, _degrade_failed = _track_consecutive_budget_degraded(
                    consecutive_budget_degraded,
                    rendered_layout_audit.get("budget_status"))
                if _degrade_failed:
                    raise RuntimeError(
                        "Daily 連續 3 張投影片文案預算降級（第 {}–{} 張），停止本輪渲染".format(
                            idx - 2, idx))
                checkpoint.save_scene(
                    idx,
                    scene_cache_key,
                    f"p{idx}.mp4",
                    scene_record={
                        "timeline": dict(main_visual_timeline[-1]),
                        "layout_audit": rendered_layout_audit,
                    },
                    broll_record=broll_records,
                )
                checkpoint.flush_if_due()
        finally:
            try:
                checkpoint.flush(force=True)
            finally:
                if browser is not None:
                    browser.close()

    # 主片 B-Roll 覆蓋率驗收：有設定 API Key 卻沒有成功素材時，不再靜默輸出全暗底影片。
    broll_stats = production_core.get_broll_stats(main_broll_scope)[broll_engine.HORIZONTAL]
    coverage = (
        broll_stats["success"] / broll_stats["requested"]
        if broll_stats["requested"] else 0.0
    )
    print(
        f"[Pixabay B-Roll] 主片素材統計：成功 {broll_stats['success']}/"
        f"{broll_stats['requested']}｜失敗 {broll_stats['failed']}｜"
        f"缺少金鑰 {broll_stats['missing_key']}｜覆蓋率 {coverage:.0%}"
    )
    # 版型多樣性摘要以渲染器最終採用的版型為準，不用上游規劃提示代替成片結果。
    layout_audit_by_slide = {}
    with open("daily_slide_layout_audit.jsonl", "r", encoding="utf-8") as audit_file:
        for audit_line in audit_file:
            if not audit_line.strip():
                continue
            try:
                audit_row = json.loads(audit_line)
                slide_number = int(audit_row.get("slide") or 0)
                if slide_number > 0:
                    layout_audit_by_slide[slide_number] = audit_row
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
    expected_slide_numbers = set(range(1, len(main_visual_timeline) + 1))
    if set(layout_audit_by_slide) != expected_slide_numbers:
        raise RuntimeError(
            "Daily 逐頁視覺觀察紀錄不完整："
            f"expected={sorted(expected_slide_numbers)}, actual={sorted(layout_audit_by_slide)}"
        )
    layout_labels = [
        str((layout_audit_by_slide[index].get("slide_metadata") or {}).get("effective_layout") or "unknown")
        for index in range(1, len(main_visual_timeline) + 1)
    ]
    layout_counts = Counter(layout_labels)
    longest_layout_streak = 0
    current_layout_streak = 0
    previous_layout = None
    for layout_name in layout_labels:
        current_layout_streak = current_layout_streak + 1 if layout_name == previous_layout else 1
        longest_layout_streak = max(longest_layout_streak, current_layout_streak)
        previous_layout = layout_name
    layout_diversity_report = {
        "schema_version": 1,
        "pipeline": "daily_main",
        "slide_count": len(layout_labels),
        "unique_layout_count": len(layout_counts),
        "layout_distribution": dict(layout_counts),
        "longest_consecutive_same_layout": longest_layout_streak,
        "layout_sequence": layout_labels,
        "note": "內容語意優先；不要求每集使用全部版型。",
    }
    # 字級下限觀測（驗收項目 6）：逐頁 audit 已量測的最小內文字級（telemetry
    # 宣告值），低於 42px 的頁數如實列出，不只信 truncated 旗標。注意：
    # episode.tsx 內文下限 MIN_BODY_FONT_PX=42、badge 46px，overlay
    # （B-roll）場景字級由 slide_overlay_plan 守在 42px 以上；此處數字是
    # renderer 宣告值、非像素實測。這裡只觀測、不設關卡。
    _body_font_sizes = [
        (layout_audit_by_slide[index].get("typography") or {}).get("minimum_body_font_size_px")
        for index in range(1, len(main_visual_timeline) + 1)
    ]
    _body_font_sizes = [size for size in _body_font_sizes if isinstance(size, (int, float))]
    layout_diversity_report["minimum_body_font_size_px"] = (
        min(_body_font_sizes) if _body_font_sizes else None
    )
    layout_diversity_report["slides_below_42px_body_font"] = sum(
        1 for size in _body_font_sizes if size < 42
    )
    layout_diversity_report["body_font_floor_note"] = (
        "內文字級為 renderer 宣告值（episode.tsx 下限 42px、badge 46px；"
        "overlay 場景守 42px），非像素實測；slides_below_42px_body_font "
        "與 minimum_body_font_size_px 同源計算。"
    )
    with open("daily_slide_layout_summary.json", "w", encoding="utf-8") as layout_file:
        json.dump(layout_diversity_report, layout_file, ensure_ascii=False, indent=2)
        layout_file.write("\n")
    print("[Daily Layout Diversity] " + json.dumps(layout_diversity_report, ensure_ascii=False))

    # 主片投影片時間軸品質紀錄：保留旁白錨點、停留時間、版型與 B-Roll 實際來源。
    # 靜止切點計畫：單張投影片超過 15 秒就排一次圖表特寫／B-roll／數字動畫，
    # 避免 Run 48762566872 的 30 秒靜止段重演；計畫寫進 manifest 供 QA 核對。
    from media.visual_qa import plan_still_breaks
    still_break_plan = plan_still_breaks(
        [item["start"] for item in main_visual_timeline],
        [item["duration_seconds"] for item in main_visual_timeline],
    )
    total_slide_seconds = sum(item["duration_seconds"] for item in main_visual_timeline)
    broll_seconds = sum(
        float(item.get("pixabay_seconds") or 0.0)
        for item in main_visual_timeline
    )
    native_fallback_seconds = sum(
        float(item.get("native_fallback_seconds") or 0.0)
        for item in main_visual_timeline
    )
    production_core.write_broll_output_report(
        "main_broll_manifest.json",
        scope=main_broll_scope,
        report_pipeline="daily_main",
        timeline=main_visual_timeline,
        extra={
            "slide_count": len(main_visual_timeline),
            "layout_distribution": dict(layout_counts),
            "unique_layout_count": len(layout_counts),
            "longest_consecutive_same_layout": longest_layout_streak,
            "total_slide_seconds": round(total_slide_seconds, 3),
            "pixabay_slide_seconds": round(broll_seconds, 3),
            "native_fallback_seconds": round(native_fallback_seconds, 3),
            "pixabay_time_coverage": round(
                broll_seconds / total_slide_seconds, 4
            ) if total_slide_seconds else 0.0,
            "native_fallback_time_coverage": round(
                native_fallback_seconds / total_slide_seconds, 4
            ) if total_slide_seconds else 0.0,
            "longest_slide_seconds": round(
                max((item["duration_seconds"] for item in main_visual_timeline), default=0.0),
                3,
            ),
            "still_break_plan": still_break_plan,
            "slides_over_still_limit": sum(
                1 for item in main_visual_timeline
                if float(item["duration_seconds"]) > 15.0
            ),
            # 結尾證據：片尾長度、結尾章節與訂閱 CTA 文案，供 QA 核對結尾卡。
            "ending": {
                "outro_duration_seconds": round(outro_duration, 3),
                "closing_chapter": "片尾互動與推薦影片",
                "outro_cta": ENDING_CTA_TITLE,
            },
            "timeline_source": "NarrationTimeline slide anchors + TTS durations",
            "subtitle_timeline": subtitle_timeline,
            "narration_segments": narration_segments,
            "slide_layout_audit": [
                layout_audit_by_slide[index]
                for index in sorted(layout_audit_by_slide)
            ],
            "subtitle_window": {
                "start_seconds": round(hook_dur, 3),
                "end_seconds": round(speech_end_t, 3),
            },
        },
    )
    studio_usage_report = write_visual_usage_report(
        "daily", main_visual_timeline, status="completed"
    )
    print("[NotebookLM Visual Usage] " + json.dumps({
        "attached": studio_usage_report["attached_scene_count"],
        "selected": studio_usage_report["selected_scene_count"],
        "not_selected": len(studio_usage_report["not_selected_scenes"]),
    }, ensure_ascii=False))
    print(
        f"[Visual QA] 主片時間軸已輸出：{len(main_visual_timeline)} 張投影片｜"
        f"最長停留 {max((item['duration_seconds'] for item in main_visual_timeline), default=0.0):.2f}s｜"
        f"B-Roll 時間覆蓋 {broll_seconds / total_slide_seconds:.0%}"
        if total_slide_seconds else
        "[Visual QA] 主片時間軸為空，請檢查投影片錨點。"
    )
    if still_break_plan:
        print("[Visual QA] 靜止切點計畫：" + json.dumps(still_break_plan, ensure_ascii=False))

    # 覆蓋率只作為品質觀察，不作為製片阻擋條件。
    # Pixabay API/金鑰/配額屬外部依賴；失敗時已由每頁原生動態簡報接手。
    if os.environ.get("PIXABAY_API_KEY", "").strip():
        try:
            min_coverage = float(os.environ.get("PIXABAY_MIN_COVERAGE", "0.5"))
        except (TypeError, ValueError):
            min_coverage = 0.5
        if broll_stats["requested"] and coverage < min_coverage:
            print(
                f"[Pixabay B-Roll] 品質警告：覆蓋率 {coverage:.0%}，"
                f"低於參考值 {min_coverage:.0%}；不阻擋主片輸出。"
            )
    elif broll_stats["requested"]:
        print(
            "[Pixabay B-Roll] 品質警告：未設定 PIXABAY_API_KEY；"
            "本集使用原生動態簡報備援，繼續輸出主片。"
        )

    create_outro_frame()
    if has_intro_video:
        source_frame_count = probe_video_frame_count("info.mp4")
        # P0：主持人動畫框放大到畫面寬度三分之一以上（0.40 × 0.62），不再是小圖。
        intro_filter, intro_geometry = build_intro_animation_filter(
            MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT,
            intro_animation_duration,
            VIDEO_FPS, source_frame_count,
            box_width_ratio=0.40, box_height_ratio=0.62,
        )
        print(f"[Intro] contain safe area: {intro_geometry}")
        # P0：片頭前 4 秒是全幅 Hook 卡（主標事實大字＋副標疑問／評論），之後接品牌動畫；
        # 總片頭長度不變，下游音訊與字幕錨點不用改。
        hook_stat = ""
        # Hook 卡價格取劇本快取（單一事實來源，與口播同一組數字）；劇本沒有才退回 mdata。
        # _script_pct 是帶語意標籤的 TaggedPercent（run 49131675876：
        # 成交量增幅不得寫進價格括號）；build_hook_stat_line 按語意選句式，
        # 與說明欄／縮圖／首評論共用同一組數字。
        _script_price, _script_pct, _script_fng = script_market_numbers_tagged(sdata, mdata)
        fng_value = _script_fng if _script_fng is not None else mdata.get("fng_num")
        hook_stat = build_hook_stat_line(
            presentation.format_usd(_script_price) if _script_price not in (None, "") else None,
            _script_pct,
            fng_value,
        )
        # Hook 卡與導讀卡共用同一改寫後短標題（第六輪）：hook_card_title
        # 保證不斷句、不把 RSI 值寫成價格；導讀卡不再吃 [:30] 截斷句。
        hook_title = hook_card_title(str(sdata.get("hook_title") or intro_topic))
        hook_subtitle = str(sdata.get("hook_subtitle") or "").strip()
        _, hook_audit = render_intro_with_hook_card(
            width=MAIN_VIDEO_WIDTH, height=MAIN_VIDEO_HEIGHT,
            get_system_font_path=get_system_font_path,
            hook_title=hook_title,
            hook_subtitle=hook_subtitle,
            stat_line=hook_stat,
            intro_input_args=[
                "-loop", "1", "-framerate", str(VIDEO_FPS),
                "-i", "intro_frame.png", "-i", "info.mp4",
            ],
            intro_filter=intro_filter,
            duration=HOOK_CARD_SECONDS + intro_animation_duration, fps=VIDEO_FPS, crf=VIDEO_CRF, preset="medium",
        )
        # Hook 卡納入版型驗收：實測幾何寫進逐頁 layout audit（slide 0，
        # 不計入投影片完整性檢查）；geometry_ok=False 時
        # render_intro_with_hook_card 已大聲失敗，不會走到這裡。
        hook_audit_row = dict(hook_audit)
        hook_audit_row.update({
            "kind": "hook_card", "slide": 0,
            "passed": bool(hook_audit.get("geometry_ok")),
            "frame": "hook_card.png",
        })
        with open("daily_slide_layout_audit.jsonl", "a", encoding="utf-8") as audit_file:
            audit_file.write(json.dumps(hook_audit_row, ensure_ascii=False) + "\n")
        print("[SLIDE_LAYOUT_AUDIT] " + json.dumps(hook_audit_row, ensure_ascii=False))

    create_outro_video(outro_duration)
    episode_segments = []
    _slide_clips = [f"p{i}.mp4" for i in range(1, slide_count + 1)]
    if has_intro_video:
        episode_segments.append(("hook_card.mp4", None))
        episode_segments.extend(
            (path, None) for path in insert_clip_at_offset(
                _slide_clips,
                [float(d) for d in slide_durations], key_dur,
                "intro_body.mp4", work_prefix="opening_split"))
    else:
        episode_segments.extend((path, None) for path in _slide_clips)
    episode_segments.append(("outro.mp4", None))

    base_concat_started_at = time.monotonic()
    assembly_result = assemble_episode_segments(
        episode_segments, "list.txt", "base.mp4", label="Daily Main"
    )
    record_stage(
        "base_video_concat", time.monotonic() - base_concat_started_at,
        segment_count=assembly_result["segment_count"],
        output_size_bytes=assembly_result["output_size_bytes"],
    )

    # 依章節切換、敘事角色、重點揭示與主持人反應編排分層音效（whoosh／pop／impact／chime／riser）。
    from media.audio import plan_episode_sfx_cues
    from media.emotional_reactions import build_reaction_intervals

    ordered_slide_numbers = sorted(slide_start_times)
    daily_slide_starts = [slide_start_times[number] for number in ordered_slide_numbers]
    daily_scene_roles = []
    for number in ordered_slide_numbers:
        planned_item = (
            planned_slides[number - 1]
            if planned_slides and 0 <= number - 1 < len(planned_slides)
            else {}
        )
        daily_scene_roles.append(
            (planned_item.get("visual_direction") or {}).get("narrative_role")
            or planned_item.get("narrative_role")
            or ""
        )
    daily_reveal_cues = []
    for slide_number, reveal_times in (slide_reveal_map or {}).items():
        try:
            slide_origin = float(slide_start_times.get(slide_number, 0.0))
        except (TypeError, ValueError):
            continue
        for reveal_time in reveal_times or []:
            try:
                _cue_speech = (slide_speech_start_times.get(slide_number, 0.0)
                               + float(reveal_time))
                cue = hook_dur + _cue_speech + (
                    intro_dur if has_intro_video and _cue_speech >= key_dur
                    else 0.0)
            except (TypeError, ValueError):
                continue
            if cue > slide_origin + 0.35:
                daily_reveal_cues.append(cue)
    daily_reactions_for_sfx = build_reaction_intervals(subtitle_timeline, speaker_intervals)
    sfx_cue_times = plan_episode_sfx_cues(
        daily_slide_starts,
        reveal_cues=daily_reveal_cues,
        scene_roles=daily_scene_roles,
        reaction_intervals=daily_reactions_for_sfx,
        duration_seconds=(hook_dur + intro_dur + speech_elapsed
                          + outro_pause + outro_duration),
    )

    # 6–7. Daily 與 Mini Story 共用同一個主片最終合成／驗收核心。
    actual_video_duration = hook_dur + intro_dur + speech_elapsed + outro_pause + outro_duration
    finalized = production_core.finalize_narrated_output(
        speech_path="podcast.mp3",
        mixed_audio_path="podcast_bed.mp3",
        transition_times=sfx_cue_times,
        base_video_path="base.mp4",
        output_video_path="output.mp4",
        subtitle_path="subs.ass",
        speaker_intervals=speaker_intervals,
        speech_start=hook_dur,
        speech_end=speech_end_t,
        expected_duration=actual_video_duration,
        mix_audio=mix_voice_with_bed,
        mux_video=lambda **kwargs: mux_speaker_avatars(
            kwargs["base_video_path"], kwargs["audio_path"], kwargs["output_path"],
            kwargs["speaker_intervals"], kwargs["speech_start"], kwargs["speech_end"],
            reaction_intervals=kwargs["reaction_intervals"],
            exclude_intervals=[(hook_dur + key_dur,
                                hook_dur + key_dur + intro_dur)]
            if has_intro_video else [],
        ),
        subtitle_events=subtitle_timeline,
        reaction_report_path="main_host_reactions.json",
        output_label="Daily Main",
        # 音效時間軸進 integrity 報告（2026-12-13 修復項目 8）。
        sfx_cues=sfx_cue_times,
        integrity_extra={
            "intro_duration_seconds": round(intro_dur, 3),
            "opening": opening,
            "outro_duration_seconds": round(outro_duration, 3),
        },
    )
    verified_duration = finalized["verified_duration"]

    # 8. 計算章節時間軸：單一來源 build_daily_chapters 一次生成
    # chapter_entries（mp4 內嵌）與 chapter_lines（說明欄／bundle），
    # 三處逐條一致；邊界規則與宣稱口徑見該函式（首章 00:00、每章
    # ≥10 秒、未滿 10 秒的圖卡併入前一章）。
    chapter_entries, chapter_lines = build_daily_chapters(
        slide_start_times,
        [title for title, _, _, _ in slides_cfg],
        slide_count,
        has_intro_video=has_intro_video,
        intro_animation_duration=intro_video_duration,
        outro_start_seconds=hook_dur + intro_dur + speech_elapsed + outro_pause,
        video_duration_seconds=actual_video_duration,
    )
    # 章節也要寫進 mp4 容器（不只描述欄）：過去 publish_bundle.json 有章節，
    # ffprobe 卻顯示 0 章（2026-12-13）。在母帶完成後以 -c copy 重混寫入。
    # 內嵌成功會就地改寫 output.mp4，輔助函式會重新驗收並更新登記。
    _embed_chapters_and_revalidate(
        production_core, "output.mp4", chapter_entries, actual_video_duration
    )

    # 說明欄數據塊取劇本數字（單一事實來源，與口播／標題同一組）：
    # 劇本缺價時在此大聲失敗，不拿渲染時 mdata 數字湊——縮圖稍後同樣
    # 呼叫 script_market_numbers_tagged，兩路數字必然一致。
    # _desc_pct 是帶語意標籤的 TaggedPercent，build_daily_description
    # 按語意選句式（run 49131675876：成交量增幅不得標成 24H 漲幅）。
    _desc_price, _desc_pct, _desc_fng = script_market_numbers_tagged(sdata, mdata)
    v_desc = build_daily_description(
        today_str=today_str,
        slide_count=slide_count,
        chapter_lines=chapter_lines,
        price_value=_desc_price,
        pct_value=_desc_pct,
        fng_num=_desc_fng,
    )

    # 9. 製作封面縮圖 thumb.jpg
    hook = _daily_thumb_hook(mdata, sdata)
    # 縮圖數據條價格取劇本快取（單一事實來源，與口播同一組數字）；劇本沒有才退回 mdata。
    # _thumb_pct 是帶語意標籤的 TaggedPercent：pct_text 取 display_text()
    # （口徑＋數值，例如「近30日現貨成交量 +52.65%」），不再把裸數字
    # 一律當 24H（run 49131675876：同一錯誤字串被數據塊、縮圖共用的根源）。
    _thumb_price, _thumb_pct, _thumb_fng = _desc_price, _desc_pct, _desc_fng
    pct_value = _thumb_pct
    price_value = _thumb_price
    thumb_fng_num = _thumb_fng if _thumb_fng is not None else fng_num
    price_text = presentation.format_usd(price_value) if price_value not in (None, "") else "資料未取得"
    pct_text = _thumb_pct.display_text() if _thumb_pct is not None else "資料未取得"
    # P0：封面不再用右側三徽章，也不再拿無關的 Pixabay 素材照片當封面底圖。
    # 只留一個最大數字徽章（BTC 現價）放底部橫條，其餘數據跟著進橫條；
    # 右側固定放主持人頭像 avatar.png，建立頻道品牌識別。
    from media.thumbnails import build_daily_thumb_bottom_stats, mobile_thumb_preview

    bottom_stats = build_daily_thumb_bottom_stats(price_text, pct_text, thumb_fng_num)
    t_img = Image.new("RGB", (MAIN_VIDEO_WIDTH, MAIN_VIDEO_HEIGHT), "#070b14")
    _draw_impact_thumb(
        t_img, hook, [],
        (1280, 80, 560, 560) if os.path.exists("avatar.png") else None,
        bottom_stats=bottom_stats,
    )
    thumb_path = "thumb.jpg"
    t_img.save(thumb_path, "JPEG", quality=92)
    # P0：同步產出 360px 手機縮圖，發布前先看小圖能不能讀出標題與最大數字。
    mobile_thumb_preview(t_img).save("thumb_mobile_360.jpg", "JPEG", quality=90)
    record_stage(
        "main_render_total", time.monotonic() - render_started_at,
        slide_count=slide_count,
        expected_video_seconds=round(actual_video_duration, 3),
        verified_video_seconds=round(verified_duration, 3),
    )

    return {
        "output_path": "output.mp4",
        "thumb_path": thumb_path,
        "v_desc": v_desc,
        "chapter_lines": chapter_lines,
        "video_title": sdata["video_title"],
    }


# ── Shorts 9:16 短片影音合成 ──────────────────────────────────────────

from media.short_renderer import render_short_video as _render_short_video_impl
