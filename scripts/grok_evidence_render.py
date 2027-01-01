#!/usr/bin/env python3
"""GROK evidence/PiP layout renderer (Mo 2026-12-31: MyData redo, big change).

Geometry copied from grokbot anti_scam_ep02 engine_parts.py
(feat/vtuber-30fps-engine-v2); content is NOT copied. This module is the
rendering half of scripts/grok_evidence_layout.py (gate + GEOMETRY):
full-frame moving B-roll, yellow series pill, red kicker + bold white
headline, speaker tag, six shot kinds (broll/host/pip/evidence/steps/
url_compare), evidence screenshots large with animated red boxes and
note chips above the subtitle safe zone (nothing below y=860 except
subtitles), host clip ping-ponged as ONE semantic clip, fps30.
All functions render a SILENT 1920x1080 clip; the caller muxes audio
and burned subtitles.
"""
from __future__ import annotations
import math, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

FPS = 30
W, H = 1920, 1080
FB = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
ENC = ["-r", str(FPS), "-fps_mode", "cfr", "-an", "-c:v", "libx264",
       "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]


def font(sz, bold=True):
    return ImageFont.truetype(FB if bold else FR, sz, index=0)


def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError("cmd failed: " + " ".join(map(str, cmd))[:400]
                           + "\n" + r.stderr.decode()[-1500:])


def dur_of(p):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(p)]).decode().strip())


def text_w(d, s, f):
    b = d.textbbox((0, 0), s, font=f)
    return b[2] - b[0]


def pill(d, x, y, text, f, fill, fg, pad_x=22, h=54, outline=None):
    w = text_w(d, text, f) + pad_x * 2
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=fill,
                        outline=outline, width=3 if outline else 1)
    bb = d.textbbox((0, 0), text, font=f)
    d.text((x + pad_x, y + (h - (bb[3] - bb[1])) / 2 - bb[1]),
           text, font=f, fill=fg)
    return w


def wrap(d, text, f, max_w):
    lines, cur = [], ""
    for ch in text:
        if cur and text_w(d, cur + ch, f) > max_w:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def series_pill(d, label=None):
    import os as _os
    label = label or _os.environ.get("SERIES_LABEL", "防詐騙宣導")
    pill(d, 54, 38, label, font(30), (250, 204, 21, 240), (15, 23, 42, 255))


def bottom_scrim(img, start=760, strength=200):
    d = ImageDraw.Draw(img)
    for y in range(start, H):
        a = int(strength * ((y - start) / (H - start)) ** 1.3)
        d.line([(0, y), (W, y)], fill=(5, 11, 22, a))


def rounded_paste(base, im, xy, r=26):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle(
        [0, 0, im.size[0] - 1, im.size[1] - 1], radius=r, fill=255)
    base.paste(im, xy, m)


def bg_input(src, ss=0.5):
    return ["-stream_loop", "-1", "-ss", f"{ss:.2f}", "-i", str(src)]


def bg_filter(dark=0.0, blur=0):
    vf = (f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,"
          f"crop=1920:1080,fps={FPS},setsar=1")
    if blur:
        vf += f",boxblur={blur}:2"
    if dark:
        vf += f",eq=brightness=-{dark}:saturation=0.75"
    return vf + "[bgv]"


def speaker_tag(d, speaker, right=1866, y=40):
    tag = "以太喵" if speaker == "cat" else "比特汪"
    accent = (125, 211, 252, 255) if speaker == "cat" else (250, 204, 21, 255)
    f = font(28)
    w = text_w(d, tag, f) + 44
    d.rounded_rectangle([right - w, y, right, y + 54], radius=14,
                        fill=(7, 17, 28, 215), outline=accent, width=3)
    d.text((right - w + 22, y + 10), tag, font=f, fill=accent)


