#!/usr/bin/env python3
"""Companion 9:16 Shorts for 防詐騙宣導 first episode.

Layout: screenshots and key labels stay in y=140..1360.
Raised subtitles (MarginV=420) occupy y=1380..1520.
y=1520..1920 stays clear for the Shorts UI.
"""
import json, math, subprocess, sys, wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

sys.path.insert(0, "/workspace/anti_scam_ep01")
from engine_parts import BROLL, SHOTS, HOST, OUT, WORK, ROOT, REPO, FPS, SR, font, run, dur_of, lufs_of, render_host_track
from shorts_parts import W, H, SW, base_overlay, paste_round

TTS = ROOT / "tts"
SCRIPT = json.loads((ROOT / "script.json").read_text())
SB = {b["id"]: b for b in SCRIPT["shorts_beats"]}
GAP = 0.18

def load_wav(p):
    return np.frombuffer(subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(p), "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"]), np.float32)

def note_card(d, x, y, w, num, text, color=(250, 204, 21, 255), h=100):
    f = font(44)
    d.rounded_rectangle([x, y, x + w, y + h], radius=20, fill=(8, 15, 30, 230), outline=color, width=4)
    d.ellipse([x + 16, y + (h - 56) / 2, x + 72, y + (h - 56) / 2 + 56], fill=(220, 38, 38, 255))
    nb = str(num)
    bb = d.textbbox((0, 0), nb, font=font(36))
    cy = y + h / 2
    d.text((x + 44 - (bb[2] - bb[0]) / 2 - bb[0], cy - (bb[3] - bb[1]) / 2 - bb[1]), nb, font=font(36), fill=(255, 255, 255, 255))
    d.text((x + 92, y + (h - 56) / 2), text, font=f, fill=(255, 255, 255, 255))
    return y + h + 16

def shot_image(path, crop=None, max_w=900, max_h=780, bright=1.08):
    im = Image.open(path).convert("RGB")
    if crop:
        im = im.crop(crop)
    sc = min(max_w / im.width, max_h / im.height)
    im = im.resize((max(2, int(im.width * sc)), max(2, int(im.height * sc))), Image.Resampling.LANCZOS)
    im = ImageEnhance.Brightness(im).enhance(bright)
    im = ImageEnhance.Sharpness(im).enhance(1.35)
    return im

# Shorten only the silent pause between the two closing speakers.
CLOSE_CUT_START = 3.23
CLOSE_CUT_END = 3.73
CLOSE_REMOVED = CLOSE_CUT_END - CLOSE_CUT_START
CLOSE_SWITCH = 3.30
END_TAIL = 0.35

def closing_audio():
    arr = load_wav(TTS / f"sh06_{SB['sh06']['speaker']}.wav")
    a, b = int(round(CLOSE_CUT_START * SR)), int(round(CLOSE_CUT_END * SR))
    if np.max(np.abs(arr[a:b])) > 0.001:
        raise RuntimeError("The closing pause selected for removal is not silent")
    edited = np.concatenate([arr[:a], arr[b:]])
    hop = SR // 100
    count = len(edited) // hop
    rms = np.sqrt(np.mean(edited[:count * hop].reshape(count, hop) ** 2, axis=1))
    active = np.flatnonzero(rms > 10 ** (-40 / 20))
    speech_end = (int(active[-1]) + 1) * hop / SR
    return edited, speech_end

def _load_close_clip(key):
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(HOST[key]), "-vf",
        f"fps={FPS},scale=984:684:force_original_aspect_ratio=increase:flags=lanczos,crop=984:684",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    return np.frombuffer(raw, np.uint8).reshape(-1, 684, 984, 3)

def _active_loop(cache, ranges, n):
    """Loop active portions at native speed, reversing continuously at each end."""
    seq = []
    for key, start, end in ranges:
        if key not in cache:
            cache[key] = _load_close_clip(key)
        frames = cache[key]
        a = int(round(start * FPS))
        b = min(len(frames) - 1, int(round(end * FPS)))
        seq.extend((key, i) for i in range(a, b + 1))
    cycle = seq + seq[-2:0:-1]
    return [cache[k][i] for k, i in (cycle[t % len(cycle)] for t in range(n))]

