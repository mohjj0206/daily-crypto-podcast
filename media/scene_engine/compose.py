"""全幅幕組裝：一段旁白一幕，文字區塊避開人臉／畫面主體。

Mo 2026-12-14 08:15 硬規格：照片裡最重要的就是那個人，簡報文字絕不可
蓋在臉上。做法：素材 manifest 標記 subject_box（主體相對座標）與
text_safe_side；排版時文字區塊放在主體的對側空白區，空間不夠就縮小
文字／減少行數；回傳的 metadata 含文字框與主體框的幾何，供 verify
逐幕檢查不重疊。沒有主體標記時用保守版式（左上、寬度受限）。

本模組只組裝事前備好的素材，不呼叫任何外部搜尋。
"""
from __future__ import annotations

import os
import re
import subprocess

from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H, FPS = 1920, 1080, 30
BOLD_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
)
REG_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
)
# 底部保留區：字幕＋雙主持 footer（Mini Story 規格），內容文字不進此區。
BOTTOM_RESERVE = 0.20
HOST_FOOTER_W = 360  # 左右下主持人區寬度（310px 主持+邊距），文字避開


def _font_path(bold=True):
    for p in (BOLD_CANDIDATES if bold else REG_CANDIDATES):
        if os.path.isfile(p):
            return p
    return None


def _font(size, bold=True):
    path = _font_path(bold)
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _text(d, xy, s, size, color, anchor="la", bold=True):
    d.text(xy, s, font=_font(size, bold), fill=color, anchor=anchor)


def choose_text_side(subject_box, text_safe_side=None, preferred_side=None):
    """決定文字放左上(tl)或右上(tr)：優先 manifest 標記，否則放主體對側。

    preferred_side 只在無安全標記、無主體框時生效（版型輪替用），
    絕不覆蓋 manifest 安全側或主體避讓。
    """
    if text_safe_side in ("left", "tl"):
        return "tl"
    if text_safe_side in ("right", "tr"):
        return "tr"
    if subject_box:
        cx = (subject_box[0] + subject_box[2]) / 2.0
        return "tl" if cx >= 0.5 else "tr"
    if preferred_side in ("left", "tl"):
        return "tl"
    if preferred_side in ("right", "tr"):
        return "tr"
    return "tl"


def plan_preferred_text_sides(scenes):
    """無安全約束的素材幕標題位置左右輪替（2026-12-26 日報根因）。

    圖卡全刪後（Mo 2026-12-25）日報只剩素材全幅＋字幕＋標題，
    標題預設永遠左上使 41 幕版型只剩 photo_tl/video_tl，相鄰
    重複率 0.61 被版型多樣性閘門擋下（run 51847247530）。
    有 text_safe_side 或 subject_box 的幕維持安全側不輪替；
    其餘幕與前一幕實際位置相反，標題真的換邊、版型真的輪替。
    回傳逐幕實際位置清單供 log/證據對照。
    """
    assigned = []
    prev = None
    for scene in scenes or []:
        if scene.get("scene_type") not in ("video", "photo"):
            continue
        asset = scene.get("asset") or {}
        safe = scene.get("text_safe_side") or asset.get("text_safe_side")
        subject = scene.get("subject_box") or asset.get("subject_box")
        if isinstance(subject, dict):
            subject = ([subject.get("x0"), subject.get("y0"),
                        subject.get("x1"), subject.get("y1")]
                       if subject.get("x0") is not None else None)
        if safe in ("left", "tl", "right", "tr") or subject:
            side = choose_text_side(subject, safe)
        else:
            side = "tr" if prev == "tl" else "tl"
            scene["preferred_text_side"] = side
        assigned.append(side)
        prev = side
    return assigned


PAD_X = 44  # 文字框左右內距，文字永遠不貼框緣


def _measure(text, size, bold=True):
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    return d.textlength(text, font=_font(size, bold))


def _tokens(text):
    """切詞供換行：英數串（含小數/千分位/百分比）不拆，中文逐字。"""
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9,._%+-]*|.", text)