def render_broll(src, out, dur, kicker="", headline="", speaker="cat"):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bottom_scrim(ov, 720, 210)
    d = ImageDraw.Draw(ov)
    series_pill(d)
    speaker_tag(d, speaker)
    y = 640
    if kicker:
        pill(d, 70, y, kicker, font(32), (220, 38, 38, 235),
             (255, 255, 255, 255))
        y += 70
    if headline:
        for ln in wrap(d, headline, font(58), 1760)[:2]:
            d.text((72, y), ln, font=font(58), fill=(255, 255, 255, 255),
                   stroke_width=4, stroke_fill=(0, 0, 0, 230))
            y += 70
    ovp = Path(out).with_suffix(".ov.png"); ov.save(ovp)
    run(["ffmpeg", "-y", "-v", "error"] + bg_input(src)
        + ["-loop", "1", "-i", str(ovp), "-filter_complex",
           bg_filter() + ";[bgv][1:v]overlay=0:0:shortest=1,format=yuv420p[v]",
           "-map", "[v]", "-t", f"{dur:.3f}"] + ENC + [str(out)])
    return out


def _host_segment(clip_path, out, dur):
    """ONE semantic host clip, ping-ponged if short; zero auto-rotation."""
    clip_path = Path(clip_path)
    cdur = dur_of(clip_path)
    if dur <= cdur - 0.04:
        vf = (f"[0:v]trim=0:{dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
              f"scale=1920:1080:flags=lanczos,setsar=1[hv]")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(clip_path),
             "-filter_complex", vf, "-map", "[hv]", "-t", f"{dur:.3f}"]
            + ENC + [str(out)])
        return out
    seg_end = max(0.5, cdur - 0.08)
    cycle = max(2, int(round(seg_end * 2.0 * FPS)))
    vf = (f"[0:v]trim=0:{seg_end:.3f},setpts=PTS-STARTPTS,fps={FPS},"
          f"scale=1920:1080:flags=lanczos,setsar=1,split[f][r0];"
          f"[r0]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[r];"
          f"[f][r]concat=n=2:v=1:a=0,loop=-1:size={cycle}:start=0,"
          f"trim=0:{dur:.3f},setpts=PTS-STARTPTS,fps={FPS}[hv]")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(clip_path),
         "-filter_complex", vf, "-map", "[hv]", "-t", f"{dur:.3f}"]
        + ENC + [str(out)])
    return out


def render_host(clip, out, dur, speaker, kicker="", headline=""):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bottom_scrim(ov, 800, 190)
    d = ImageDraw.Draw(ov)
    series_pill(d)
    speaker_tag(d, speaker)
    if kicker:
        pill(d, 54, 106, kicker, font(30), (7, 17, 28, 215),
             (254, 240, 138, 255), outline=(250, 204, 21, 200))
    if headline:
        _hw = text_w(d, headline, font(44)) + 48
        d.rounded_rectangle([54, 168, 54 + _hw, 168 + 72], radius=16,
                            fill=(7, 17, 28, 220),
                            outline=(250, 204, 21, 220), width=3)
        d.text((78, 182), headline, font=font(44),
               fill=(255, 255, 255, 255))
    ovp = Path(out).with_suffix(".ov.png"); ov.save(ovp)
    track = Path(out).with_suffix(".host.mp4")
    _host_segment(clip, track, dur)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(track),
         "-loop", "1", "-i", str(ovp), "-filter_complex",
         "[0:v]setsar=1[bg];[1:v]format=rgba[ov];"
         "[bg][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
         "-map", "[v]", "-t", f"{dur:.3f}"] + ENC + [str(out)])
    return out


