"""每10秒截圖檢查（Mo 2026-12-25 09:37；字幕欄 14:21-14:24）。

用法: python scripts/frame_check_10s.py <video.mp4> <out_dir>
每10秒抽一幀、組 contact sheet、產 checklist.md 與
subtitle_frame_checks.json（字幕抽幀證據骨架）。
交付前執行者必須逐張親眼看意義/對位/遮擋，以及字幕存在/
完整可讀/零遮擋；逐張填 subtitle_visible/readable/occluded
（未填 null，字幕閘門 fail-closed），填完併入
subtitle_evidence.frame_checks（media/subtitle_gate.py）。
發現問題當下解決，解決不了就不用該呈現方式改其他方式，
循環到每10秒檢查都沒問題才放出成品。程式只產證據，不代替眼睛。
"""
import subprocess, sys, os, math, json

def probe_duration(path):
    out = subprocess.check_output(["ffprobe","-v","error","-show_entries",
        "format=duration","-of","json",path], text=True)
    return float(json.loads(out)["format"]["duration"])

def main():
    video, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    dur = probe_duration(video)
    times = [t for t in range(5, int(dur), 10)] or [max(0, dur/2)]
    frames = []
    for t in times:
        f = os.path.join(out_dir, f"t{t:04d}.jpg")
        subprocess.run(["ffmpeg","-y","-v","error","-ss",str(t),"-i",video,
                        "-frames:v","1","-q:v","3",f], check=True)
        frames.append((t, f))
    # contact sheets 12 張一頁
    sheets = []
    for i in range(0, len(frames), 12):
        batch = frames[i:i+12]
        sheet = os.path.join(out_dir, f"sheet_{i//12+1:02d}.jpg")
        inputs = []
        for _, f in batch: inputs += ["-i", f]
        n = len(batch); cols = 3; rows = math.ceil(n/cols)
        fc = "".join(f"[{j}:v]scale=640:360[v{j}];" for j in range(n))
        fc += "".join(f"[v{j}]" for j in range(n)) + f"xstack=inputs={n}:layout=" + \
              "|".join(f"{(j%cols)*640}_{(j//cols)*360}" for j in range(n)) + "[out]"
        subprocess.run(["ffmpeg","-y","-v","error",*inputs,"-filter_complex",fc,
                        "-map","[out]","-frames:v","1","-q:v","3",sheet], check=True)
        sheets.append(sheet)
    with open(os.path.join(out_dir,"checklist.md"),"w",encoding="utf-8") as fh:
        fh.write(f"# 每10秒截圖檢查\n\n影片 {video} 時長 {dur:.1f}s，共 {len(frames)} 幀\n\n")
        fh.write("| 時間 | 意義 | 對位 | 遮擋 | 字幕存在 | 字幕可讀 | 字幕遮擋 | 判定 |\n")
        fh.write("|---|---|---|---|---|---|---|---|\n")
        for t,_ in frames: fh.write(f"| {t}s |  |  |  |  |  |  |  |\n")
    # 字幕抽幀證據骨架：三欄留 null 待執行者逐張親眼核對後填寫，
    # 未填時 media/subtitle_gate.py fail-closed 擋公開。
    evidence_path = os.path.join(out_dir, "subtitle_frame_checks.json")
    with open(evidence_path, "w", encoding="utf-8") as fh:
        json.dump({
            "duration_seconds": round(dur, 3),
            "frame_checks": [{
                "time_seconds": t,
                "frame": os.path.basename(f),
                "subtitle_visible": None,
                "subtitle_readable": None,
                "subtitle_occluded": None,
            } for t, f in frames],
        }, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(json.dumps({"duration":dur,"frames":[t for t,_ in frames],
                      "sheets":sheets,
                      "subtitle_frame_checks":evidence_path}))
if __name__ == "__main__":
    main()
