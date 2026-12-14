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
HOST_FOOTER_W = 300  # 左右下主持人區寬度，文字區塊避開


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


def choose_text_side(subject_box, text_safe_side=None):
    """決定文字放左上(tl)或右上(tr)：優先 manifest 標記，否則放主體對側。"""
    if text_safe_side in ("left", "tl"):
        return "tl"
    if text_safe_side in ("right", "tr"):
        return "tr"
    if subject_box:
        cx = (subject_box[0] + subject_box[2]) / 2.0
        return "tl" if cx >= 0.5 else "tr"
    return "tl"


def text_box_geometry(side, width, line_count):
    """文字區塊像素框 [x0,y0,x1,y1]（與 draw_text_band 同一幾何）。"""
    band_h = 196 + 60 * line_count
    x = 56 if side == "tl" else W - 56 - width
    return [x, 52, x + width, 52 + band_h]


def boxes_overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def subject_box_px(subject_box):
    if not subject_box:
        return None
    return [subject_box[0] * W, subject_box[1] * H,
            subject_box[2] * W, subject_box[3] * H]


def fit_text_width(side, subject_box, line_count, max_width=980):
    """縮小文字寬度直到不與主體框重疊；最小 560，再小就只留標題（呼叫端處理）。"""
    subj = subject_box_px(subject_box)
    width = max_width
    while width > 440:
        if subj is None or not boxes_overlap(
                text_box_geometry(side, width, line_count), subj):
            return width
        width -= 40
    return width


def draw_text_band(im, side, kicker, title, lines, width=980,
                   highlight_idx=None, visible_lines=None):
    """半透明文字區塊；visible_lines 控制逐項出現，highlight_idx 為目前
    講到的那一行（強調色左 bar＋底線＋亮字），其餘行弱化。"""
    d = ImageDraw.Draw(im, "RGBA")
    shown = len(lines) if visible_lines is None else visible_lines
    x0, y0, x1, y1 = text_box_geometry(side, width, shown)
    d.rounded_rectangle([x0, y0, x1, y1], 24, fill=(10, 16, 30, 208))
    title_size = 62 if width >= 760 else 52 if width >= 600 else 44
    _text(d, (x0 + 44, y0 + 32), kicker, 38 if width >= 600 else 32,
          (255, 190, 60))
    _text(d, (x0 + 44, y0 + 82), title, title_size, (255, 255, 255))
    y = y0 + 170
    visible = shown
    for i, ln in enumerate(lines):
        if i < visible:
            if i == highlight_idx:
                d.rounded_rectangle([x0 + 24, y - 4, x1 - 24, y + 54], 12,
                                    fill=(228, 87, 46, 235))
                _text(d, (x0 + 44, y), ln, 48 if width >= 600 else 40, (255, 255, 255))
            else:
                _text(d, (x0 + 44, y), ln, 46 if width >= 600 else 40, (200, 210, 226))
        y += 60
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
        bx0, by0, bx1, by1 = text_box_geometry(side, width, visible)
        path = os.path.join(work_dir, f"overlay_{idx}.png")
        ov.crop((bx0, by0, bx1, by1)).save(path)
        start = ev["at_sec"]
        end = (dur_events[idx + 1]["at_sec"]
               if idx + 1 < len(dur_events) else 10 ** 9)
        stages.append((path, start, end, bx0, by0))
    return stages


