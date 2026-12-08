"""Render image and video B-roll through the production Revideo adapter."""
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

# Direct script execution places scripts/ on sys.path, not the repository root.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from media.story_capture import render_slide_video


def _has_audio(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    streams = json.loads(result.stdout or "{}").get("streams") or []
    return any(stream.get("codec_type") == "audio" for stream in streams)


def main():
    root = Path.cwd()
    os.environ["REVIDEO_ENABLED"] = "true"
    languages = subprocess.run(
        ["tesseract", "--list-langs"], check=True, capture_output=True, text=True,
    ).stdout
    if "chi_tra" not in languages or "eng" not in languages:
        raise RuntimeError("Revideo pixel audit requires Tesseract chi_tra and eng language data.")
    audit = root / "revideo_smoke_audit.jsonl"
    image_path = root / "revideo_smoke_background.png"
    video_path = root / "revideo_smoke_background.mp4"
    Image.new("RGB", (1920, 1080), (22, 34, 46)).save(image_path)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=0x1c3446:s=1920x1080:r=30:d=2",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-shortest", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(video_path),
        ],
        check=True, capture_output=True, timeout=60,
    )
    scene = {
        "title": "Revideo 自動化渲染驗證",
        "layout": "process_flow",
        "visual_direction": {
            "layout": "process_flow",
            "narrative_role": "mechanism",
            "motion": "parallax",
            "reveal_motion": "process",
            "visual_beat": "mechanism_reveal",
        },
        "visual_elements": {
            "steps": [
                {"label": "研究", "detail": "來源與證據"},
                {"label": "分析", "detail": "機制與數據"},
                {"label": "結論", "detail": "可驗證的影響"},
            ]
        },
    }
    image_output = root / "revideo_smoke_image.mp4"
    render_slide_video(
        1, scene, 2.0, [], str(image_path), None, "Revideo production smoke",
        frame_count=60, output_path=str(image_output), audit_path=str(audit),
    )
    video_output = root / "revideo_smoke_video_broll.mp4"
    render_slide_video(
        2, scene, 2.0, [0.2, 0.8, 1.4], str(video_path), None,
        "Revideo production smoke", frame_count=60,
        output_path=str(video_output), audit_path=str(audit),
    )
    chart_scene = {
        "title": "各公鏈穩定幣供應量",
        "layout": "bar_comparison",
        "chart": {
            "unit": "US$B",
            "points": [
                {"label": "Ethereum", "value": 120, "display": "120B"},
                {"label": "Tron", "value": 75, "display": "75B"},
                {"label": "Solana", "value": 24, "display": "24B"},
            ],
        },
    }
    chart_output = root / "revideo_smoke_native_chart.mp4"
    render_slide_video(
        4, chart_scene, 2.0, [0.2, 0.8, 1.4], None, None,
        "Revideo native chart smoke", frame_count=60,
        output_path=str(chart_output), audit_path=str(audit),
    )
    native_output = root / "revideo_smoke_native_motion.mp4"
    render_slide_video(
        3, scene, 2.0, [0.2, 0.8, 1.4], None, None,
        "Revideo native layout smoke", frame_count=60,
        output_path=str(native_output), audit_path=str(audit),
    )
    outputs = (image_output, video_output, native_output, chart_output)
    for output in outputs:
        if not output.is_file() or output.stat().st_size < 1024:
            raise RuntimeError("Revideo smoke render did not produce an MP4: " + str(output))
    if any(_has_audio(output) for output in outputs):
        raise RuntimeError("Revideo scene retained an audio track; narration must be mixed only once.")
    rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines() if line]
    if len(rows) != 4 or any(row.get("renderer") != "revideo" for row in rows):
        raise RuntimeError("Revideo smoke audit does not confirm all production render paths.")
    if any(row.get("audit_method") != "revideo_tesseract_pixel_sample"
           or not (row.get("pixel_audit") or {}).get("available") for row in rows):
        raise RuntimeError("Revideo smoke audit did not measure actual rendered pixels with OCR.")
    if {row.get("media_role") for row in rows} != {"broll", "native"}:
        raise RuntimeError("Revideo smoke audit did not exercise both real-media and native layouts.")
    if not any(
        row.get("slide_metadata", {}).get("effective_layout") == "bar_comparison"
        for row in rows
    ):
        raise RuntimeError("Revideo smoke audit did not confirm the native animated bar-chart layout.")
    if any(row.get("frame_count") != 60 or row.get("resolution") != "1920x1080" for row in rows):
        raise RuntimeError("Revideo smoke audit reported unexpected resolution or frame count.")
    print("[REVIDEO_SMOKE_TEST] PASS: image/video B-roll, native motion and animated chart rendered; audio is silent.")


if __name__ == "__main__":
    main()
