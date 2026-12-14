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
    while width > 560:
        if subj is None or not boxes_overlap(
                text_box_geometry(side, width, line_count), subj):
            return width
        width -= 60
    return width


def draw_text_band(im, side, kicker, title, lines, width=980):
    """在 RGBA 圖上畫半透明文字區塊（v2/v3 已驗證版式）。"""
    d = ImageDraw.Draw(im, "RGBA")
    x0, y0, x1, y1 = text_box_geometry(side, width, len(lines))
    d.rounded_rectangle([x0, y0, x1, y1], 24, fill=(10, 16, 30, 208))
    _text(d, (x0 + 44, y0 + 32), kicker, 38, (255, 190, 60))
    _text(d, (x0 + 44, y0 + 82), title, 62, (255, 255, 255))
    y = y0 + 170
    for ln in lines:
        _text(d, (x0 + 44, y), ln, 46, (225, 233, 245))
        y += 60
    return im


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

    # 快取重用：同幕 clip 已存在且時長相符就不再重編（本機驗證迴路加速；
    # 正式 render 工作目錄為空，不受影響）。
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 10000:
        try:
            if abs(probe_duration(out_path) - dur) < 0.25:
                meta["clip_path"] = out_path
                meta["cached"] = True
                return meta
        except Exception:
            pass
    frames = max(1, int(round(dur * FPS)))
    if kind == "video":
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if spec.get("title"):
            draw_text_band(overlay, side, spec.get("kicker", ""),
                           spec["title"], lines, width)
        ovp = os.path.join(work_dir, "overlay.png")
        overlay.save(ovp)
        usable = scene.get("usable_range_sec") or [0, None]
        start = float(usable[0] or 0)
        src_dur = probe_duration(asset_path)
        avail = (float(usable[1]) if usable[1] else src_dur) - start
        # 片段不夠長：慢動作拉長（上限 2 倍），絕不循環無關片段湊時間。
        stretch = min(max(dur / avail, 1.0), 2.0) if avail > 0 else 1.0
        need_src = dur / stretch
        vf = (f"[0:v]trim=start={start}:duration={need_src},"
              f"setpts=(PTS-STARTPTS)*{stretch},"
              f"scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H},fps={FPS}[v0];[v0][1:v]overlay=0:0,"
              f"format=yuv420p[v]")
        _run(["ffmpeg", "-y", "-v", "error", "-i", asset_path,
              "-loop", "1", "-i", ovp, "-filter_complex", vf,
              "-map", "[v]", "-t", str(dur), "-an",
              "-c:v", "libx264", "-preset", os.environ.get("SCENE_ENCODE_PRESET", "veryfast"), "-crf", "20",
              out_path])
        meta["video_stretch"] = round(stretch, 3)
    else:
        if kind == "photo":
            im = _photo_frame(asset_path, subject_box)
            if spec.get("title"):
                draw_text_band(im, side, spec.get("kicker", ""),
                               spec["title"], lines, width)
        else:  # chart / bignum：PNG 由 charts.py 產生
            im = Image.open(chart_png).convert("RGBA")
            if im.size != (W, H):
                im = im.resize((W, H), Image.LANCZOS)
        img_path = os.path.join(work_dir, "scene.png")
        im.convert("RGB").resize((2560, 1440), Image.LANCZOS).save(img_path)
        emph = scene.get("emphasis_at_sec")
        if emph is not None:
            ef = int(float(emph) * FPS)
            z = (f"if(between(on,{ef},{ef + 14}),1.09,"
                 f"1+0.045*on/{frames})")
        else:
            z = f"1+0.045*on/{frames}"
        vf = (f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':"
              f"y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
              f"format=yuv420p")
        _run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", img_path,
              "-vf", vf, "-t", str(dur), "-an",
              "-c:v", "libx264", "-preset", os.environ.get("SCENE_ENCODE_PRESET", "veryfast"), "-crf", "20",
              out_path])
    meta["clip_path"] = out_path
    return meta
