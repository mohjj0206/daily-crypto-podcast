"""34 種簡報技巧的跨線共用能力介面（Mo 2026-12-16 18:40）。

方向定版：不是只排除無意義縮放，而是每個能生成影片的程式都要
「有能力使用」技巧庫。技巧的繪製/揭示實作只有一份
（media/scene_engine/presentation.py），本模組把它包裝成各線可
import 的介面：依型態取適合子集（好書左視覺右條列、Shorts 直式、
喵懂春聯、老莫電視卡不硬套日報版面），但圖表類型、逐項 reveal、
count-up 能力共用。HTML 線（好書/story、Shorts、教學）用
technique_frames_html() 取得逐幀揭示的 <img> 堆疊 markup，
PIL 線（日報、老莫）直接 render_technique()。

spec 格式與 scene_engine 相同：
{"title_zh":..., "series":[{"label","value","display","highlight",
"time_label"}], "events":[...], "is_share":bool, "is_trend":bool,
"chart_type":..., "source_note":"幣圈報報整理"}
"""
from __future__ import annotations

import base64
import html
import io
import re

from PIL import Image

from media.scene_engine import presentation as _pres

ALL_TECHNIQUES = dict(_pres.ALL_TECHNIQUES)

# 2026-12-19 疊加技巧接正式產線（Mo：全部技巧輪流用）：10 項
# LEARNED_TECHNIQUES 與四函式由 presentation_techniques 提供，
# choose_for_line 每幕選 1 項疊加並記入該線歷史，長期未用優先。
from presentation_techniques import (  # noqa: E402
    LEARNED_TECHNIQUES, choose_overlay_techniques,
    draw_emphasis, keyword_sync_reveal, simplified_redraw_plan,
    storyboard_alignment_check, technique_inventory)

# 各線適合子集（型態區別不混用；子集外技巧不是不能畫，是版面不合）
LINE_TECHNIQUES: dict[str, tuple[str, ...]] = {
    # 日報：全 34 種（scene_engine 既有輪替）
    "daily": tuple(_pres.ALL_TECHNIQUES),
    # 好書深潛/story：左視覺區放數據圖，文字卡類與右條列重複故排除
    "book": (
        "line_trend", "candlestick", "column_compare", "bar_compare",
        "share_bar", "pie_chart", "donut_share", "ranking_list",
        "heatmap_tiles", "vs_cards", "progress_ring", "milestone_steps",
        "flow_arrows", "mini_bars_array", "timeline_events",
        "gauge_arc", "index_gauge", "price_change", "bignum_cards",
        "waterfall", "area_stack", "radar", "funnel", "scatter",
        "thermometer", "number_impact", "checklist_card",
        "translucent_card",
    ),
    # Shorts 直式：大字/儀表/排行類在 9:16 中央安全區可讀；
    # 寬幅走勢/散點/雷達在直式判讀差，排除
    "shorts": (
        "number_impact", "full_bigtext", "bignum_cards", "vs_cards",
        "ranking_list", "heatmap_tiles", "gauge_arc", "index_gauge",
        "progress_ring", "thermometer", "price_change", "bar_compare",
        "column_compare", "share_bar", "donut_share", "headline_card",
        "news_card", "quote_card", "checklist_card", "countdown_card",
        "milestone_steps", "flow_arrows",
    ),
    # 喵懂幣圈教學：概念講解用圖表＋步驟＋清單，春聯/主持不變
    "tutorial": (
        "line_trend", "candlestick", "column_compare", "bar_compare",
        "share_bar", "pie_chart", "donut_share", "ranking_list",
        "vs_cards", "progress_ring", "milestone_steps", "flow_arrows",
        "timeline_events", "gauge_arc", "bignum_cards", "waterfall",
        "area_stack", "funnel", "thermometer", "number_impact",
        "checklist_card", "quote_card", "headline_card", "news_card",
        "section_title", "countdown_card", "heatmap_tiles",
        "mini_bars_array", "price_change", "index_gauge",
    ),
    # 老莫電視卡：螢幕區約 1200x700，數據幕用圖表/儀表/排行
    "laomo": (
        "line_trend", "candlestick", "column_compare", "bar_compare",
        "share_bar", "donut_share", "ranking_list", "heatmap_tiles",
        "vs_cards", "progress_ring", "milestone_steps", "flow_arrows",
        "timeline_events", "gauge_arc", "index_gauge", "price_change",
        "bignum_cards", "waterfall", "funnel", "thermometer",
        "number_impact", "headline_card", "checklist_card",
        "mini_bars_array", "area_stack",
    ),
    # 專題/Mini Story：與 story 同引擎，子集同 book 再加文字卡
    "story": (
        "line_trend", "candlestick", "column_compare", "bar_compare",
        "share_bar", "pie_chart", "donut_share", "ranking_list",
        "heatmap_tiles", "vs_cards", "progress_ring", "milestone_steps",
        "flow_arrows", "mini_bars_array", "timeline_events",
        "gauge_arc", "index_gauge", "price_change", "bignum_cards",
        "waterfall", "area_stack", "radar", "funnel", "scatter",
        "thermometer", "number_impact", "section_title",
        "translucent_card", "full_bigtext", "checklist_card",
        "news_card", "quote_card", "headline_card", "countdown_card",
    ),
}


