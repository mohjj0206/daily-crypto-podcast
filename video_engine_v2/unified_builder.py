"""統一 builder（Mo 2027-01-02，Hub §34）：小樣與正式同一入口同一版面。

本地小樣與 GitHub Actions 正式片必須跑本檔同一 render 路徑，
差別只准 mode=sample 截短 beats/時長；禁止本地另寫組裝腳本做小樣、
正式片走另一套 builder（2027-01-02 龐氏片簡報蓋 B-roll 教訓）。
版面寫死：素材全幅、關鍵字卡右上小卡(<=25%、不蓋中央/字幕區)、
字幕底部保留區、標示左上Credit/右上示意（§29）。
episode JSON: {width,height,fps,beats:[{narration,keyword,asset,
duration_s,label,credit}],broll_evidence{...},layout_evidence{...}}
組裝前複驗 broll 宣告 + layout 遮擋閘門，壞的當場擋。
"""
from __future__ import annotations
import argparse, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def validate_episode(ep: dict) -> dict:
    """sample/formal 共用驗證；回傳 layout_evidence（缺則依版面常數產生）。"""
    W, H = int(ep.get("width", 1920)), int(ep.get("height", 1080))
    beats = ep.get("beats") or []
    if not beats:
        raise ValueError("episode 無 beats")
    # B-roll 宣告複驗（有宣告必驗；新製作必附，見 §30/§31）
    ev = ep.get("broll_evidence") or {}
    cuts = (ev.get("cuts") if isinstance(ev, dict) else None) or ep.get("broll_cuts")
    if cuts:
        from scripts.broll_skill import declare_broll
        declare_broll({}, cuts, (ev.get("line") if isinstance(ev, dict) else "") or ep.get("broll_line", ""))
    layout = ep.get("layout_evidence") or {
        "width": W, "height": H,
        "scenes": [{"scene": i+1, "kind": b.get("kind", "broll"),
                    "material_rect": [0, 0, W, H],
                    "card_rect": [int(W*0.72), int(H*0.06), int(W*0.24), int(H*0.16)] if b.get("keyword") else None,
                    "host_rect": None} for i, b in enumerate(beats)],
    }
    from scripts.layout_occlusion_gate import declare_layout
    declare_layout(layout)
    return layout

def select_beats(ep: dict, mode: str) -> list:
    beats = list(ep.get("beats") or [])
    if mode == "sample":
        return beats[: int(ep.get("sample_beats", 3))]
    if mode == "formal":
        return beats
    raise ValueError(f"mode 只准 sample/formal：{mode}")

def render(ep: dict, out: Path, mode: str = "formal") -> Path:
    """唯一 render 路徑：素材全幅 + 右上關鍵字小卡 + 底部字幕帶。
    sample/formal 只差 beats 數量，版面參數完全相同。"""
    layout = validate_episode(ep)
    W, H, fps = int(ep.get("width", 1920)), int(ep.get("height", 1080)), int(ep.get("fps", 30))
    beats = select_beats(ep, mode)
    out.parent.mkdir(parents=True, exist_ok=True)
    parts = []
    for i, b in enumerate(beats):
        dur = float(b.get("duration_s", 4))
        seg = out.with_name(f"{out.stem}.seg{i}.mp4")
        kw = str(b.get("keyword") or "").replace("'", "").replace(":", " ")
        sub = str(b.get("narration") or "").replace("'", "").replace(":", " ")
        label = str(b.get("label") or "示意影片")
        credit = str(b.get("credit") or "")
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},"
              f"drawbox=x={int(W*0.72)}:y={int(H*0.06)}:w={int(W*0.24)}:h={int(H*0.16)}:color=black@0.55:t=fill,"
              f"drawtext=text='{kw}':x={int(W*0.74)}:y={int(H*0.10)}:fontsize={max(28,H//28)}:fontcolor=white,"
              f"drawtext=text='{label}':x={int(W*0.86)}:y=24:fontsize={max(24,H//36)}:fontcolor=white,"
              f"drawtext=text='{credit}':x=24:y=24:fontsize={max(24,H//36)}:fontcolor=white,"
              f"drawbox=x=0:y={int(H*0.84)}:w={W}:h={int(H*0.16)}:color=black@0.65:t=fill,"
              f"drawtext=text='{sub}':x=(w-text_w)/2:y={int(H*0.89)}:fontsize={max(32,H//24)}:fontcolor=white")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(b["asset"]),
                        "-t", str(dur), "-vf", vf, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(seg)], check=True)
        parts.append(seg)
    lst = out.with_name(out.stem + ".concat.txt")
    lst.write_text("\n".join(f"file '{p.resolve()}'" for p in parts), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", "-movflags", "+faststart", str(out)], check=True)
    out.with_suffix(".layout_evidence.json").write_text(
        json.dumps({"mode": mode, "builder": "video_engine_v2/unified_builder.py",
                    "layout_evidence": layout}, ensure_ascii=False, indent=1), encoding="utf-8")
    return out

def main() -> None:
    ap = argparse.ArgumentParser(description="統一 builder：小樣/正式同一路徑（Hub §34）")
    ap.add_argument("--episode", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", choices=["sample", "formal"], required=True)
    ap.add_argument("--validate-only", action="store_true")
    a = ap.parse_args()
    ep = json.loads(Path(a.episode).read_text(encoding="utf-8"))
    validate_episode(ep)
    if a.validate_only:
        print(f"validate ok mode={a.mode} beats={len(select_beats(ep, a.mode))}")
        return
    print(render(ep, Path(a.out), a.mode))

if __name__ == "__main__":
    main()