def wrap_text(text, size, max_width, bold=True):
    """依實測寬度換行；任何一行都不超過 max_width（零截斷保證）。"""
    lines, cur = [], ""
    for tok in _tokens(str(text)):
        cand = cur + tok
        if cur and _measure(cand, size, bold) > max_width:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
        else:
            cur = cand
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [""]


def _fit_wrapped(text, sizes, max_width, max_lines, bold=True):
    """由大到小試字級，選第一個能塞進 max_lines 的；最小字級仍塞不下
    就用最小字級全行數（框高長高），絕不切字。"""
    for size in sizes:
        wrapped = wrap_text(text, size, max_width, bold)
        # 避免尾行只剩一個字（「…美／元」）：寧可縮一級字。
        orphan = len(wrapped) > 1 and len(wrapped[-1]) <= 1
        if len(wrapped) <= max_lines and not orphan:
            return size, wrapped
    size = sizes[-1]
    return size, wrap_text(text, size, max_width, bold)


def layout_text_band(kicker, title, lines, width, visible_lines=None):
    """量測＋換行後的文字區塊版式（draw 與 geometry 共用同一真相）。

    Mo 2026-12-14 16:03：標題框切字零容忍——標題自動縮字換行（≤2 行
    優先）、數字行同樣量測換行，框高依實際行數長高。
    """
    inner = width - 2 * PAD_X
    shown = len(lines) if visible_lines is None else visible_lines
    kicker_size = 38 if width >= 600 else 32
    title_sizes = [62, 56, 50, 46, 42, 38, 34] if width >= 760 else \
        [52, 48, 44, 40, 36, 33] if width >= 600 else [44, 40, 37, 34, 31]
    title_size, title_lines = _fit_wrapped(title, title_sizes, inner, 2)
    line_sizes = [46, 42, 38, 35, 32] if width >= 600 else [40, 37, 34, 31]
    wrapped_lines = []
    for ln in lines:
        size, wrapped = _fit_wrapped(ln, line_sizes, inner, 2, bold=False)
        wrapped_lines.append((size, wrapped))
    title_h = int(title_size * 1.28) * len(title_lines)
    body_h = 0
    for i in range(shown):
        size, wrapped = wrapped_lines[i]
        body_h += int(size * 1.32) * len(wrapped) + 14
    height = (32 + 50 if kicker else 28) + title_h + (18 + body_h if shown else 26)
    return {
        "kicker_size": kicker_size, "title_size": title_size,
        "title_lines": title_lines, "lines": wrapped_lines,
        "shown": shown, "height": height, "inner_width": inner,
    }


def text_box_geometry(side, width, line_count=None, *, height=None,
                      spec=None):
    """文字區塊像素框 [x0,y0,x1,y1]（與 draw_text_band 同一幾何）。"""
    if height is None and spec is not None:
        height = layout_text_band(spec.get("kicker", ""), spec["title"],
                                  list(spec.get("lines") or [])[:3],
                                  width)["height"]
    if height is None:
        height = 196 + 60 * (line_count or 0)
    x = 56 if side == "tl" else W - 56 - width
    return [x, 52, x + width, 52 + height]


def boxes_overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def subject_box_px(subject_box):
    if not subject_box:
        return None
    return [subject_box[0] * W, subject_box[1] * H,
            subject_box[2] * W, subject_box[3] * H]


def fit_text_width(side, subject_box, line_count, max_width=980, spec=None):
    """縮小文字寬度直到不與主體框重疊；文字本身靠換行/縮字保證不切字，
    所以寬度可以放心縮到避開主體為止（最小 440）。"""
    subj = subject_box_px(subject_box)
    width = max_width
    while width > 440:
        if subj is None or not boxes_overlap(
                text_box_geometry(side, width, line_count, spec=spec), subj):
            return width
        width -= 40
    return width