def _combine_hosts(left, right, lo, hi):
    """Join independent host animations along a low-difference background seam."""
    h, w, _ = left.shape
    step = 4
    cost = np.abs(left[::step, lo:hi:step].astype(np.float32) -
                  right[::step, lo:hi:step].astype(np.float32)).mean(axis=2)
    rows, cols = cost.shape
    acc = cost[0].copy()
    back = np.zeros((rows, cols), np.int8)
    ar = np.arange(cols)
    for y in range(1, rows):
        opts = np.stack([np.r_[1e9, acc[:-1]] + 1.5, acc, np.r_[acc[1:], 1e9] + 1.5])
        choice = opts.argmin(axis=0)
        back[y] = choice - 1
        acc = cost[y] + opts[choice, ar]
    path = np.zeros(rows, np.int32)
    path[-1] = int(acc.argmin())
    for y in range(rows - 1, 0, -1):
        path[y - 1] = path[y] + int(back[y, path[y]])
    xs = np.interp(np.arange(h), np.arange(rows) * step, path * step + lo)
    alpha = np.clip((np.arange(w)[None, :] - xs[:, None] + 6) / 12, 0, 1).astype(np.float32)[..., None]
    return np.clip(left * (1 - alpha) + right * alpha, 0, 255).astype(np.uint8)

def render_closing_hosts(out, dur):
    """sh06_dog.wav is 100% spoken by 比特汪 (male voice):
    0..3.30s ("收到詐騙不用慌張，先停下來辨別真偽。") -> dual_dog_explain (比特汪 calm reassure, 以太喵 calmly listening)
    3.30s..end ("完整步驟在幣圈報報的防詐騙宣導，訂閱並分享給家人！") -> dual_dog_excited (比特汪 friendly CTA, 以太喵 smiling/listening).
    Zero auto-rotation, zero speaker mismatch!"""
    raw_track = out.with_suffix(".1080p.mp4")
    render_host_track([("dual_dog_explain", CLOSE_SWITCH, 0.0), ("dual_dog_excited", None, 0.30)], raw_track, dur)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_track), "-vf",
         f"fps={FPS},scale=984:684:force_original_aspect_ratio=increase:flags=lanczos,crop=984:684,setsar=1",
         "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(out)])
    return out

def compose(name, dur, bg, overlay, host_clip=None, host_box=None, ss=0.4):
    bp = SW / f"{name}.png"
    overlay.save(bp)
    out = SW / f"{name}.mp4"
    inputs = ["-stream_loop", "-1", "-ss", str(ss), "-i", str(bg), "-loop", "1", "-i", str(bp)]
    fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,"
          f"boxblur=6:2,eq=brightness=-0.28:saturation=0.75[bg];[bg][1:v]overlay=0:0:shortest=1")
    if host_clip:
        track = SW / f"{name}_host.mp4"
        if name == "sh06":
            render_closing_hosts(track, dur)
        else:
            render_host_track(host_clip, track, dur + 0.2)
        inputs += ["-i", str(track)]
        x, y, hw, hh = host_box
        fc += (f"[b0];[2:v]fps={FPS},scale={hw}:{hh}:force_original_aspect_ratio=increase,"
               f"crop={hw}:{hh},setsar=1[h];[b0][h]overlay={x}:{y}:shortest=1")
    fc += ",format=yuv420p[v]"
    run(["ffmpeg", "-y", "-v", "error"] + inputs + ["-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}",
         "-r", str(FPS), "-fps_mode", "cfr", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(out)])
    return out

