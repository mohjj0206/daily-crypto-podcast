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
    render_slide_video(
        1, scene, 2.0, [], str(image_path), None, "Revideo production smoke",
        frame_count=60, output_path=str(image_output), audit_path=str(audit),
    )
    video_output = root / "revideo_smoke_video_broll.mp4"
    video_scene = dict(scene)
    # H7：B-roll 場景一律全幅、不疊簡報卡片——split_right 也不再有文字欄，
    # media_composition 只影響已停用的疊層計畫，故改 full_bleed。
    video_scene["visual_direction"] = dict(scene["visual_direction"], media_composition="full_bleed")
    render_slide_video(
        2, video_scene, 2.0, [0.2, 0.8, 1.4], str(video_path), None,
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
    # G2：原生 process_flow＋標題-only steps（run 48917004431 直接死因）。
    # MVRV S1 的 steps 是純字串，_items 產生 {"label": ..., "detail": ""}；
    # 標題-only 卡片在 addCard 讀 innerHeight 決定行數，宣告順序錯就 TDZ
    # 整幕死亡。舊 smoke 只有帶 detail 的 process_flow，從未觸發此分支。
    title_only_scene = {
        "title": "MVRV 是溫度計",
        "layout": "process_flow",
        "visual_elements": {
            "steps": [
                "MVRV 量的是全市場平均獲利狀態",
                "低於 1 不保證見底",
                "高於 3.5 不代表明天必跌",
            ]
        },
    }
    title_only_output = root / "revideo_smoke_native_process_flow_title_only.mp4"
    render_slide_video(
        5, title_only_scene, 2.0, [0.2, 0.8, 1.4], None, None,
        "Revideo native title-only process flow smoke", frame_count=60,
        output_path=str(title_only_output), audit_path=str(audit),
    )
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
        render_slide_video(
            index, layout_scene, 2.0, [0.2, 0.8, 1.4], None, None,
            "Revideo native typography matrix", frame_count=60,
            output_path=str(output), audit_path=str(audit),
        )
        layout_outputs.append(output)

    # H1：原生 evidence＋長內文（run 48919217824 R1：S2／S4 重製時
    # Evidence 內文換行超 5 行、舊程式直接 throw 整幕死亡）。
    # 內文約 200 字、42px 約 6 行，降級後必須成功渲染（縮字／截斷），
    # 不得再 throw。
    long_evidence_scene = {
        "title": "MVRV 只看全市場平均",
        "layout": "evidence",
        "body": "MVRV 只看全市場平均，長短期持有者行為不同，沉睡幣拉低平均成本，"
                "搭配其他指標一起看才完整，單一指標不能代表整體市場趨勢，"
                "低於 1 不保證見底，高於 3.5 不代表明天必跌，溫度計量的是狀態不是水晶球。",
        "quote": "單一指標不能代表整體市場趨勢",
        "source": "交叉比對鏈上數據與公開報告",
    }
    long_evidence_output = root / "revideo_smoke_evidence_long_body.mp4"
    render_slide_video(
        20, long_evidence_scene, 2.0, [0.2, 0.8, 1.4], None, None,
        "Revideo native evidence long body smoke", frame_count=60,
        output_path=str(long_evidence_output), audit_path=str(audit),
    )
    layout_outputs.append(long_evidence_output)

    # H6：comparison 巨大數字（range_chart → 左右大數字＋結論橫條）與
    # document 逐段藍底亮起。兩者都走 _scene_payload 的新欄位，必須
    # 成功渲染，不得因 payload 缺欄位而壞版。
    big_number_scene = {
        "title": "MVRV 的四個冷熱區間",
        "layout": "comparison",
        "range_chart": {
            "edge_left": "＜1",
            "edge_right": "＞3.5",
            "zones": [{"label": "平均虧損"}, {"label": "溫和獲利"},
                      {"label": "獲利偏高"}, {"label": "極端獲利"}],
        },
        "lines": ["平均虧損：熊市末段常出現", "溫和獲利：復甦盤整",
                  "獲利偏高：留意賣壓", "極端獲利：頂部常出現"],
    }
    big_number_output = root / "revideo_smoke_comparison_big_numbers.mp4"
    render_slide_video(
        21, big_number_scene, 2.0, [0.2, 0.8, 1.4], None, None,
        "Revideo comparison big numbers smoke", frame_count=60,
        output_path=str(big_number_output), audit_path=str(audit),
    )
    layout_outputs.append(big_number_output)

    document_scene = {
        "title": "量子電腦逼近，比特幣還剩多少時間",
        "layout": "document",
        "lines": ["第一段：研究指出量子糾錯效率大幅提升",
                  "第二段：編碼效率從 98 個物理位元降到 48 個"],
        "source": "Nature 論文摘要",
    }
    document_output = root / "revideo_smoke_document.mp4"
    render_slide_video(
        22, document_scene, 2.0, [0.2, 0.8, 1.4], None, None,
        "Revideo document layout smoke", frame_count=60,
        output_path=str(document_output), audit_path=str(audit),
    )
    layout_outputs.append(document_output)

    outputs = (image_output, video_output, native_output, chart_output, title_only_output, *layout_outputs)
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
    # H7（Mo 2026-12-12）：全幅場景幕不疊任何簡報卡片——B-roll 稽核的文字
    # 元素必須是空的（字幕由後端 ffmpeg 燒錄，不在 Revideo 疊層裡）。
    # 舊契約「B-roll 必須有 media_caption」已廢止：有字幕卡就是 H7 失敗。
    if not broll_rows or any(
        (row.get("text_layout") or {}).get("elements")
        for row in broll_rows
    ):
        raise RuntimeError("Revideo B-roll smoke rendered slide cards over full-frame media (H7).")
    if {row.get("media_role") for row in rows} != {"broll", "native"}:
        raise RuntimeError("Revideo smoke audit did not exercise both real-media and native layouts.")
    broll_compositions = {
        (row.get("media") or {}).get("composition")
        for row in rows if row.get("media_role") == "broll"
    }
    if broll_compositions != {"full_bleed"}:
        raise RuntimeError("Revideo smoke B-roll scenes must all be full_bleed (H7): " + repr(broll_compositions))
    expected_layouts = {
        "bar_comparison", "process_flow", "comparison", "evidence", "timeline", "data",
    }
    observed_layouts = {
        row.get("slide_metadata", {}).get("effective_layout") for row in rows
    }
    if not expected_layouts.issubset(observed_layouts):
        raise RuntimeError(
            "Revideo smoke audit missed native layout families: "
            + ", ".join(sorted(expected_layouts - observed_layouts))
        )
    for row in rows:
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
    print("[REVIDEO_SMOKE_TEST] PASS: B-roll captions and all native layouts rendered; geometry, minimum font size, contrast, frame dimensions and silent-audio checks passed. OCR is disabled.")


if __name__ == "__main__":
    main()
