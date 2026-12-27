import json, os, subprocess, glob, math, tarfile, urllib.request
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
EP = json.load(open(os.path.join(BASE, "episode.json"), encoding="utf-8"))
LINES = EP["lines"]
FONT = subprocess.check_output(["bash", "-c", "fc-list | grep -i 'NotoSansCJK.*Bold' | head -1 | cut -d: -f1"], text=True).strip() or "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
print("font", FONT)

def run(cmd):
    print("+", " ".join(cmd[:8]), "...")
    subprocess.run(cmd, check=True)

def dur(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], text=True))

# material
mat_dir = os.path.join(BASE, "material")
if not glob.glob(os.path.join(mat_dir, "*.mp4")):
    os.makedirs(mat_dir, exist_ok=True)
    url = os.environ["MATERIAL_URL"]
    tar_path = os.path.join(BASE, "material.tar.gz")
    urllib.request.urlretrieve(url, tar_path)
    with tarfile.open(tar_path) as tf:
        tf.extractall(mat_dir)
segs = sorted(glob.glob(os.path.join(mat_dir, "**", "*.mp4"), recursive=True))
print("segs", len(segs), segs)
assert len(segs) == 20, segs

# voice wavs from azure_tts_lines output converted by workflow
wavs = [os.path.join(BASE, "audio", f"L{i}.wav") for i in range(len(LINES))]
SPEED=1.20
vdurs = [dur(w)/SPEED for w in wavs]
voice_total = sum(vdurs)
pause = max(0.12, min(0.6, (115.0 - voice_total) / len(LINES)))
print("voice_total", voice_total, "pause", pause, "est_total", voice_total + pause * len(LINES))

def wrap(text, width=15):
    parts, cur = [], ""
    for ch in text:
        cur += ch
        if ch in "，。！？、" and len(cur) >= 8:
            parts.append(cur); cur = ""
        elif len(cur) >= width:
            parts.append(cur); cur = ""
    if cur: parts.append(cur)
    # merge tiny tail
    if len(parts) > 1 and len(parts[-1]) <= 4:
        parts[-2] += parts[-1]; parts.pop()
    return "\n".join(parts[:3])

os.makedirs(os.path.join(BASE, "work"), exist_ok=True)
crop_top = {10: 0.20, 14: 0.25}  # segment idx: clip3, clip9 (avoid clear real faces at top)
parts = []
timeline = []
t = 0.0
for i, line in enumerate(LINES):
    d = vdurs[i] + pause
    timeline.append({"idx": i, "clip": EP["clips_order"][i] if i < 20 else "endcard", "start": round(t, 2), "dur": round(d, 2), "line": line})
    t += d
    sub = os.path.join(BASE, "work", f"sub{i}.txt")
    open(sub, "w", encoding="utf-8").write(wrap(line))
    title_txt = os.path.join(BASE, "work", "title.txt")
    open(title_txt, "w", encoding="utf-8").write("夢時代八樓動漫展｜偶爾離開幣圈")
    draw = (f"drawtext=fontfile='{FONT}':textfile='{title_txt}':fontsize=44:fontcolor=yellow:borderw=3:bordercolor=black:"
            f"box=1:boxcolor=black@0.45:boxborderw=14:x=(w-text_w)/2:y=54,"
            f"drawtext=fontfile='{FONT}':textfile='{sub}':fontsize=56:fontcolor=white:borderw=3:bordercolor=black:"
            f"box=1:boxcolor=black@0.55:boxborderw=18:x=(w-text_w)/2:y=h-text_h-190:line_spacing=12")
    out = os.path.join(BASE, "work", f"part{i:02d}.mp4")
    if i < 20:
        src = segs[i]
        sd = dur(src)
        vf_parts = []
        if i in crop_top:
            vf_parts.append(f"crop=iw:ih*{1-crop_top[i]}:0:ih*{crop_top[i]}")
        if sd < d:
            vf_parts.append(f"setpts={d/sd:.4f}*PTS")
        vf_parts += ["scale=1080:1920:flags=lanczos", "fps=30", draw]
        run(["ffmpeg", "-y", "-v", "error", "-i", src, "-t", f"{d:.3f}", "-vf", ",".join(vf_parts),
             "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-pix_fmt", "yuv420p", out])
    else:
        big = os.path.join(BASE, "work", "big.txt")
        open(big, "w", encoding="utf-8").write("夢時代八樓\n動漫展逛完了！\n\n偶爾離開幣圈\n的日常生活")
        vf = (f"drawtext=fontfile='{FONT}':textfile='{big}':fontsize=92:fontcolor=yellow:borderw=4:bordercolor=black:"
              f"x=(w-text_w)/2:y=(h-text_h)/2-160:line_spacing=26," + draw)
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x1b2a6b:s=1080x1920:r=30:d={d:.3f}",
             "-vf", vf, "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-pix_fmt", "yuv420p", out])
    parts.append(out)