def _focus_overlay(subject_box, work_dir):
    """主體聚焦框 overlay：強調色圓角框＋四角括號，不遮主體本身。"""
    if not subject_box:
        return None
    if (subject_box[2] - subject_box[0]) > 0.62 or \
            (subject_box[3] - subject_box[1]) > 0.65:
        return None  # 主體幾乎滿幅時圈選框只會變成大框框，改靠推鏡聚焦
    x0, y0, x1, y1 = subject_box_px(subject_box)
    pad = 26
    x0, y0 = max(8, x0 - pad), max(8, y0 - pad)
    x1, y1 = min(W - 8, x1 + pad), min(H * 0.80, y1 + pad)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")  # 裁切後回傳 (path,x,y)
    d.rounded_rectangle([x0, y0, x1, y1], 28, outline=(255, 190, 60, 255),
                        width=7)
    arm = 64
    for cx, cy, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1),
                           (x0, y1, 1, -1), (x1, y1, -1, -1)):
        d.line([(cx, cy), (cx + dx * arm, cy)], fill=(228, 87, 46, 255),
               width=12)
        d.line([(cx, cy), (cx, cy + dy * arm)], fill=(228, 87, 46, 255),
               width=12)
    path = os.path.join(work_dir, "focus.png")
    ov.crop((int(x0), int(y0), int(x1), int(y1))).save(path)
    return path, int(x0), int(y0)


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
    side = choose_text_side(subject_box, scene.get("text_safe_side"))
    lines = list(spec.get("lines") or [])[:3]
    width = fit_text_width(side, subject_box, len(lines))
    # 縮到最小仍重疊：減少行數（只留標題），絕不壓主體。
    while lines and subject_box and boxes_overlap(
            text_box_geometry(side, width, len(lines)),
            subject_box_px(subject_box)):
        lines = lines[:-1]
    meta = {
        "scene_type": kind,
        "duration_sec": dur,
        "text_side": side,
        "text_box_px": text_box_geometry(side, width, len(lines))
        if spec.get("title") else None,
        "subject_box_px": subject_box_px(subject_box),
    }
    meta["text_overlaps_subject"] = bool(
        meta["text_box_px"] and meta["subject_box_px"]
        and boxes_overlap(meta["text_box_px"], meta["subject_box_px"]))

    # 快取重用：同幕 clip 已存在、時長相符且規格 hash 相同才重用。
    # 只比時長會在本機驗證時靜默重用舊版靜態 clip（2026-12-14 教訓）。
    import hashlib as _hl
    import json as _json
    cache_key = _hl.sha256(_json.dumps(
        {k: scene.get(k) for k in
         ("scene_type", "duration_sec", "text_spec", "chart_spec",
          "bignum_spec", "subject_box", "emphasis_at_sec",
          "usable_range_sec")},
        sort_keys=True, ensure_ascii=False, default=str).encode()
        + b"|compose-v2-dynamic").hexdigest()
    hash_path = out_path + ".hash"
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 10000:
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
    focus_path = _focus_overlay(subject_box, work_dir) \
        if kind in ("video", "photo") else None
    preset = os.environ.get("SCENE_ENCODE_PRESET", "veryfast")

    def overlay_chain(base_label, first_input_idx):
        """把逐階段文字 overlay＋聚焦框疊到 base_label，回傳 (inputs, filters, out_label)。"""
        inputs, filters = [], []
        cur = base_label
        idx = first_input_idx
        for path, start, end, ox, oy in stages:
            inputs += ["-loop", "1", "-framerate", "2", "-i", path]
            nxt = f"ov{idx}"
            enable = f"between(t,{start:.3f},{min(end, dur):.3f})"
            filters.append(
                f"[{cur}][{idx}:v]overlay={ox}:{oy}:enable='{enable}'[{nxt}]")
            cur, idx = nxt, idx + 1
        if focus_path:
            fpath, fx, fy = focus_path
            inputs += ["-loop", "1", "-framerate", "2", "-i", fpath]
            filters.append(
                f"[{idx}:v]format=rgba,fade=t=in:st={emph:.3f}:d=0.35:"
                f"alpha=1,fade=t=out:st={min(dur - 0.4, emph + 2.6):.3f}:"
                f"d=0.4:alpha=1[focusov]")
            filters.append(
                f"[{cur}][focusov]overlay={fx}:{fy}:enable='between(t,"
                f"{emph:.3f},{min(dur, emph + 3.0):.3f})'[vfocus]")
            cur = "vfocus"
        return inputs, filters, cur

    if kind == "video":
        usable = scene.get("usable_range_sec") or [0, None]
        start = float(usable[0] or 0)
        src_dur = probe_duration(asset_path)
        avail = (float(usable[1]) if usable[1] else src_dur) - start
        stretch = min(max(dur / avail, 1.0), 2.0) if avail > 0 else 1.0
        need_src = dur / stretch
        # 聚焦推近：scale 放大 12% 後 crop 窗口在強調時刻往主體中心移動，
        # 不是整幕無意義緩慢縮放。
        if subject_box:
            scx = (subject_box[0] + subject_box[2]) / 2.0
            scy = min((subject_box[1] + subject_box[3]) / 2.0, 0.72)
        else:
            scx, scy = 0.5, 0.45
        big_w, big_h = int(W * 1.12), int(H * 1.12)
        prog = f"min(max((t-{emph:.3f})/0.45,0),1)"
        cx = f"({big_w}/2+({scx:.3f}*{big_w}-{big_w}/2)*{prog})"
        cy = f"({big_h}/2+({scy:.3f}*{big_h}-{big_h}/2)*{prog})"
        base = (f"[0:v]trim=start={start}:duration={need_src},"
                f"setpts=(PTS-STARTPTS)*{stretch},"
                f"scale={big_w}:{big_h}:force_original_aspect_ratio=increase,"
                f"crop={big_w}:{big_h},fps={FPS},"
                f"crop={W}:{H}:x='min(max({cx}-{W}/2,0),{big_w - W})':"
                f"y='min(max({cy}-{H}/2,0),{big_h - H})'[v0]")
        ov_inputs, ov_filters, out_label = overlay_chain("v0", 1)
        vf = ";".join([base] + ov_filters
                      + [f"[{out_label}]format=yuv420p[v]"])
        _run(["ffmpeg", "-y", "-v", "error", "-i", asset_path]
             + ov_inputs + ["-filter_complex", vf, "-map", "[v]",
                            "-t", str(dur), "-an", "-c:v", "libx264",
                            "-preset", preset, "-crf", "20", out_path])
        meta["video_stretch"] = round(stretch, 3)
    elif kind == "chart" and scene.get("chart_spec"):
        # 圖表整張先出現（弱化），講到關鍵數字時 highlight 快速亮起
        # （<=2s ramp），之後聚焦推近——不再是靜圖縮放。
        from . import charts as chart_mod
        frames_dir = os.path.join(work_dir, "chart_frames")
        manifest = chart_mod.render_chart_frames(
            scene["chart_spec"], frames_dir, emphasis_at_sec=emph,
            fps=12, ramp_sec=1.2)
        frame_count = len(manifest["frames"])
        hold = max(0.0, dur - frame_count / 12.0)
        ef = int(emph * FPS)
        z = f"1.0+0.055*min(max((on-{ef})/14,0),1)"
        vf = (f"tpad=stop_mode=clone:stop_duration={hold:.3f},fps={FPS},"
              f"scale=2240:1260,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':"
              f"y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
              f"format=yuv420p[v]")
        _run(["ffmpeg", "-y", "-v", "error", "-framerate", "12",
              "-i", os.path.join(frames_dir, "frame_%03d.png"),
              "-filter_complex", f"[0:v]{vf}", "-map", "[v]",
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
        # 聚焦推近：強調時刻 0.45s 內快速推向主體（照片）/數字中心
        # （bignum），前後只有輕微呼吸感位移，禁止整幕慢縮放充數。
        if subject_box and kind == "photo":
            scx = (subject_box[0] + subject_box[2]) / 2.0
            scy = min((subject_box[1] + subject_box[3]) / 2.0, 0.50)
        else:
            scx, scy = 0.5, 0.46
        ef = int(emph * FPS)
        prog = f"min(max((on-{ef})/14,0),1)"
        z = f"1.02+0.10*{prog}+0.01*on/{frames}"
        x = (f"(iw/2+({scx:.3f}*iw-iw/2)*{prog})-(iw/zoom/2)")
        y = (f"(ih/2+({scy:.3f}*ih-ih/2)*{prog})-(ih/zoom/2)")
        base = (f"[0:v]zoompan=z='{z}':x='{x}':y='{y}':d={frames}:"
                f"s={W}x{H}:fps={FPS}[v0]")
        ov_inputs, ov_filters, out_label = overlay_chain("v0", 1)
        vf = ";".join([base] + ov_filters
                      + [f"[{out_label}]format=yuv420p[v]"])
        _run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", img_path]
             + ov_inputs + ["-filter_complex", vf, "-map", "[v]",
                            "-t", str(dur), "-an", "-c:v", "libx264",
                            "-preset", preset, "-crf", "20", out_path])
    try:
        with open(hash_path, "w") as _f:
            _f.write(cache_key)
    except OSError:
        pass
    meta["clip_path"] = out_path
    return meta