def render_pip(bg, host_clip, out, dur, speaker, kicker="",
               headline="", side="right"):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bottom_scrim(ov, 700, 200)
    d = ImageDraw.Draw(ov)
    series_pill(d)
    tx = 70 if side == "right" else 780
    y = 600
    if kicker:
        pill(d, tx, y, kicker, font(34), (220, 38, 38, 240),
             (255, 255, 255, 255), h=58)
        y += 76
    if headline:
        for ln in wrap(d, headline, font(54), 1080)[:2]:
            d.text((tx, y), ln, font=font(54), fill=(255, 255, 255, 255),
                   stroke_width=4, stroke_fill=(0, 0, 0, 230))
            y += 68
    pw, ph = 700, 394
    px = W - pw - 48 if side == "right" else 48
    py = 148
    d.rounded_rectangle([px - 8, py - 8, px + pw + 8, py + ph + 8],
                        radius=22, outline=(250, 204, 21, 255), width=6)
    tag = "以太喵" if speaker == "cat" else "比特汪"
    accent = (125, 211, 252, 255) if speaker == "cat" else (250, 204, 21, 255)
    f = font(26)
    tw = text_w(d, tag, f) + 36
    d.rounded_rectangle([px + 16, py + ph - 52, px + 16 + tw, py + ph - 12],
                        radius=12, fill=(7, 17, 28, 220), outline=accent,
                        width=3)
    d.text((px + 34, py + ph - 48), tag, font=f, fill=accent)
    ovp = Path(out).with_suffix(".ov.png"); ov.save(ovp)
    track = Path(out).with_suffix(".host.mp4")
    _host_segment(host_clip, track, dur)
    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw - 1, ph - 1],
                                           radius=18, fill=255)
    maskp = Path(out).with_suffix(".mask.png"); mask.save(maskp)
    fc = (bg_filter() + ";"
          f"[2:v]fps={FPS},scale={pw}:{ph}:flags=lanczos,setsar=1,format=rgba[hc];"
          f"[3:v]format=gray[mk];[hc][mk]alphamerge[hca];"
          f"[bgv][hca]overlay={px}:{py}:shortest=1[b1];"
          f"[1:v]format=rgba[ov];[b1][ov]overlay=0:0:shortest=1,format=yuv420p[v]")
    run(["ffmpeg", "-y", "-v", "error"] + bg_input(bg)
        + ["-loop", "1", "-i", str(ovp), "-i", str(track),
           "-loop", "1", "-i", str(maskp), "-filter_complex", fc,
           "-map", "[v]", "-t", f"{dur:.3f}"] + ENC + [str(out)])
    return out


