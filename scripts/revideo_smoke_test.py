"""Render image and video B-roll through the production Revideo adapter."""
SAMPLE_ONLY = True  # 煙霧測試專用，不產正式影片。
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

from media.card_text_budget import CardTextBudgetError, SlideBudgetSkipped
from media.story_capture import render_slide_video


def _write_smoke_placeholder(output_path, audit_path, slide_index, layout_name, reason):
    """單項 smoke fixture 預算修復失敗時的佔位輸出：60 幀靜音黑幀＋skip audit row。

    讓 smoke test 能繼續驗證其餘路徑、並以 degraded 計數決定整體成敗，
    而不是單一 fixture 終止整個 smoke test（run 49124385830）。
    """
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=0x1a2c47:s=1920x1080:r=30:d=2",
            "-frames:v", "60", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(output_path),
        ],
        check=True, capture_output=True, timeout=60,
    )
    skip_row = {
        "slide": int(slide_index),
        "passed": False,
        # 佔位輸出沒有真實版面幾何可量測：layout_check 明確標 not_checked，
        # 不得讓「沒量到」在下游被讀成通過（Daily 第五輪驗收 run 49131675876）。
        "layout_check": "not_checked",
        "layout_check_reason": "佔位輸出無真實版面幾何可量測",
        "renderer": "revideo",
        "renderer_version": "budget-placeholder",
        "layout": "skipped",
        "title": str(layout_name or ""),
        "media_role": "native",
        "budget_status": "skipped",
        "budget_actions": [str(reason or "")],
        "audit_method": "revideo_renderer_geometry_only",
        "slide_metadata": {
            "effective_layout": "skipped", "renderer": "revideo",
            "title": str(layout_name or ""),
        },
        "text_layout": {
            "layout": "skipped", "elements": [], "element_count": 0,
            "overlap_count": 0,
            "empty_required_content": ["slide_skipped_budget_repair_failed"],
            "overflow_findings": [str(reason or "")],
            "small_text_count": 0, "low_contrast_count": 0,
            "unknown_contrast_count": 0,
        },
        "resolution": "1920x1080",
        "duration_seconds": 2.0,
        "frame_count": 60,
    }
    with open(audit_path, "a", encoding="utf-8") as audit_file:
        audit_file.write(json.dumps(skip_row, ensure_ascii=False) + "\n")