def draw_text_band(im, side, kicker, title, lines, width=980,
                   highlight_idx=None, visible_lines=None):
    """半透明文字區塊；visible_lines 控制逐項出現，highlight_idx 為目前
    講到的那一行（強調色底＋亮字），其餘行弱化。文字經量測換行，
    任何一行都不超出框內寬（零截斷）。"""
    layout = layout_text_band(kicker, title, lines, width, visible_lines)
    d = ImageDraw.Draw(im, "RGBA")
    x0, y0, x1, y1 = text_box_geometry(side, width,
                                       height=layout["height"])
    d.rounded_rectangle([x0, y0, x1, y1], 24, fill=(10, 16, 30, 208))
    if kicker:
        _text(d, (x0 + PAD_X, y0 + 32), kicker, layout["kicker_size"],
              (255, 190, 60))
    y = y0 + (82 if kicker else 28)
    for tl in layout["title_lines"]:
        _text(d, (x0 + PAD_X, y), tl, layout["title_size"],
              (255, 255, 255))
        y += int(layout["title_size"] * 1.28)
    y += 18
    for i, (size, wrapped) in enumerate(layout["lines"]):
        if i >= layout["shown"]:
            break
        block_h = int(size * 1.32) * len(wrapped)
        if i == highlight_idx:
            d.rounded_rectangle([x0 + 24, y - 6, x1 - 24, y + block_h + 4],
                                12, fill=(228, 87, 46, 235))
            color = (255, 255, 255)
        else:
            color = (200, 210, 226)
        for wl in wrapped:
            _text(d, (x0 + PAD_X, y), wl, size, color, bold=False)
            y += int(size * 1.32)
        y += 14
    return im


def emphasis_schedule(scene, lines):
    """依旁白進度排強調事件：標題先出、數字行逐項亮起、主體聚焦。

    回傳 (events, emphasis_at)；events=[{at_sec,kind,line_idx}]。
    emphasis_at 取 scene 指定值（renderer 依關鍵數字在旁白中的位置算），
    無指定時用幕長 45%。所有時間夾在幕內且留尾巴。
    """
    dur = float(scene["duration_sec"])
    emph = scene.get("emphasis_at_sec")
    emph = float(emph) if emph is not None else dur * 0.45
    emph = min(max(emph, 0.8), max(0.8, dur - 1.2))
    events = [{"at_sec": 0.35, "kind": "title", "line_idx": None}]
    n = len(lines)
    for i in range(n):
        at = dur * (0.22 + 0.58 * (i + 1) / max(1, n))
        events.append({"at_sec": round(min(at, dur - 0.6), 3),
                       "kind": "line", "line_idx": i})
    # Mo 2026-12-14 16:05 定死：聚焦強調只用在自製圖表/統計表；
    # 素材影片與真實照片幕自然播放，不做聚焦/圈選/推近。
    if scene.get("scene_type") in ("chart", "bignum"):
        events.append({"at_sec": round(emph, 3), "kind": "focus",
                       "line_idx": None})
    events.sort(key=lambda e: e["at_sec"])
    return events, emph


def _stage_overlays(spec, side, width, lines, events, work_dir):
    """產生逐階段 overlay PNG：(path, start, end)。無標題回空 list。"""
    if not spec.get("title"):
        return []
    dur_events = [e for e in events if e["kind"] in ("title", "line")]
    stages = []
    for idx, ev in enumerate(dur_events):
        visible = 0 if ev["kind"] == "title" else ev["line_idx"] + 1
        hl = ev["line_idx"] if ev["kind"] == "line" else None
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_text_band(ov, side, spec.get("kicker", ""), spec["title"],
                       lines, width, highlight_idx=hl,
                       visible_lines=visible)
        # 裁到文字框大小再疊加：全幅 overlay 逐幀混合是編碼瓶頸。
        bx0, by0, bx1, by1 = text_box_geometry(
            side, width,
            height=layout_text_band(spec.get("kicker", ""),
                                    spec["title"], lines, width,
                                    visible)["height"])
        path = os.path.join(work_dir, f"overlay_{idx}.png")
        ov.crop((bx0, by0, bx1, by1)).save(path)
        start = ev["at_sec"]
        end = (dur_events[idx + 1]["at_sec"]
               if idx + 1 < len(dur_events) else 10 ** 9)
        stages.append((path, start, end, bx0, by0))
    return stages