# 文字卡類技巧（元素分類：與條列/主持台詞重複時不該出現，見
# docs/CHANNEL_ELEMENT_CLASSIFICATION.md）。好書子集已排除；
# 喵懂 chart 幕限定數據類，不得選到這些。
TEXT_CARD_TECHNIQUES = (
    "full_bigtext", "headline_card", "news_card", "quote_card",
    "section_title", "countdown_card",
)

# 喵懂教學 chart 幕可用子集：tutorial 子集去掉文字卡與清單卡
# （checklist 與教學卡步驟/真相文重複），只留數據類。
TUTORIAL_CHART_TECHNIQUES = tuple(
    t for t in LINE_TECHNIQUES["tutorial"]
    if t not in TEXT_CARD_TECHNIQUES and t != "checklist_card"
)


def resolve_story_line(line=None) -> str:
    """story_slides 產線判定：明確傳參優先，其次 PRESENTATION_LINE
    環境變數，再其次好書入口的 BOOK_DEEP_DIVE 預建檔標記，預設
    story。好書必須走 book 子集，不可誤用 story 全集。"""
    import os
    candidate = str(
        line or os.getenv("PRESENTATION_LINE", "")).strip().lower()
    if candidate in ("book", "story", "beginner"):
        return candidate
    if os.getenv("MINI_STORY_PREBUILT_FILE", "").strip().upper() \
            == "BOOK_DEEP_DIVE.JSON":
        return "book"
    return "story"


# 版型別名（Mo 2026-12-19 輪替擴及所有版型）：新手課程走
# 好書左視覺右條列子集、喵懂幣圈走教學子集，各自有獨立
# 歷史檔（presentation_history_beginner.json /
# _miaodong.json），不與好書/教學互相污染輪替。
LINE_ALIASES = {"beginner": "book", "miaodong": "tutorial"}


def line_techniques(line: str) -> tuple[str, ...]:
    line = LINE_ALIASES.get(line, line)
    if line not in LINE_TECHNIQUES:
        raise ValueError(f"未知產線 {line!r}，可用：{sorted(LINE_TECHNIQUES)}")
    return LINE_TECHNIQUES[line]


def capability_report() -> dict:
    """各線能用幾種技巧（能力盤查的程式真相，非文件宣稱）。"""
    return {
        line: {"count": len(techs), "techniques": list(techs)}
        for line, techs in LINE_TECHNIQUES.items()
    }


# 各線本集已用 combo（程序內）：呼叫端忘傳 used 也不會同集
# 重複同一版型；跨集歷史預設讀該線歷史檔（Mo 2026-12-18：
# 禁止固定簡報版型，34 種依數據性質輪流、每條線適用）。
_PROCESS_USED: dict[str, list[str]] = {}


def reset_line_episode(line: str | None = None) -> None:
    if line is None:
        _PROCESS_USED.clear()
    else:
        _PROCESS_USED.pop(line, None)


def record_line_episode(line: str, date_str: str,
                        combos=None) -> list[dict]:
    """正式產出後把本集 combo 寫入該線歷史（test 不要呼叫）。

    combos 可補傳不經 choose_for_line 的實際版型（例如老莫劇本
    明寫的 technique，記為 f"{technique}/full"），與程序內已用
    清單合併去重。寫入成功後清空程序內清單，同一程序產第二支
    （主片＋Shorts）不會把上一支 combo 重記進下一支。"""
    from media.material_system import record_line_history
    merged: list[str] = []
    for combo in list(_PROCESS_USED.get(line) or []) + list(combos or []):
        combo = str(combo).strip()
        if combo and combo not in merged:
            merged.append(combo)
    if not merged:
        return []
    history = record_line_history(line, date_str, merged)
    _PROCESS_USED.pop(line, None)
    return history