def render_evidence(bg, out, dur, panels, kicker="", title="", notes=None):
    """panels: [{img, boxes:[(x0,y0,x1,y1,t_app),...] pixel coords}].
    Real screenshots large/tight, aspect-locked, red boxes drawn over
    0.35s with numbered badge, note chips above subtitle safe zone."""
    notes = notes or []
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    series_pill(d)
    hx = 250
    if kicker:
        pill(d, hx, 34, kicker, font(30), (220, 38, 38, 240),
             (255, 255, 255, 255), h=50)
        hx += text_w(d, kicker, font(30)) + 62
    if title:
        d.text((hx, 30), title, font=font(46), fill=(255, 255, 255, 255),
               stroke_width=3, stroke_fill=(0, 0, 0, 220))
    bottom_scrim(base, 860, 225)
    top, bottom_limit = 112, (755 if notes else 855)
    avail_h, gap, side = bottom_limit - top, 26, 28
    avail_w = W - side * 2
    loaded = []
    for p in panels:
        im = Image.open(p["img"]).convert("RGB")
        im = ImageEnhance.Contrast(im).enhance(1.08)
        im = ImageEnhance.Sharpness(im).enhance(1.45)
        loaded.append((p, im))
    scales = [avail_h / im.height for _, im in loaded]
    widths = [im.width * sc for (_, im), sc in zip(loaded, scales)]
    if sum(widths) + gap * (len(loaded) - 1) > avail_w:
        factor = (avail_w - gap * (len(loaded) - 1)) / sum(widths)
        scales = [sc * factor for sc in scales]
    placed = []
    used_w = sum(im.width * sc for (_, im), sc in zip(loaded, scales)) \
        + gap * (len(loaded) - 1)
    x = side + max(0, (avail_w - used_w) / 2)
    for (p, im), sc in zip(loaded, scales):
        nw, nh = max(2, int(round(im.width * sc))), \
            max(2, int(round(im.height * sc)))
        assert abs((nw / nh) - (im.width / im.height)) < 0.025
        rim = im.resize((nw, nh), Image.Resampling.LANCZOS)
        rim = rim.filter(ImageFilter.UnsharpMask(1.3, 150, 2))
        y = top + (avail_h - nh) // 2
        placed.append((p, rim, int(x), int(y), sc))
        x += nw + gap
    for p, im, x, y, sc in placed:
        sh = Image.new("RGBA", (im.width + 70, im.height + 70), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle(
            [35, 35, im.width + 35, im.height + 35], radius=22,
            fill=(0, 0, 0, 200))
        sh = sh.filter(ImageFilter.GaussianBlur(16))
        base.paste(sh, (x - 35, y - 28), sh)
        rounded_paste(base, im, (x, y), 16)
        d.rounded_rectangle([x, y, x + im.width - 1, y + im.height - 1],
                            radius=16, outline=(248, 113, 113, 255), width=5)
    basep = Path(out).with_suffix(".base.png"); base.save(basep)
    boxes = []
    for p, im, x, y, sc in placed:
        for bx in p.get("boxes", []):
            x0, y0, x1, y1, t_app = bx[:5]
            boxes.append((x + x0 * sc, y + y0 * sc,
                          x + x1 * sc, y + y1 * sc, t_app))
    nfr = max(1, int(round(dur * FPS)))
    ov_path = Path(out).with_suffix(".anim.mov")
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "qtrle",
         str(ov_path)], stdin=subprocess.PIPE)
    for fi in range(nfr):
        t = fi / FPS
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(ov)
        for bi, (sx0, sy0, sx1, sy1, t_app) in enumerate(boxes):
            if t < t_app:
                continue
            prog = min(1.0, (t - t_app) / 0.35)
            pts = [(sx0, sy0), (sx1, sy0), (sx1, sy1), (sx0, sy1), (sx0, sy0)]
            segs = [math.dist(pts[i], pts[i + 1]) for i in range(4)]
            rem = (sum(segs) or 1) * prog
            for i in range(4):
                if rem <= 0:
                    break
                L = segs[i]
                f_ = min(1.0, rem / L) if L else 1
                ax, ay = pts[i]; bx_, by_ = pts[i + 1]
                dd.line([(ax, ay), (ax + (bx_ - ax) * f_,
                                    ay + (by_ - ay) * f_)],
                        fill=(255, 59, 48, 255), width=8)
                rem -= L
            if prog >= 1.0:
                rr = 24
                bx0 = min(W - rr - 4, sx1 + 6)
                by0 = max(rr + 4, sy0 - 6)
                dd.ellipse([bx0 - rr, by0 - rr, bx0 + rr, by0 + rr],
                           fill=(220, 38, 38, 255),
                           outline=(255, 255, 255, 255), width=3)
                nb = str(bi + 1); fnum = font(30)
                bb = dd.textbbox((0, 0), nb, font=fnum)
                dd.text((bx0 - (bb[2] - bb[0]) / 2 - bb[0],
                         by0 - (bb[3] - bb[1]) / 2 - bb[1]),
                        nb, font=fnum, fill=(255, 255, 255, 255))
        if notes:
            fn = font(34)
            chips = [(k, nt, text_w(dd, nt, fn) + 78)
                     for k, nt in enumerate(notes)]
            rows, row_w = [[]], 0
            for c in chips:
                if rows[-1] and row_w + 16 + c[2] > 1840:
                    rows.append([]); row_w = 0
                rows[-1].append(c); row_w += c[2] + 16
            cy = 772 if len(rows) == 1 else 760
            for row in rows:
                total_cw = sum(c[2] for c in row) + 16 * (len(row) - 1)
                cx = max(24, (W - total_cw) / 2)
                for k, nt, cw in row:
                    t_app = 0.3 + k * max(0.5, (dur - 1.0) / len(notes))
                    if t >= t_app:
                        dd.rounded_rectangle(
                            [cx, cy, cx + cw, cy + 62], radius=16,
                            fill=(7, 17, 28, 235),
                            outline=(250, 204, 21, 230), width=3)
                        dd.ellipse([cx + 12, cy + 11, cx + 52, cy + 51],
                                   fill=(250, 204, 21, 255))
                        nb = str(k + 1)
                        dd.text((cx + 32 - text_w(dd, nb, font(26)) / 2,
                                 cy + 15), nb, font=font(26),
                                fill=(15, 23, 42, 255))
                        dd.text((cx + 62, cy + 10), nt, font=fn,
                                fill=(248, 250, 252, 255))
                    cx += cw + 16
                cy += 70
        proc.stdin.write(ov.tobytes())
    proc.stdin.close(); proc.wait()
    run(["ffmpeg", "-y", "-v", "error"] + bg_input(bg)
        + ["-loop", "1", "-i", str(basep), "-i", str(ov_path),
           "-filter_complex",
           bg_filter(0.30, 8)
           + ";[bgv][1:v]overlay=0:0:shortest=1[b];"
             "[b][2:v]overlay=0:0:shortest=1,format=yuv420p[v]",
           "-map", "[v]", "-t", f"{dur:.3f}"] + ENC + [str(out)])
    return out