def _run(cmd):
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def probe_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path]).decode().strip()
    return float(out)


def _photo_frame(asset_path, subject_box):
    """全幅裁切照片，裁切中心偏向主體，確保臉／主體留在畫面內。"""
    im = Image.open(asset_path).convert("RGB")
    if subject_box:
        cx = min(max((subject_box[0] + subject_box[2]) / 2.0, 0.25), 0.75)
        cy = min(max((subject_box[1] + subject_box[3]) / 2.0, 0.2), 0.8)
    else:
        cx, cy = 0.5, 0.5
    return ImageOps.fit(im, (W, H), centering=(cx, cy)).convert("RGBA")


# ── scene clip cache key（優化第一階段第4步，2026-12-24）──────────
# 舊 key 只含規格欄位＋手寫版本字串：同規格換素材會誤重用舊 clip，
# 改程式忘 bump 字串也會重用舊畫面。key 補 asset 身分/檔案指紋與
# 影響畫面模組的內容 hash（自動指紋）；指紋 unknown 一律不 hit、
# 不寫 hash，避免把「不知道是什麼素材」當成可重用證據。
_PROGRAM_MODULES = ("compose.py", "presentation.py", "charts.py",
                    "renderer.py", "../v2_overlay.py")


def file_fingerprint(path):
    """檔案指紋：size＋頭尾各 1MiB 的 sha256。不存在回 "unknown"。"""
    import hashlib as _hl
    if not path or not os.path.isfile(path):
        return "unknown"
    try:
        size = os.path.getsize(path)
        h = _hl.sha256(str(size).encode())
        with open(path, "rb") as f:
            h.update(f.read(1024 * 1024))
            if size > 1024 * 1024:
                f.seek(max(0, size - 1024 * 1024))
                h.update(f.read(1024 * 1024))
        return h.hexdigest()
    except OSError:
        return "unknown"


def program_fingerprint(module_paths=None):
    """影響畫面模組內容的自動指紋，取代手寫版本字串的人工 bump。"""
    import hashlib as _hl
    base = os.path.dirname(os.path.abspath(__file__))
    h = _hl.sha256()
    for rel in (module_paths or _PROGRAM_MODULES):
        path = rel if os.path.isabs(rel) else os.path.normpath(
            os.path.join(base, rel))
        h.update(rel.encode())
        h.update(file_fingerprint(path).encode())
    return h.hexdigest()


def scene_clip_cache_key(scene, asset_path, chart_png=None,
                         prog_fingerprint=None):
    """回傳 (cache_key, cacheable, parts)。

    cacheable=False 表示必要指紋 unknown：不得 hit、不得寫 hash。
    """
    import hashlib as _hl
    import json as _json
    asset = scene.get("asset") or {}
    asset_id = scene.get("asset_id") or asset.get("id") or "unknown"
    asset_fp = file_fingerprint(asset_path)
    chart_fp = file_fingerprint(chart_png) if chart_png else None
    kind = scene.get("scene_type")
    cacheable = True
    if kind in ("video", "photo") and asset_fp == "unknown":
        cacheable = False
    if chart_png and chart_fp == "unknown":
        cacheable = False
    parts = {
        "spec": {k: scene.get(k) for k in
                 ("scene_type", "duration_sec", "text_spec", "chart_spec",
                  "bignum_spec", "subject_box", "emphasis_at_sec",
                  "usable_range_sec", "presentation", "presentation_spec",
                  # overlay 技巧進 key：換技巧仍重用舊 clip，
                  # applied 是假證據（2026-12-22 審計）。
                  "overlay_techniques", "slide_title", "text", "numbers",
                  # compose/v2_overlay 實際讀的欄位全進 key（2026-12-24
                  # 早上審計：跨 run 保存前補齊，漏欄位會誤重用舊 overlay
                  # 文字）：text_safe_side 決定文字側，chapter/title_zh/
                  # series/_base_has_content 決定 overlay 畫什麼。
                  "text_safe_side", "preferred_text_side", "chapter",
                  "title_zh", "series", "_base_has_content")},
        "asset_id": asset_id,
        "asset_fingerprint": asset_fp,
        "chart_fingerprint": chart_fp,
        "program_fingerprint": prog_fingerprint or program_fingerprint(),
        # 保留舊字串作世代標記；正確性靠自動指紋，不靠人工 bump。
        "generation": "compose-v7-asset-program-fingerprint",
    }
    key = _hl.sha256(_json.dumps(
        parts, sort_keys=True, ensure_ascii=False,
        default=str).encode()).hexdigest()
    return key, cacheable, parts