def taipei_now_key(prefix: str = "") -> str:
    """歷史 episode key：台北時間 ISO 日期時間（同日多支不互相覆蓋）。"""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone(timedelta(hours=8)))
    stamp = now.strftime("%Y-%m-%dT%H%M%S")
    return f"{prefix}-{stamp}" if prefix else stamp


def record_line_episode_best_effort(line: str, episode_key: str,
                                    combos=None,
                                    is_test=None) -> list[dict]:
    """產出完成點的歷史寫入（Mo 2026-12-18 收尾接線）。

    best-effort：失敗只印 log、絕不擋片。test 產出不寫，避免
    測試污染輪替；is_test 未傳時讀 TEST_MODE 環境變數。
    RECORD_PRESENTATION_HISTORY=true 可強制寫入（好書正式渲染
    子程序被強制 TEST_MODE=true、由父程序依正式/test 傳入），
    =false 強制不寫。episode_key 同值重寫會取代舊紀錄（同集
    重做），不同集必須不同 key（Shorts 一天多支用時間 key）。"""
    import os
    flag = os.environ.get("RECORD_PRESENTATION_HISTORY", "") \
        .strip().lower()
    if flag in ("0", "false", "no"):
        print(f"[PresentationHistory] {line} 歷史寫入略過"
              "（RECORD_PRESENTATION_HISTORY=false）")
        return []
    if is_test is None:
        is_test = os.environ.get("TEST_MODE", "").strip().lower() \
            in ("1", "true", "yes")
    if is_test and flag not in ("1", "true", "yes"):
        print(f"[PresentationHistory] {line} test 產出不寫版型歷史")
        return []
    try:
        history = record_line_episode(line, episode_key, combos=combos)
    except Exception as err:  # noqa: BLE001 - best-effort 不擋片
        print(f"[PresentationHistory] {line} 版型歷史寫入失敗"
              f"（不擋片）：{err}")
        return []
    if history:
        print(f"[PresentationHistory] {line} 本集版型已寫入歷史"
              f"（{episode_key}，共 {len(history)} 集紀錄）")
    else:
        print(f"[PresentationHistory] {line} 本集未用技巧版型，"
              "無歷史可寫")
    return history


