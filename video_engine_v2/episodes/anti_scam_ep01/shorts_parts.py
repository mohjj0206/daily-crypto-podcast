#!/usr/bin/env python3
"""Companion 9:16 Shorts for 防詐騙宣導 first episode."""
import json, math, subprocess, sys, wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
sys.path.insert(0, "/workspace/anti_scam_ep01")
from engine_parts import BROLL, SHOTS, HOST, OUT, WORK, ROOT, REPO, FPS, SR, font, run, dur_of, lufs_of, text_w, pill

TTS = ROOT / "tts"
SCRIPT = json.loads((ROOT / "script.json").read_text())
SB = SCRIPT["shorts_beats"]
SW = WORK / "shorts"
SW.mkdir(exist_ok=True)
W, H = 1080, 1920

def bg_clip(src, ss, dur, dark=0.25, blur=4):
    return ["-stream_loop", "-1", "-ss", f"{ss}", "-i", str(src)]

def base_overlay(kicker, title_lines, accent=(250, 204, 21, 255)):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(0, 420):
        a = int(200 * (1 - y / 420))
        d.line([(0, y), (W, y)], fill=(5, 11, 22, a))
    pill(d, 48, 70, "防詐騙宣導", font(40), (250, 204, 21, 245), (15, 23, 42, 255), h=68)
    if kicker:
        pill(d, 48, 160, kicker, font(38), (220, 38, 38, 240), (255, 255, 255, 255), h=64)
    y = 250
    for ln, col in title_lines:
        f = font(76)
        d.text((50, y), ln, font=f, fill=col, stroke_width=5, stroke_fill=(0, 0, 0, 230))
        y += 96
    return ov

def paste_round(base, im, xy, r=30, outline=(248, 113, 113, 255)):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.size[0]-1, im.size[1]-1], radius=r, fill=255)
    base.paste(im, xy, m)
    ImageDraw.Draw(base).rounded_rectangle([xy[0], xy[1], xy[0]+im.size[0]-1, xy[1]+im.size[1]-1], radius=r, outline=outline, width=6)

def host_strip(ov_or_base, clip_frame_unused=None):
    pass

def render_scene(name, dur, bg, draw_fn, host_clip=None, ss=0.5):
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_fn(base)
    bp = SW / f"{name}.png"
    base.save(bp)
    out = SW / f"{name}.mp4"
    inputs = ["-stream_loop", "-1", "-ss", str(ss), "-i", str(bg), "-loop", "1", "-i", str(bp)]
    fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,boxblur={4}:2,eq=brightness=-0.22:saturation=0.8[bg];"
          f"[bg][1:v]overlay=0:0:shortest=1")
    if host_clip:
        inputs += ["-i", str(host_clip)]
        # host clip scaled to width, placed in lower-middle above subtitle safe zone? subtitles at MarginV 440 -> around y 1400
        fc += "[b0];[2:v]scale=1080:-2,crop=1080:608:0:0,fps=30,setsar=1[h];[b0][h]overlay=0:760:shortest=1"
    fc += ",format=yuv420p[v]"
    run(["ffmpeg", "-y", "-v", "error"] + inputs + ["-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}",
         "-r", str(FPS), "-fps_mode", "cfr", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(out)])
    return out