def render_scene_clip(scene, asset_path, out_path, work_dir, *,
                      chart_png=None):
    """把一幕組裝成無音軌 mp4（音軌在整集組裝時統一處理）。

    scene: planner 輸出 dict，含 scene_type/duration_sec/text_spec
    {kicker,title,lines}/subject_box/text_safe_side/usable_range_sec。
    回傳 metadata dict（含文字框/主體框幾何與是否重疊）。
    """
    os.makedirs(work_dir, exist_ok=True)
    dur = float(scene["duration_sec"])
    kind = scene["scene_type"]
    spec = scene.get("text_spec") or {}
    subject_box = scene.get("subject_box")
    side = choose_text_side(subject_box, scene.get("text_safe_side"),
                            scene.get("preferred_text_side"))
    lines = list(spec.get("lines") or [])[:3]
    width = fit_text_width(side, subject_box, len(lines), spec=spec)
    if not lines and spec.get("title"):
        # 圖卡全刪後只剩標題：框寬貼合標題，不留空一大截
        width = int(min(width, max(360, _measure(spec["title"], 56) + 2 * PAD_X)))
    # 縮到最小仍重疊：減少行數（只留標題），絕不壓主體。
    while lines and subject_box and boxes_overlap(
            text_box_geometry(side, width, len(lines)),
            subject_box_px(subject_box)):
        lines = lines[:-1]
    meta = {
        "scene_type": kind,
        "duration_sec": dur,
        "text_side": side,
        "text_box_px": text_box_geometry(side, width, spec={
            **spec, "lines": lines}) if spec.get("title") else None,
        "subject_box_px": subject_box_px(subject_box),
    }
    meta["text_overlaps_subject"] = bool(
        meta["text_box_px"] and meta["subject_box_px"]
        and boxes_overlap(meta["text_box_px"], meta["subject_box_px"]))

    # 快取重用：同幕 clip 已存在、時長相符且 cache key 相同才重用。
    # key 含規格＋asset 指紋＋程式自動指紋（第4步補強）；指紋
    # unknown 不 hit、不寫 hash。只比時長會靜默重用舊 clip
    # （2026-12-14 教訓）。
    cache_key, cacheable, cache_parts = scene_clip_cache_key(
        scene, asset_path, chart_png=chart_png)
    meta["cache_key"] = cache_key
    meta["cacheable"] = cacheable
    meta["asset_fingerprint"] = cache_parts["asset_fingerprint"]
    hash_path = out_path + ".hash"
    if (cacheable and os.path.isfile(out_path)
            and os.path.getsize(out_path) > 10000):
        try:
            if (abs(probe_duration(out_path) - dur) < 0.25
                    and os.path.isfile(hash_path)
                    and open(hash_path).read().strip() == cache_key):
                meta["clip_path"] = out_path
                meta["cached"] = True
                return meta
        except Exception:
            pass
    frames = max(1, int(round(dur * FPS)))
    events, emph = emphasis_schedule(scene, lines)
    meta["emphasis_events"] = events
    meta["emphasis_at_sec"] = round(emph, 3)
    stages = _stage_overlays(spec, side, width, lines, events, work_dir) \
        if kind in ("video", "photo") else []
    preset = os.environ.get("SCENE_ENCODE_PRESET", "veryfast")

    def technique_overlay():
        """技巧 overlay PNG＋像素驗證 applied（全幕覆蓋）。

        回傳 (path or None, applied list)。只有真的改變像素的
        技巧才算 applied（2026-12-22 審計：假證據根因）。
        """
        return None, []  # 圖卡全刪 Mo 2026-12-25：overlay 不畫
        techniques = (scene.get("overlay_techniques")
                      or (scene.get("presentation") or {})
                      .get("overlay_techniques") or [])
        if not techniques:
            return None, []
        try:
            from media.v2_overlay import (
                DRAWABLE_OVERLAY_TECHNIQUES, apply_v2_overlay_image,
                changed_pixel_count)
            ov_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            applied = []
            for tech in techniques:
                if tech not in DRAWABLE_OVERLAY_TECHNIQUES:
                    continue
                nxt = apply_v2_overlay_image(ov_img, tech, scene)
                if changed_pixel_count(ov_img, nxt) > 200:
                    ov_img, applied = nxt, applied + [tech]
            if not applied:
                return None, []
            path = os.path.join(work_dir, "technique_overlay.png")
            ov_img.save(path)
            meta["v2_overlay_applied"] = applied
            meta["overlay_applied"] = applied
            return path, applied
        except Exception as exc:
            print(f"[Overlay] compose 疊加略過：{exc}")
            return None, []

    def overlay_chain(base_label, first_input_idx):
        """逐階段文字 overlay 淡入＋輕微上滑（easing），數字不硬跳。

        每個 overlay 輸入 setpts 對齊其出現時刻，fade alpha 0.35s；
        y 位置由 +18px 以二次 easing 收斂到定位。
        """
        inputs, filters = [], []
        cur = base_label
        idx = first_input_idx
        for path, start, end, ox, oy in stages:
            inputs += ["-loop", "1", "-framerate", "30", "-i", path]
            nxt = f"ov{idx}"
            # 前一階段多留 0.35s 與新階段交叉淡化，標題不閃爍
            enable = f"between(t,{start:.3f},{min(end + 0.35, dur):.3f})"
            prog = f"min(max((t-{start:.3f})/0.35,0),1)"
            yexpr = f"{oy}+18*pow(1-{prog},2)"
            filters.append(
                f"[{idx}:v]format=rgba,setpts=PTS+{start:.3f}/TB,"
                f"fade=t=in:st={start:.3f}:d=0.35:alpha=1[ovf{idx}]")
            filters.append(
                f"[{cur}][ovf{idx}]overlay={ox}:y='{yexpr}':"
                f"enable='{enable}'[{nxt}]")
            cur, idx = nxt, idx + 1
        return inputs, filters, cur

    if kind == "video":
        usable = scene.get("usable_range_sec") or [0, None]
        start = float(usable[0] or 0)
        src_dur = probe_duration(asset_path)
        avail = (float(usable[1]) if usable[1] else src_dur) - start
        stretch = min(max(dur / avail, 1.0), 2.0) if avail > 0 else 1.0
        need_src = dur / stretch
        # 素材影片自然播放（Mo 16:05）：不推近、不圈選；只做全幅裁切，
        # 裁切中心偏向主體確保主體完整入鏡。
        if subject_box:
            scx = min(max((subject_box[0] + subject_box[2]) / 2.0, 0.3), 0.7)
            scy = min(max((subject_box[1] + subject_box[3]) / 2.0, 0.3), 0.7)
        else:
            scx, scy = 0.5, 0.5
        base = (f"[0:v]trim=start={start}:duration={need_src},"
                f"setpts=(PTS-STARTPTS)*{stretch},"
                f"scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H}:x='(iw-{W})*{scx:.3f}':"
                f"y='(ih-{H})*{scy:.3f}',fps={FPS}[v0]")
        ov_inputs, ov_filters, out_label = overlay_chain("v0", 1)
        _tech_path, _applied = technique_overlay()
        if _tech_path:
            _tidx = 1 + len(stages)
            ov_inputs += ["-loop", "1", "-framerate", str(FPS),
                          "-i", _tech_path]
            ov_filters += [
                f"[{_tidx}:v]format=rgba[tov]",
                f"[{out_label}][tov]overlay=0:0[vpre]"]
            out_label = "vpre"
        vf = ";".join([base] + ov_filters
                      + [f"[{out_label}]format=yuv420p[v]"])
        # 素材可用長度不足幕長一半時 stretch 上限 2 倍仍補不滿，
        # clip 會短於幕長、整集底片跟著短、final validation 才爆
        # （2026-12-21 run 50679247990 差 13.11s）。stream_loop
        # 讓短素材循環補滿幕長，trim 只取 need_src 秒，素材夠長
        # 時不會進到第二圈，行為不變。
        _run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1",
              "-i", asset_path]
             + ov_inputs + ["-filter_complex", vf, "-map", "[v]",
                            "-t", str(dur), "-an", "-c:v", "libx264",
                            "-preset", preset, "-crf", "20", out_path])
        meta["video_stretch"] = round(stretch, 3)
        meta["video_looped"] = bool(avail < need_src - 0.05)
    elif (kind == "chart" and scene.get("chart_spec")) or (
            kind == "bignum" and scene.get("presentation")):
        # 圖表整張先出現（弱化），講到關鍵數字時 highlight 快速亮起
        # （<=2s ramp），之後聚焦推近——不再是靜圖縮放。
        # 呈現輪替（presentation）優先：依數據性質選的格式逐項揭示/
        # count-up，全部在安全區內（zoom 不裁切）。
        from . import charts as chart_mod
        frames_dir = os.path.join(work_dir, "chart_frames")
        if scene.get("presentation"):
            from . import presentation as pres_mod
            manifest = pres_mod.render_presentation_frames(
                scene.get("presentation_spec") or scene["chart_spec"],
                scene["presentation"], frames_dir,
                emphasis_at_sec=emph, fps=FPS, ramp_sec=2.0)
            meta["presentation"] = scene["presentation"]["combo"]
        else:
            manifest = chart_mod.render_chart_frames(
                scene["chart_spec"], frames_dir, emphasis_at_sec=emph,
                fps=FPS, ramp_sec=1.2)
        frame_count = len(manifest["frames"])
        hold = max(0.0, dur - frame_count / float(FPS))
        ef = int(emph * FPS)
        # 聚焦縮放 smoothstep easing（起訖都緩），24 幀完成，避免線性
        # 14 幀的頓挫感（Mo 2026-12-15：動畫鈍鈍卡卡）。
        _p = f"min(max((on-{ef})/24,0),1)"
        _e = f"({_p}*{_p}*(3-2*{_p}))"
        z = f"1.0+0.055*{_e}"
        vf = (f"tpad=stop_mode=clone:stop_duration={hold:.3f},fps={FPS},"
              f"scale=2560:1440,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':"
              f"y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}[bg]")
        # v2 overlay 必須疊在實際上屏的 presentation frames 上：
        # 先前只畫進 chart.png，而 presentation 幕不使用 chart.png，
        # log 有 [V2Overlay] 但成片看不到（2026-12-21 自檢）。
        _tech_path, _applied = technique_overlay()
        _ov_inputs, _ov_filter = [], ""
        if _tech_path:
            _ov_inputs = ["-loop", "1", "-framerate", str(FPS),
                          "-i", _tech_path]
            _ov_filter = (";[1:v]format=rgba[ov];"
                          "[bg][ov]overlay=0:0,format=yuv420p[v]")
        if not _ov_filter:
            _ov_filter = ";[bg]format=yuv420p[v]"
        _run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS),
              "-i", os.path.join(frames_dir, "frame_%03d.png")]
             + _ov_inputs
             + ["-filter_complex", f"[0:v]{vf}{_ov_filter}",
                "-map", "[v]",
                "-t", str(dur), "-an", "-c:v", "libx264",
                "-preset", preset, "-crf", "20", out_path])
        meta["chart_frames"] = frame_count
    else:
        if kind == "photo":
            im = _photo_frame(asset_path, subject_box)
        else:  # bignum：PNG 由 charts.py 產生
            im = Image.open(chart_png).convert("RGBA")
            if im.size != (W, H):
                im = im.resize((W, H), Image.LANCZOS)
        img_path = os.path.join(work_dir, "scene.png")
        im.convert("RGB").resize((2240, 1260), Image.LANCZOS).save(img_path)
        # 真實照片自然呈現（Mo 16:05）：不推近不圈選，靜態全幅；
        # 動態來自數字行逐項淡入。只有自製 bignum 做聚焦推近。
        scx, scy = 0.5, 0.46
        ef = int(emph * FPS)
        _p = f"min(max((on-{ef})/24,0),1)"
        prog = f"({_p}*{_p}*(3-2*{_p}))"
        z = (f"1.0+0.10*{prog}" if kind == "bignum" else "1.0")
        x = (f"(iw/2+({scx:.3f}*iw-iw/2)*{prog})-(iw/zoom/2)")
        y = (f"(ih/2+({scy:.3f}*ih-ih/2)*{prog})-(ih/zoom/2)")
        base = (f"[0:v]zoompan=z='{z}':x='{x}':y='{y}':d={frames}:"
                f"s={W}x{H}:fps={FPS}[v0]")
        ov_inputs, ov_filters, out_label = overlay_chain("v0", 1)
        _tech_path, _applied = technique_overlay()
        if _tech_path:
            _tidx = 1 + len(stages)
            ov_inputs += ["-loop", "1", "-framerate", str(FPS),
                          "-i", _tech_path]
            ov_filters += [
                f"[{_tidx}:v]format=rgba[tov]",
                f"[{out_label}][tov]overlay=0:0[vpre]"]
            out_label = "vpre"
        elif scene.get("overlay_applied"):
            # fallback：chart_png 已在 renderer 疊過並像素驗證
            meta["overlay_applied"] = list(scene["overlay_applied"])
            meta["v2_overlay_applied"] = list(scene["overlay_applied"])
        vf = ";".join([base] + ov_filters
                      + [f"[{out_label}]format=yuv420p[v]"])
        _run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", img_path]
             + ov_inputs + ["-filter_complex", vf, "-map", "[v]",
                            "-t", str(dur), "-an", "-c:v", "libx264",
                            "-preset", preset, "-crf", "20", out_path])
    # 出口時長 guard：任何一幕 clip 短於幕長都會讓整集影音錯位，
    # 且要到 final validation 才被抓到（2026-12-21 教訓）。不足
    # 就以末幀 tpad 補齊到幕長並記錄，同步不破壞；補不齊直接
    # 大聲失敗，不靜默交短片。
    actual = probe_duration(out_path)
    meta["clip_duration_sec"] = round(actual, 3)
    if actual < dur - 0.25:
        padded_path = out_path + ".padded.mp4"
        _run(["ffmpeg", "-y", "-v", "error", "-i", out_path,
              "-vf", f"tpad=stop_mode=clone:stop_duration={dur:.3f},"
                     f"fps={FPS},format=yuv420p",
              "-t", f"{dur:.3f}", "-an", "-c:v", "libx264",
              "-preset", preset, "-crf", "20", padded_path])
        os.replace(padded_path, out_path)
        meta["padded_seconds"] = round(dur - actual, 3)
        actual = probe_duration(out_path)
        meta["clip_duration_sec"] = round(actual, 3)
        print(f"[SceneCompose] 幕 clip 時長不足已補齊：{out_path} "
              f"幕長 {dur:.2f}s 補 {meta['padded_seconds']:.2f}s")
    if actual < dur - 0.25:
        raise RuntimeError(
            f"scene clip duration short after pad: {out_path} "
            f"expected {dur:.2f}s got {actual:.2f}s")
    if cacheable:
        try:
            with open(hash_path, "w") as _f:
                _f.write(cache_key)
        except OSError:
            pass
    meta["clip_path"] = out_path
    return meta