def render_steps(bg, out, dur, kicker, title, steps, cols=1):
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bottom_scrim(base, 860, 225)
    d = ImageDraw.Draw(base)
    series_pill(d)
    if kicker:
        pill(d, 54, 112, kicker, font(32), (220, 38, 38, 240),
             (255, 255, 255, 255))
    d.text((56, 180), title, font=font(60), fill=(255, 255, 255, 255),
           stroke_width=4, stroke_fill=(0, 0, 0, 220))
    basep = Path(out).with_suffix(".base.png"); base.save(basep)
    n = len(steps)
    nfr = max(1, int(round(dur * FPS)))
    ov_path = Path(out).with_suffix(".anim.mov")
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "qtrle",
         str(ov_path)], stdin=subprocess.PIPE)
    for fi in range(nfr):
        t = fi / FPS
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(ov)
        if cols == 1:
            y0 = 290
            bh = min(150, int((845 - y0) / n) - 14)
            for k, st in enumerate(steps):
                if t < 0.3 + k * max(0.6, (dur - 1.2) / n):
                    continue
                y = y0 + k * (bh + 14)
                dd.rounded_rectangle([120, y, 1800, y + bh], radius=18,
                                     fill=(7, 17, 28, 225),
                                     outline=(56, 189, 248, 200), width=3)
                dd.ellipse([146, y + bh / 2 - 32, 210, y + bh / 2 + 32],
                           fill=(250, 204, 21, 255))
                num = str(k + 1)
                dd.text((178 - text_w(dd, num, font(40)) / 2,
                         y + bh / 2 - 28), num, font=font(40),
                        fill=(15, 23, 42, 255))
                head, _, sub = st.partition("|")
                dd.text((236, y + (bh - 52) / 2 if not sub else y + 8),
                        head, font=font(48), fill=(255, 255, 255, 255))
                if sub:
                    dd.text((236, y + 72), sub, font=font(34),
                            fill=(186, 230, 253, 255))
        else:
            cw, bh = 860, 235
            for k, st in enumerate(steps):
                if t < 0.3 + k * max(0.6, (dur - 1.2) / n):
                    continue
                cx = 80 + (k % 2) * (cw + 40)
                cy = 300 + (k // 2) * (bh + 36)
                dd.rounded_rectangle([cx, cy, cx + cw, cy + bh], radius=20,
                                     fill=(7, 17, 28, 228),
                                     outline=(248, 113, 113, 220), width=4)
                dd.ellipse([cx + 26, cy + 26, cx + 98, cy + 98],
                           fill=(220, 38, 38, 255))
                num = str(k + 1)
                dd.text((cx + 62 - text_w(dd, num, font(44)) / 2,
                         cy + 34), num, font=font(44),
                        fill=(255, 255, 255, 255))
                head, _, sub = st.partition("|")
                dd.text((cx + 120, cy + 32), head, font=font(46),
                        fill=(255, 255, 255, 255))
                if sub:
                    for j, ln in enumerate(wrap(dd, sub, font(32), cw - 150)):
                        dd.text((cx + 120, cy + 104 + j * 42), ln,
                                font=font(32), fill=(254, 240, 138, 255))
        proc.stdin.write(ov.tobytes())
    proc.stdin.close(); proc.wait()
    run(["ffmpeg", "-y", "-v", "error"] + bg_input(bg)
        + ["-loop", "1", "-i", str(basep), "-i", str(ov_path),
           "-filter_complex",
           bg_filter(0.25, 5)
           + ";[bgv][1:v]overlay=0:0:shortest=1[b];"
             "[b][2:v]overlay=0:0:shortest=1,format=yuv420p[v]",
           "-map", "[v]", "-t", f"{dur:.3f}"] + ENC + [str(out)])
    return out


def render_url_compare(bg, out, dur, data, kicker="真假網址對照",
                       title="只看網址結尾"):
    """data: {real_label, real_url, real_suffix, real_points[],
              fake_label, fake_url, fake_suffix, fake_points[]}"""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bottom_scrim(ov, 860, 225)
    d = ImageDraw.Draw(ov)
    series_pill(d)
    hx = 250
    if kicker:
        pill(d, hx, 34, kicker, font(30), (220, 38, 38, 240),
             (255, 255, 255, 255), h=50)
        hx += text_w(d, kicker, font(30)) + 62
    d.text((hx, 30), title, font=font(44), fill=(255, 255, 255, 255),
           stroke_width=3, stroke_fill=(0, 0, 0, 220))
    for side_i, (x, ok) in enumerate(((64, True), (988, False))):
        cy, cw, ch = 148, 868, 685
        fill = (7, 25, 24, 232) if ok else (32, 10, 16, 234)
        outline = (34, 197, 94, 255) if ok else (239, 68, 68, 255)
        d.rounded_rectangle([x, cy, x + cw, cy + ch], radius=26, fill=fill,
                            outline=outline, width=6)
        label = data["real_label"] if ok else data["fake_label"]
        pill(d, x + 34, cy + 32, label, font(36),
             (22, 163, 74, 255) if ok else (220, 38, 38, 255),
             (255, 255, 255, 255), h=60)
        url = data["real_url"] if ok else data["fake_url"]
        suffix = data["real_suffix"] if ok else data["fake_suffix"]
        d.rounded_rectangle([x + 34, cy + 140, x + cw - 34, cy + 280],
                            radius=18, fill=(15, 23, 42, 250),
                            outline=outline, width=3)
        # URL may wrap to two lines; suffix highlighted on its own line end
        lines = wrap(d, url, font(52), cw - 140)
        yy = cy + 168
        for ln in lines[:2]:
            d.text((x + 62, yy), ln, font=font(52),
                   fill=(226, 232, 240, 255))
            yy += 64
        sw = text_w(d, suffix, font(54)) + 28
        d.rounded_rectangle([x + cw - 34 - sw, cy + 292,
                             x + cw - 34, cy + 372], radius=12,
                            fill=(22, 163, 74, 255) if ok
                            else (220, 38, 38, 255))
        d.text((x + cw - 34 - sw + 14, cy + 300), suffix, font=font(54),
               fill=(255, 255, 255, 255))
        d.text((x + 42, cy + 310), "結尾看這裡", font=font(36),
               fill=(254, 240, 138, 255))
        pts = data["real_points"] if ok else data["fake_points"]
        yy = cy + 420
        for txt in pts[:4]:
            for ln in wrap(d, ("● " if ok else "× ") + txt, font(34),
                           cw - 84)[:2]:
                d.text((x + 42, yy), ln, font=font(34),
                       fill=(241, 245, 249, 255))
                yy += 48
            yy += 14
    ovp = Path(out).with_suffix(".urlcmp.png"); ov.save(ovp)
    run(["ffmpeg", "-y", "-v", "error"] + bg_input(bg)
        + ["-loop", "1", "-i", str(ovp), "-filter_complex",
           bg_filter(dark=0.48, blur=6)
           + ";[bgv][1:v]overlay=0:0:shortest=1,format=yuv420p[v]",
           "-map", "[v]", "-t", f"{dur:.3f}"] + ENC + [str(out)])
    return out