def choose_for_line(line: str, spec: dict, history=None,
                    used_this_episode=None, techniques=None) -> dict:
    """在該線子集內用既有決定性輪替選技巧（重用 choose_presentation
    的數據守門/去重/跨集輪替；選到子集外就把該 combo 加入已用清單
    以 +1000 懲罰重選，直到落入子集）。

    techniques 可再縮小可用範圍（與該線子集取交集），例如喵懂
    chart 幕限定數據類技巧 TUTORIAL_CHART_TECHNIQUES。"""
    allowed = set(line_techniques(line))
    if techniques is not None:
        allowed &= set(techniques)
        if not allowed:
            raise ValueError(f"{line} 子集與限定技巧無交集")
    if history is None:
        from media.material_system import load_line_history
        history = load_line_history(line)
    used = list(used_this_episode or [])
    for combo in _PROCESS_USED.get(line) or []:
        if combo not in used:
            used.append(combo)
    for _ in range(len(_pres.ALL_TECHNIQUES) * len(_pres.LAYOUTS) + 1):
        pick = _pres.choose_presentation(spec, history or [], used)
        if pick["chart_type"] in allowed:
            pick = dict(pick)
            pick["line"] = line
            _PROCESS_USED.setdefault(line, []).append(pick["combo"])
            _used_overlay = [c.split("/")[0] for c in
                             _PROCESS_USED.get(line) or []
                             if c.endswith("/overlay")]
            # 資格 context 依產線帶入（2026-12-22 早上審計 C4/B附帶）：
            # shorts 直式才選得到 9:16 框、laomo 才選得到老莫技巧；
            # scene text 用 spec 真實標題/旁白，不再寫死空字串假情境。
            _ctx = {"is_vertical": line == "shorts",
                    "is_laomo": line == "laomo",
                    "dual_host": line not in ("laomo", "tutorial",
                                              "miaodong")}
            _overlay = choose_overlay_techniques(
                history or [], count=1,
                used_this_episode=_used_overlay,
                scene={"scene_type": spec.get("scene_type") or "chart",
                       "text": str(spec.get("text")
                                   or spec.get("title_zh") or ""),
                       "slide_title": spec.get("title_zh") or "",
                       "speaker": spec.get("speaker") or "female"},
                spec=spec, context=_ctx)
            pick["overlay_techniques"] = _overlay
            # validate_scene 生產 gate（2026-12-23 下午審計）：此前
            # 只有測試呼叫，定版技巧從未在生產核對。依 spec 真實
            # 欄位組 scene 檢查，違規印 log 並附在 pick 供上層
            # 自檢清單引用；警告級不擋片（與 CTA 檢查同級）。
            try:
                from presentation_techniques import (
                    OBJECTIFICATION, validate_scene)
                _kind = str(spec.get("kind") or "")
                _scene = {
                    "data_type": _kind if _kind in OBJECTIFICATION
                    else None,
                    "objectification": OBJECTIFICATION.get(_kind),
                    "narration_aligned": bool(
                        spec.get("text") or spec.get("title_zh")
                        or spec.get("series")),
                    "reveal": "stepwise_with_narration",
                    "kicker": spec.get("kicker") or line,
                    "headline": spec.get("title_zh")
                    or spec.get("headline") or pick["chart_type"],
                    "label_source": spec.get("source_note")
                    or spec.get("source") or "幣圈報報整理",
                    "format": line,
                    "transition": "hard_cut",
                }
                pick["scene_violations"] = validate_scene(_scene)
                if pick["scene_violations"]:
                    print("[SceneGate] " + line + " "
                          + pick["combo"] + " 違規："
                          + "；".join(pick["scene_violations"]))
            except Exception as _gate_err:  # gate 失敗不擋片
                pick["scene_violations"] = []
                print(f"[SceneGate] 檢查略過：{_gate_err}")
            for _t in _overlay:
                _PROCESS_USED[line].append(f"{_t}/overlay")
            return pick
        used.append(pick["combo"])
    raise RuntimeError(f"{line} 子集內無可用技巧（spec 數據性質不合）")