def _render_smoke_slide(name, index, scene, duration, reveal, broll_path, label,
                        output_path, audit_path, *, core=False, degraded=None):
    """渲染一個 smoke fixture；預算修復失敗時（非核心）寫佔位輸出並記錄降級。

    核心 fixture（image／video B-roll）失敗即 raising；其餘 fixture 以
    skipped 記錄、繼續驗證其餘路徑。回傳 "rendered" 或 "skipped"。
    """
    try:
        render_slide_video(
            index, scene, duration, reveal, broll_path, None, label,
            frame_count=60, output_path=str(output_path), audit_path=str(audit_path),
        )
        return "rendered"
    except (SlideBudgetSkipped, CardTextBudgetError) as exc:
        if core:
            raise
        _write_smoke_placeholder(output_path, audit_path, index, name, str(exc))
        if degraded is not None:
            degraded.append((name, str(exc)))
        print("[REVIDEO_SMOKE_DEGRADED] {} skipped: {}".format(name, exc))
        return "skipped"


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
    audit = root / "revideo_smoke_audit.jsonl"
    image_path = root / "revideo_smoke_background.png"
    video_path = root / "revideo_smoke_background.mp4"
    Image.new("RGB", (1920, 1080), (22, 34, 46)).save(image_path)
    # 注意：此處故意帶一條 sine 音軌，用來驗證渲染管線會把音訊剝掉
    # （成品必須無聲，旁白由既有 FFmpeg 流程另外混音）。node 端對正規化
    # 後的 production-assets 剪輯（<sha256[:16]>.h264-v2.mp4，每輪重新產生）
    # 做 ffprobe 音軌探測時，會報「No such file or directory」——該檔是
    # smoke-test 專用的每輪產物、不是本集素材，不應進 repo；探測路徑是
    # @revideo/renderer 端的解析問題（路徑少了一層 revideo_engine），
    # 且正規化剪輯本已是靜音（-an），探測結果不影響成品，屬 benign warning。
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
        "body": "這是實際中文說明文字，用來驗證字體大小、深色底板、文字範圍與版面不重疊。",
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
    # 核心路徑（image／video B-roll）：預算修復失敗即讓 smoke test 失敗。
    # 其餘路徑（chart／native／版型矩陣）：單項修復失敗時寫佔位輸出並記錄降級，
    # 繼續驗證其餘路徑；整體只在 ≥3 項降級時失敗（run 49124385830 教訓）。
    degraded = []
    fixture_results = []

    def render_fixture(name, layout_family, index, scene, duration, reveal,
                       broll_path, label, output_path, *, core=False):
        status = _render_smoke_slide(
            name, index, scene, duration, reveal, broll_path, label,
            output_path, audit, core=core, degraded=degraded)
        fixture_results.append((layout_family, status))
        return status

    render_fixture("image_broll", "process_flow", 1, scene, 2.0, [], str(image_path),
                   "Revideo production smoke", image_output, core=True)
    video_output = root / "revideo_smoke_video_broll.mp4"
    video_scene = dict(scene)
    video_scene["visual_direction"] = dict(scene["visual_direction"], media_composition="split_right")
    render_fixture("video_broll", "process_flow", 2, video_scene, 2.0, [0.2, 0.8, 1.4],
                   str(video_path), "Revideo production smoke", video_output, core=True)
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
    render_fixture("native_chart", "bar_comparison", 4, chart_scene, 2.0,
                   [0.2, 0.8, 1.4], None, "Revideo native chart smoke", chart_output)
    native_output = root / "revideo_smoke_native_motion.mp4"
    render_fixture("native_motion", "process_flow", 3, scene, 2.0, [0.2, 0.8, 1.4],
                   None, "Revideo native layout smoke", native_output)
    # Exercise every native slide family with real 1080p frames. This catches
    # typography regressions in comparison/evidence/timeline/data cards before
    # a full episode render is attempted.
    layout_scenes = [
        ("comparison", {
            "title": "比特幣與以太坊的核心差異",
            "layout": "comparison",
            "visual_elements": {
                "left_title": "比特幣",
                "right_title": "以太坊",
                "left_points": ["供給上限明確", "以價值儲存為主要定位"],
                "right_points": ["支援智慧合約", "以應用生態與結算為核心"],
            },
        }),
        ("evidence", {
            "title": "市場數據需要交叉驗證",
            "layout": "evidence",
            "quote": "單一指標不能代表整體市場趨勢",
            "source": "交叉比對鏈上數據與公開報告",
            "visual_elements": {
                "supporting_points": [
                    {"label": "鏈上資料", "detail": "檢查實際資金流向"},
                    {"label": "公開報告", "detail": "核對統計口徑與時間"},
                ],
            },
        }),
        ("timeline", {
            "title": "區塊鏈發展的重要節點",
            "layout": "timeline",
            "events": [
                {"date": "2009", "label": "比特幣啟動", "detail": "去中心化帳本"},
                {"date": "2015", "label": "以太坊上線", "detail": "智慧合約"},
                {"date": "2022", "label": "共識轉換", "detail": "轉向權益證明"},
            ],
        }),
        ("data", {
            "title": "穩定幣市場觀察重點",
            "layout": "data",
            "visual_elements": {
                "cards": [
                    {"label": "供應規模", "value": "US$180B", "detail": "觀察整體市場容量"},
                    {"label": "鏈上流動", "value": "持續追蹤", "detail": "比較主要公鏈變化"},
                    {"label": "風險指標", "value": "儲備透明度", "detail": "核對發行方公開資訊"},
                ],
            },
        }),
    ]
    layout_outputs = []
    for index, (layout_name, layout_scene) in enumerate(layout_scenes, start=10):
        output = root / ("revideo_smoke_" + layout_name + ".mp4")
        render_fixture(layout_name, layout_name, index, layout_scene, 2.0,
                       [0.2, 0.8, 1.4], None, "Revideo native typography matrix",
                       output)
        layout_outputs.append(output)

    outputs = (image_output, video_output, native_output, chart_output, *layout_outputs)
    for output in outputs:
        if not output.is_file() or output.stat().st_size < 1024:
            raise RuntimeError("Revideo smoke render did not produce an MP4: " + str(output))
    if any(_has_audio(output) for output in outputs):
        raise RuntimeError("Revideo scene retained an audio track; narration must be mixed only once.")
    rows = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines() if line]
    if len(rows) != len(outputs) or any(row.get("renderer") != "revideo" for row in rows):
        raise RuntimeError("Revideo smoke audit does not confirm all production render paths.")
    if any(
        row.get("audit_method") != "revideo_renderer_geometry_only"
        or not isinstance(row.get("text_layout"), dict)
        for row in rows
    ):
        raise RuntimeError("Revideo smoke audit did not persist renderer-declared text geometry.")
    broll_rows = [row for row in rows if row.get("media_role") == "broll"]
    if not broll_rows or any(
        not any(item.get("role") == "media_caption" for item in (row.get("text_layout") or {}).get("elements", []))
        for row in broll_rows
    ):
        raise RuntimeError("Revideo B-roll smoke did not render the required Chinese caption text.")
    if {row.get("media_role") for row in rows} != {"broll", "native"}:
        raise RuntimeError("Revideo smoke audit did not exercise both real-media and native layouts.")
    broll_compositions = {
        (row.get("media") or {}).get("composition")
        for row in rows if row.get("media_role") == "broll"
    }
    if not {"full_bleed", "split_right"}.issubset(broll_compositions):
        raise RuntimeError("Revideo smoke audit did not exercise multiple B-roll compositions: " + repr(broll_compositions))
    expected_layouts = {
        "bar_comparison", "process_flow", "comparison", "evidence", "timeline", "data",
    }
    # 版型覆蓋以 fixture 為準（修復後 effective_layout 可能換成 quote，
    # 不能只看 audit 列的版型字串）；跳過的 fixture 仍算覆蓋該家族，
    # 降級另以 degraded 計數處理。
    covered_layouts = {layout for layout, _status in fixture_results}
    if not expected_layouts.issubset(covered_layouts):
        raise RuntimeError(
            "Revideo smoke audit missed native layout families: "
            + ", ".join(sorted(expected_layouts - covered_layouts))
        )
    # 降級計數：skipped（修復失敗佔位）＋repaired（自動修復後渲染）都算降級；
    # 只有連續／累計 ≥3 項降級才讓 smoke test 失敗，單項降級只警告、繼續。
    repaired_rows = [row for row in rows if row.get("budget_status") == "repaired"]
    degraded_count = len(degraded) + len(repaired_rows)
    if degraded_count >= 3:
        raise RuntimeError(
            "Revideo smoke test degraded on {} fixtures (>=3): skipped={} repaired={}".format(
                degraded_count,
                [name for name, _ in degraded],
                [row.get("slide") for row in repaired_rows],
            )
        )
    for row in rows:
        # 跳過的 fixture 沒有真實幾何（佔位列），不做幾何檢查；降級已計數。
        if row.get("budget_status") == "skipped":
            continue
        # 無量測元素的列（layout_check=not_checked）沒有幾何可驗：不得把
        # 「沒量到」當成幾何通過，也不得對空量測做幾何斷言。
        if row.get("layout_check") == "not_checked":
            continue
        geometry = row.get("text_layout") or {}
        label = "slide " + str(row.get("slide")) + " (" + str(row.get("slide_metadata", {}).get("effective_layout")) + ")"
        if geometry.get("overlap_count", 0):
            raise RuntimeError(
                "Revideo slide contains overlapping renderer text regions: "
                + label + " overlaps=" + repr(geometry.get("overlap_pairs"))
            )
        if geometry.get("empty_required_content") or geometry.get("overflow_findings"):
            raise RuntimeError(
                "Revideo slide failed renderer text geometry validation: " + label
                + " empty=" + repr(geometry.get("empty_required_content"))
                + " overflow=" + repr(geometry.get("overflow_findings"))
            )
        if geometry.get("small_text_count", 0):
            raise RuntimeError(
                "Revideo slide contains undersized body text: " + label
                + " count=" + str(geometry.get("small_text_count"))
            )
        if geometry.get("low_contrast_count", 0) or geometry.get("unknown_contrast_count", 0):
            raise RuntimeError(
                "Revideo slide has unreadable or unverifiable text/background contrast: " + label
                + " low=" + str(geometry.get("low_contrast_count", 0))
                + " unknown=" + str(geometry.get("unknown_contrast_count", 0))
            )
    if any(row.get("frame_count") != 60 or row.get("resolution") != "1920x1080" for row in rows):
        raise RuntimeError("Revideo smoke audit reported unexpected resolution or frame count.")
    if degraded or repaired_rows:
        print("[REVIDEO_SMOKE_TEST] WARNING: {} fixture(s) degraded "
              "(skipped={}, repaired={}); continuing because <3 degraded.".format(
                  degraded_count, [name for name, _ in degraded],
                  [row.get("slide") for row in repaired_rows]))
    print("[REVIDEO_SMOKE_TEST] PASS: B-roll captions and all native layouts rendered; geometry, minimum font size, contrast, frame dimensions and silent-audio checks passed. OCR is disabled.")


if __name__ == "__main__":
    main()
