"""Render a short real Revideo clip inside the production container."""
import json
import os
from pathlib import Path

from PIL import Image

from media.revideo_renderer import render_revideo_slide


def main():
    root = Path.cwd()
    output = root / "revideo_smoke.mp4"
    audit = root / "revideo_smoke_audit.jsonl"
    image_path = root / "revideo_smoke_background.png"
    Image.new("RGB", (1920, 1080), (22, 34, 46)).save(image_path)
    render_revideo_slide(
        {
            "title": "Revideo 自動化渲染驗證",
            "layout": "process_flow",
            "visual_elements": {
                "steps": [
                    {"label": "研究", "detail": "來源與證據"},
                    {"label": "分析", "detail": "機制與數據"},
                    {"label": "結論", "detail": "可驗證的影響"},
                ]
            },
        },
        2.0,
        str(image_path),
        str(output),
        1,
        frame_count=60,
        audit_path=str(audit),
    )
    if not output.is_file() or output.stat().st_size < 1024:
        raise RuntimeError("Revideo smoke render did not produce an MP4.")
    rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines() if line]
    if len(rows) != 1 or rows[0].get("renderer") != "revideo":
        raise RuntimeError("Revideo smoke audit does not confirm real engine usage.")
    print("[REVIDEO_SMOKE_TEST] PASS: " + str(output))


if __name__ == "__main__":
    main()