def _fit(img: Image.Image, size: tuple[int, int], mode: str) -> Image.Image:
    """把 1920x1080 技巧幀放進目標尺寸：contain 留邊、cover 裁切。"""
    tw, th = size
    if img.size == (tw, th):
        return img
    if mode == "cover":
        scale = max(tw / img.width, th / img.height)
        resized = img.resize(
            (max(tw, round(img.width * scale)),
             max(th, round(img.height * scale))), Image.LANCZOS)
        x = (resized.width - tw) // 2
        y = (resized.height - th) // 2
        return resized.crop((x, y, x + tw, y + th))
    scale = min(tw / img.width, th / img.height)
    resized = img.resize(
        (max(1, round(img.width * scale)),
         max(1, round(img.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGB", (tw, th), (7, 11, 20))
    canvas.paste(resized, ((tw - resized.width) // 2,
                           (th - resized.height) // 2))
    return canvas


def render_technique(spec: dict, technique: str,
                     size: tuple[int, int] = (1920, 1080),
                     emphasis: float = 1.0, layout: str = "full",
                     fit: str = "contain") -> Image.Image:
    """繪製單一技巧一幀到目標尺寸（emphasis 驅動逐項揭示/count-up）。"""
    if technique not in _pres.ALL_TECHNIQUES:
        raise ValueError(f"未知技巧 {technique!r}")
    img = _pres.render_presentation(
        spec, {"chart_type": technique, "layout": layout}, emphasis)
    # fallback 接 overlay（2026-12-22 技巧審計：choose_for_line
    # 選了 overlay 但 render_technique 不畫，applied 假證據）：
    # spec 帶 overlay_techniques 時實際繪製並像素驗證。
    _overlay = spec.get("overlay_techniques") or []
    if _overlay:
        try:
            from media.v2_overlay import (
                DRAWABLE_OVERLAY_TECHNIQUES, apply_v2_overlay_image,
                changed_pixel_count)
            _scene = dict(spec)
            _scene["_base_has_content"] = True
            _scene.setdefault("slide_title", spec.get("title_zh"))
            for _tech in _overlay:
                if _tech not in DRAWABLE_OVERLAY_TECHNIQUES:
                    continue
                _next = apply_v2_overlay_image(img, _tech, _scene)
                if changed_pixel_count(img, _next) > 200:
                    img = _next
        except Exception:
            pass
    img = _fit(img.convert("RGB"), size, fit)
    # 新手友善（Mo 2026-12-16）：spec 帶 indicator(s) 時，圖卡底部
    # 必加判讀範圍條（區間標籤＋當前值位置＋白話），不准裸數字。
    inds = spec.get("indicators") or (
        [spec["indicator"]] if spec.get("indicator") else [])
    if inds:
        from media.indicator_ranges import draw_range_bar
        from PIL import ImageDraw
        inds = inds[:2]
        band = 152 * len(inds) + 16
        d = ImageDraw.Draw(img)
        d.rectangle([0, img.height - band, img.width, img.height],
                    fill=(7, 11, 20))
        for i, ind in enumerate(inds):
            y0 = img.height - band + 8 + i * 152
            draw_range_bar(img, (48, y0, img.width - 48, y0 + 146),
                           ind["key"], float(ind["value"]))
    return img


def render_technique_frames(spec: dict, technique: str,
                            size: tuple[int, int] = (1920, 1080),
                            steps: int = 4, layout: str = "full",
                            fit: str = "contain") -> list[Image.Image]:
    """emphasis 0.3→1.0 的揭示幀序列（與日報同一揭示節奏下限 0.3）。"""
    steps = max(2, steps)
    frames = []
    for i in range(steps):
        p = i / (steps - 1)
        emphasis = 0.3 + 0.7 * (p * p * (3 - 2 * p))  # smoothstep
        frames.append(render_technique(spec, technique, size, emphasis,
                                       layout, fit))
    return frames


TECHNIQUE_FRAMES_CSS = """
.technique-frames { position:relative; width:100%; height:100%;
  min-height:0; overflow:hidden; }
.technique-frames img { position:absolute; inset:0; width:100%;
  height:100%; object-fit:contain; opacity:0;
  animation:techniqueReveal 1.6s ease-out both; }
.technique-frames img:last-child { opacity:1; }
@keyframes techniqueReveal {
  0% { opacity:0; } 18%,82% { opacity:1; } 100% { opacity:0; } }
.technique-frames img:last-child {
  animation-name:techniqueRevealLast; }
@keyframes techniqueRevealLast {
  0% { opacity:0; } 18%,100% { opacity:1; } }
"""


def technique_frames_html(spec: dict, technique: str,
                          size: tuple[int, int] = (1280, 720),
                          steps: int = 4, layout: str = "full",
                          fit: str = "contain",
                          css_class: str = "technique-frames",
                          overlay_techniques=None) -> str:
    """HTML 線用：逐幀揭示的技巧圖堆疊（CSS 交叉淡化，末幀停留）。

    每幀 animation-delay 依序錯開，總揭示約 1.6s（≤2s 規則內）。
    回傳 markup 帶 data-technique 供 QA/測試查證技巧真的被用上。
    """
    if overlay_techniques:
        spec = {**spec, "overlay_techniques": list(overlay_techniques)}
    frames = render_technique_frames(spec, technique, size, steps,
                                     layout, fit)
    imgs = []
    span = 1.6 / max(1, len(frames) - 1) if len(frames) > 1 else 0.0
    for i, frame in enumerate(frames):
        buf = io.BytesIO()
        frame.save(buf, format="PNG")
        data = base64.b64encode(buf.getvalue()).decode("ascii")
        imgs.append(
            f'<img alt="" style="animation-delay:{i * span:.2f}s" '
            f'src="data:image/png;base64,{data}">')
    return (f'<div class="{html.escape(css_class)}" '
            f'data-technique="{html.escape(technique)}">'
            + "".join(imgs) + "</div>")


_NUM_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def count_up_text(text: str, progress: float) -> str:
    """文字中數字依 progress count-up（老莫電視卡行用）。

    保留千分位/小數位數/正負號格式；progress>=1 原文返回，
    確保揭示完成後數字與查證值一字不差。
    """
    if progress >= 1.0:
        return text
    p = max(0.0, progress)

    def _sub(m: re.Match) -> str:
        raw = m.group(0)
        try:
            value = float(raw.replace(",", ""))
        except ValueError:
            return raw
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        scaled = value * p
        if "," in raw:
            return f"{scaled:,.{decimals}f}"
        return f"{scaled:.{decimals}f}"

    return _NUM_RE.sub(_sub, text)