def scene_hook(dur):
    ov = base_overlay("假蝦皮 iMessage", [("蝦皮盜刷", (255, 255, 255, 255)), ("10萬5千？", (248, 113, 113, 255)), ("不用慌張，先別點", (250, 204, 21, 255))])
    im = shot_image(SHOTS["user1"], crop=(40, 300, 1160, 2050), max_w=820, max_h=760)
    paste_round(ov, im, ((W - im.width) // 2, 540))
    return compose("sh01", dur, BROLL["mixkit_39780_messages_arrive_phone"], ov)

def scene_rules(dur):
    ov = base_overlay("一句話秒判", [("兩句話", (255, 255, 255, 255)), ("立刻分真假", (250, 204, 21, 255))])
    d = ImageDraw.Draw(ov)
    y = 500
    cards = [
        ("蝦皮不會用陌生信箱", "通知盜刷，也不會叫你加不明 LINE"),
        ("Apple 沒有 LINE 客服", "叫你加 LINE 的，一定是假的"),
    ]
    for i, (a, b) in enumerate(cards, 1):
        d.rounded_rectangle([60, y, W - 60, y + 250], radius=28, fill=(8, 15, 30, 230), outline=(250, 204, 21, 255), width=5)
        d.ellipse([90, y + 28, 170, y + 108], fill=(220, 38, 38, 255))
        d.text((112, y + 40), str(i), font=font(48), fill=(255, 255, 255, 255))
        d.text((196, y + 36), a, font=font(56), fill=(250, 204, 21, 255))
        d.text((110, y + 140), b, font=font(42), fill=(255, 255, 255, 255))
        y += 290
    return compose("sh02", dur, BROLL["mixkit_1814_business_person_devices"], ov)

def scene_apple(dur):
    ov = base_overlay("同一套劇本", [("Apple Pay", (255, 255, 255, 255)), ("高額訂閱通知", (248, 113, 113, 255))])
    im = shot_image(SHOTS["user2"], crop=(30, 140, 1170, 2100), max_w=780, max_h=760)
    paste_round(ov, im, ((W - im.width) // 2, 520))
    return compose("sh03", dur, BROLL["mixkit_11549_woman_credit_card_payment"], ov)

def scene_verify(dur):
    ov = base_overlay("自己查證", [("先停下來", (255, 255, 255, 255)), ("自己打開官方 App", (250, 204, 21, 255))])
    d = ImageDraw.Draw(ov)
    y = 490
    for i, t in enumerate(["自己打開蝦皮 App 查訂單", "絕不從陌生訊息加入 LINE", "有疑問就撥 165"], 1):
        y = note_card(d, 70, y, W - 140, i, t, h=96)
    im = shot_image(SHOTS["shopee_official_contact"], max_w=820, max_h=500)
    paste_round(ov, im, ((W - im.width) // 2, min(y + 8, 1360 - im.height)))
    return compose("sh04", dur, BROLL["mixkit_21262_person_using_smartphone"], ov)

def scene_sos(dur):
    ov = base_overlay("已經誤踩？", [("先別慌", (255, 255, 255, 255)), ("照順序止血", (250, 204, 21, 255))])
    d = ImageDraw.Draw(ov)
    y = 490
    for i, t in enumerate(["已匯款：立刻撥 165 並報警", "請銀行圈存止付", "已給帳密或驗證碼：掛失停卡", "馬上更改密碼"], 1):
        y = note_card(d, 60, y, W - 120, i, t, h=104)
    d.rounded_rectangle([60, y + 6, W - 60, y + 112], radius=20, fill=(127, 29, 29, 235))
    d.text((88, y + 30), "只找 165、警察、卡片背面銀行電話", font=font(40), fill=(255, 255, 255, 255))
    return compose("sh05", dur, BROLL["mixkit_12823_atm_touchscreen"], ov)

def scene_close(dur):
    ov = base_overlay("", [("收到詐騙不用慌張", (255, 255, 255, 255)), ("先停下來，辨別真偽", (250, 204, 21, 255))])
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle([70, 470, W - 70, 610], radius=24, fill=(8, 15, 30, 225), outline=(250, 204, 21, 255), width=4)
    d.text((118, 504), "完整步驟在幣圈報報", font=font(52), fill=(255, 255, 255, 255))
    # animated duo studio clip, fully above the subtitle band
    d.rounded_rectangle([36, 640, W - 36, 1348], radius=28, outline=(250, 204, 21, 255), width=6)
    return compose("sh06", dur, BROLL["mixkit_22873_woman_checking_texts"], ov, HOST["duo_wave"], host_box=(48, 652, 984, 684))

def burn(silent, audio, ass, dest, duration=None):
    esc = str(ass).replace(":", r"\:")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(audio),
         "-vf", f"ass='{esc}',format=yuv420p", "-map", "0:v:0", "-map", "1:a:0",
         "-r", "30", "-fps_mode", "cfr", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
         "-c:a", "aac", "-b:a", "160k"] + (["-t", f"{duration:.6f}"] if duration is not None else ["-shortest"]) + ["-movflags", "+faststart", str(dest)])

def main():
    order = ["sh01", "sh02", "sh03", "sh04", "sh05", "sh06"]
    makers = dict(sh01=scene_hook, sh02=scene_rules, sh03=scene_apple, sh04=scene_verify, sh05=scene_sos, sh06=scene_close)
    clips = []
    placements = {}
    t = 0.0
    audio_parts = []
    close_edit = None
    for bid in order:
        b = SB[bid]
        wav = TTS / f"{bid}_{b['speaker']}.wav"
        d = dur_of(wav)
        seg = d + GAP
        placements[bid] = (t, d)
        audio = load_wav(wav)
        if bid == "sh06":
            audio, speech_end = closing_audio()
            desired_end = t + speech_end + END_TAIL
            final_end = round(desired_end * FPS) / FPS
            # Compensate for frame rounding in the preceding scenes.
            preceding_video = sum(dur_of(c) for c in clips)
            seg = final_end - t
            clips.append(makers[bid](final_end - preceding_video))
            close_edit = dict(start=t, cut_start=CLOSE_CUT_START, cut_end=CLOSE_CUT_END,
                              removed=CLOSE_REMOVED, speech_end=t + speech_end)
        else:
            clips.append(makers[bid](seg))
        audio_parts.append((t, audio))
        t += seg
        print("shorts", bid, round(seg, 2), flush=True)
    total = t
    lst = SW / "concat.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in clips))
    silent = SW / "shorts_silent.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-r", str(FPS), "-fps_mode", "cfr", "-t", f"{total:.6f}", "-pix_fmt", "yuv420p", "-an", str(silent)])
    n = int(math.ceil(total * SR)) + SR
    mix = np.zeros(n, np.float32)
    for t0, arr in audio_parts:
        i0 = int(round(t0 * SR))
        mix[i0:i0 + len(arr)] += arr[: max(0, n - i0)]
    mix = mix[: int(total * SR)]
    raw = SW / "shorts_audio.wav"
    with wave.open(str(raw), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -0.98, 0.98) * 32767).astype(np.int16).tobytes())
    norm = SW / "shorts_audio_norm.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af",
         f"loudnorm=I=-14:TP=-1.5:LRA=11,apad,atrim=duration={total:.6f}", "-ar", str(SR), "-ac", "2", str(norm)])
    measured = lufs_of(norm)
    if measured is not None and abs(measured + 14) >= 0.2:
        corrected = SW / "shorts_audio_corrected.wav"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(norm), "-af",
             f"volume={-14 - measured:.2f}dB,alimiter=limit=0.84:level=false:latency=true",
             "-ar", str(SR), "-ac", "2", str(corrected)])
        corrected.replace(norm)
    # loudnorm can drop a few final samples; restore exact audio length with silence.
    with wave.open(str(norm), "rb") as wf:
        params = wf.getparams()
        pcm = wf.readframes(wf.getnframes())
    target_bytes = int(round(total * params.framerate)) * params.nchannels * params.sampwidth
    pcm = pcm[:target_bytes]
    pcm += bytes(target_bytes - len(pcm))
    with wave.open(str(norm), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(pcm)
    json.dump(dict(total=total, close_edit=close_edit, placements={k: [round(v[0], 3), round(v[1], 3)] for k, v in placements.items()}),
              open(SW / "shorts_timeline.json", "w"), ensure_ascii=False, indent=1)
    print("shorts total", round(total, 2), "silent", dur_of(silent), flush=True)

if __name__ == "__main__":
    main()