concat_list = os.path.join(BASE, "work", "concat.txt")
open(concat_list, "w").write("".join(f"file '{p}'\n" for p in parts))
silent = os.path.join(BASE, "work", "silent.mp4")
run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat_list, "-c", "copy", silent])
total = dur(silent)
print("silent_total", total)

# voice track with pauses
voice_parts = []
for i, w in enumerate(wavs):
    vp = os.path.join(BASE, "work", f"v{i}.wav")
    run(["ffmpeg", "-y", "-v", "error", "-i", w, "-af", f"atempo={SPEED},aresample=48000,apad=pad_dur={pause:.3f}", "-t", f"{vdurs[i]+pause:.3f}", vp])
    voice_parts.append(vp)
vlist = os.path.join(BASE, "work", "vconcat.txt")
open(vlist, "w").write("".join(f"file '{p}'\n" for p in voice_parts))
voice = os.path.join(BASE, "work", "voice.wav")
run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", vlist, "-c", "copy", voice])

# anime-style chiptune BGM (original synthesis, no copyrighted music)
sr = 48000
n = int(total * sr)
bgm = np.zeros(n, dtype=np.float64)
bpm = 142
beat = 60 / bpm
chords = [(261.63, 329.63, 392.00), (220.00, 261.63, 329.63), (174.61, 220.00, 261.63), (196.00, 246.94, 293.66)]
rng = np.random.default_rng(7)
step = beat / 2
for s in range(int(total / step)):
    chord = chords[(s // 8) % 4]
    f = chord[s % 3] * 2
    start = int(s * step * sr); length = int(step * sr * 0.92)
    tt = np.arange(length) / sr
    env = np.exp(-tt * 6)
    wave = np.sign(np.sin(2 * np.pi * f * tt)) * 0.5 + np.sin(2 * np.pi * f * tt) * 0.5
    end = min(n, start + length)
    bgm[start:end] += wave[:end-start] * env[:end-start] * 0.16
    if s % 2 == 0:  # bass
        bf = chord[0] / 2
        bl = int(beat * sr * 0.9)
        tt2 = np.arange(bl) / sr
        end2 = min(n, start + bl)
        bgm[start:end2] += np.sin(2 * np.pi * bf * tt2)[:end2-start] * np.exp(-tt2 * 3)[:end2-start] * 0.22
    if s % 2 == 1:  # hat
        hl = int(0.03 * sr)
        end3 = min(n, start + hl)
        bgm[start:end3] += rng.normal(0, 0.05, end3 - start) * np.exp(-np.arange(end3-start) / sr * 120)
fade = int(1.2 * sr)
bgm[-fade:] *= np.linspace(1, 0, fade)
bgm[:int(0.3*sr)] *= np.linspace(0, 1, int(0.3*sr))
bgm_path = os.path.join(BASE, "work", "bgm.wav")
import wave as wave_mod
with wave_mod.open(bgm_path, "wb") as wf:
    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
    wf.writeframes((np.clip(bgm, -1, 1) * 32767).astype(np.int16).tobytes())

final = os.path.join(BASE, "final.mp4")
run(["ffmpeg", "-y", "-v", "error", "-i", silent, "-i", voice, "-i", bgm_path,
     "-filter_complex", "[1:a]volume=1.0[v];[2:a]volume=0.55[b];[v][b]amix=inputs=2:duration=first:dropout_transition=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
     "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
     "-movflags", "+faststart", "-shortest", final])
print("final_dur", dur(final))

# evidence frames
os.makedirs(os.path.join(BASE, "check10s"), exist_ok=True)
tt = 5
while tt < total:
    run(["ffmpeg", "-y", "-v", "error", "-ss", str(tt), "-i", final, "-frames:v", "1", "-q:v", "2",
         os.path.join(BASE, "check10s", f"check_{tt}.jpg")])
    tt += 10
run(["ffmpeg", "-y", "-v", "error", "-i", final, "-vf", "fps=1/4,scale=216:384,tile=6x6", "-frames:v", "1",
     os.path.join(BASE, "sheet.jpg")])
run(["ffmpeg", "-y", "-v", "error", "-ss", "2", "-i", final, "-frames:v", "1", "-q:v", "2", os.path.join(BASE, "cover.jpg")])
json.dump({"timeline": timeline, "voice_total": voice_total, "pause": pause, "final_dur": dur(final),
           "azure_chars": sum(map(len, LINES)), "clips_used": EP["clips_order"]},
          open(os.path.join(BASE, "qa.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("DONE", final)
