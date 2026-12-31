# 二創每日一篇 scaffold: Muse 備 spec.json, 程式建 episode 目錄。
# 版型 A 訪談全幅+底部評論穿插 / B 以太喵大隻評論+背景素材 / C 圖卡數字(低頻)
import json, os, sys
LAYOUTS = {"A": "訪談全幅+底部評論穿插", "B": "以太喵右下角小隻評論+背景素材", "C": "圖卡數字(低頻)"}
SUBTITLE_FONT_FLOOR = {"SubOrig": 58, "SubCmt": 64}  # 1280x720 手機可讀下限 (Mo 2026-12-24 23:03)
# Mo 2026-12-25 08:22: 評論字幕下方全寬置中, 只避開右下角以太喵, 不得限制中左窄框
# 舊值 MarginL=40/MarginR=360 把字幕框壓成 40..920 (中心480) 是中偏左根因
SUBTITLE_LAYOUT = {"play_res_x": 1280, "play_res_y": 720, "alignment": 2,
                   "margin_l": 48, "margin_r": 48, "margin_v": 28,
                   "cat_overlay": {"x": 992, "y": 340, "w": 260, "h": 260}}
def validate_subtitle_layout(layout=None):
    lay = layout or SUBTITLE_LAYOUT
    box_w = lay["play_res_x"] - lay["margin_l"] - lay["margin_r"]
    center = lay["margin_l"] + box_w / 2
    assert lay["alignment"] == 2, "字幕須下方置中 alignment=2"
    assert lay["margin_l"] <= 64 and lay["margin_r"] <= 64, "字幕左右邊距不得把框壓成窄框"
    assert box_w >= 1152, f"字幕框寬 {box_w} < 1152, 非全寬"
    assert center == lay["play_res_x"] / 2, f"字幕中心 {center} 非畫面中心"
    cat = lay["cat_overlay"]
    sub_top = lay["play_res_y"] - lay["margin_v"] - 77  # 64px 字級單行高約77
    assert cat["y"] + cat["h"] <= sub_top, "以太喵底邊須在字幕帶上方, 不得遮字幕"
    return True
# Mo 2026-12-25 08:24/08:25: 黃色只給評論字幕, 字級>=64, 圖層最上層(overlay後燒ass)不被覆蓋
# 字卡不用全黃: 標題依主題輪替色盤, 內容白字, 章節青字
COMMENT_SUBTITLE = {"style": "SubCmt", "color": "yellow", "font_floor": 64, "layer": "top_after_overlay"}
CARD_COLOR_RULE = {"yellow_reserved_for": "SubCmt",
                   "title_palette": ["cyan", "green", "orange", "purple", "red"],
                   "body_color": "white", "chapter_color": "cyan"}
def validate_card_colors(title_color, body_color="white"):
    assert title_color != "yellow" and body_color != "yellow", "黃色保留給評論字幕, 字卡不得全黃"
    assert title_color in CARD_COLOR_RULE["title_palette"], "字卡標題色須在主題色盤內"
    assert title_color != body_color, "字卡標題與內容須不同色"
    return True
def validate_scenes(scenes, title=""):
    assert scenes and str(scenes[0][2]).startswith("開場"), "開場說明必填: 第一幕 chapter 須以開場開頭"
    # 開頭不鋪陳閘門（Mo 2026-12-31）：第一幕旁白直接情境/衝突或
    # 名人衝突原話，不先介紹背景/為什麼聊；標題承諾開頭兌現。
    try:
        from scripts.narration_rules import check_opening_no_preamble
    except ImportError:
        from narration_rules import check_opening_no_preamble
    _opening = check_opening_no_preamble(str(scenes[0][4]), title)
    assert _opening["ok"], "開頭不鋪陳閘門（名人訪談）：" + _opening["reason"]
    assert str(scenes[-1][2]).startswith("結尾"), "結尾必填: 最後一幕 chapter 須以結尾開頭"
    for sc in scenes:
        if sc[1] != "I":
            continue
        subs = sc[5][2]
        assert subs, f"{sc[0]} 訪談翻譯字幕必填"
        assert subs[0][0] <= 1.0, f"{sc[0]} 訪談字幕須從段首開始"
        cov = sum(y - x for x, y, _ in subs) / (subs[-1][1] - subs[0][0])
        assert cov >= 0.95, f"{sc[0]} 訪談翻譯覆蓋 {cov:.2f} < 0.95 (漏句)"
        assert all(subs[i+1][0] - subs[i][1] <= 2.0 for i in range(len(subs)-1)), f"{sc[0]} 訪談字幕間隔 >2s"
    return True
def choose_layout(scene, prev=None):
    kind, kw, text = scene[1], str(scene[3]), str(scene[4])
    if kind == "I":
        want = "A"
    elif kind == "C" or any(k in kw + text for k in ["億", "%", "美元", "筆", "頁"]):
        want = "C"
    else:
        want = "B"
    if want == prev and want != "A":
        want = "B" if prev != "B" else "C"
    return want
def scaffold(spec, out_root="episodes"):
    assert spec.get("guardrails"), "事實護欄必填"
    imp=spec.get("impact") or {}
    assert all(imp.get(k) for k in ("benefit","harm","actual_impact","verified_numbers")), "影響分析必填: 好處/壞處/實際影響/查證數字"
    assert "causality_proven" in imp, "因果證明標示必填"
    validate_scenes(spec["scenes"], spec.get("title", ""))
    _fonts = spec.get("subtitle_fonts") or SUBTITLE_FONT_FLOOR
    assert all(_fonts.get(k, 0) >= v for k, v in SUBTITLE_FONT_FLOOR.items()), "字幕字級低於下限"
    validate_subtitle_layout(spec.get("subtitle_layout"))
    kinds = [s[1] for s in spec["scenes"]]
    assert kinds.count("I") >= 3, "訪談須多段貫穿"
    _iv=spec.get("interview_seconds"); _tot=spec.get("total_seconds")
    assert _iv and _tot and _iv/_tot>=0.50, "訪談佔整片須>=50%（Mo 2026-12-24）"
    assert kinds.count("C") <= max(1, len(kinds) // 3), "圖卡最少"
    d = os.path.join(out_root, "erchuang-" + spec["slug"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "scenes.py"), "w") as f:
        f.write("# -*- coding: utf-8 -*-\nSCENES=" + repr([tuple(s) for s in spec["scenes"]]) + "\n")
    with open(os.path.join(d, "guardrails.md"), "w") as f:
        f.write("# guardrails\n" + "\n".join("- " + g for g in spec["guardrails"]) + "\n")
    # 字幕證據骨架（Mo 2026-12-25）：訪談翻譯逐句＋評論文字先
    # 入共用格式；絕對時間/bbox 由渲染端 ASS 產出時補齊，
    # frame_checks 逐張親眼填寫前公開 fail-closed。
    _sub_scenes = []
    for _sc in spec["scenes"]:
        if _sc[1] == "I":
            for _start, _end, _text in _sc[5][2]:
                _sub_scenes.append({
                    "scene": _sc[0], "track": "orig", "style": "SubOrig",
                    "narration_text": _text, "subtitle_text": _text,
                    "font_size_px": SUBTITLE_FONT_FLOOR["SubOrig"],
                    "line_count": 1})
        elif str(_sc[4]).strip():
            _sub_scenes.append({
                "scene": _sc[0], "track": "commentary",
                "style": "SubCmt", "color": "yellow",
                "narration_text": str(_sc[4]),
                "subtitle_text": str(_sc[4]),
                "font_size_px": SUBTITLE_FONT_FLOOR["SubCmt"],
                "line_count": 1})
    _evidence = {
        "pipeline": "erchuang",
        "duration_seconds": spec.get("total_seconds"),
        "frame_width": SUBTITLE_LAYOUT["play_res_x"],
        "frame_height": SUBTITLE_LAYOUT["play_res_y"],
        "reserved_zone": [48/1280, 615/720, 1232/1280, 692/720],
        "scenes": _sub_scenes,
        "frame_checks": [],
        "note": "骨架：渲染端補逐幕絕對時間/subtitle_bbox，"
                "執行者逐張填 frame_checks 後才可公開",
    }
    with open(os.path.join(d, "subtitle_evidence.json"), "w",
              encoding="utf-8") as f:
        json.dump(_evidence, f, ensure_ascii=False, indent=2)
    # 統一 upload 模板：走 youtube_uploader＋字幕閘門，不再逐集
    # 手寫繞過 bundle/閘門（Caitlin 版自寫 client 為教訓）。
    with open(os.path.join(d, "upload.py"), "w", encoding="utf-8") as f:
        f.write(_UPLOAD_TEMPLATE)
    # Emit runnable v2.9 30fps 以太喵 VTuber + fixed 16:9 branding + 9:16 Shorts builder
    _build_v2 = os.path.join(d, "build_v2.py")
    with open(_build_v2, "w", encoding="utf-8") as bf:
        bf.write(
            "#!/usr/bin/env python3\n"
            "from pathlib import Path\n"
            "import sys\n"
            "from video_engine_v2.series_video_builder import build_series_main_mp4, build_series_companion_shorts_mp4\n\n"
            "def main():\n"
            "    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('out/celebrity_interview_main.mp4')\n"
            "    shorts = out.with_name(out.stem + '_shorts.mp4')\n"
            "    fast = '--fast-smoke' in sys.argv\n"
            "    print(build_series_main_mp4('celebrity_interview_meow', out, fast_smoke=fast))\n"
            "    print(build_series_companion_shorts_mp4('celebrity_interview_meow', shorts, fast_smoke=fast))\n\n"
            "if __name__ == '__main__':\n"
            "    main()\n"
        )
    return d

_UPLOAD_TEMPLATE = '''"""名人訪談上傳（scaffold 統一模板，預設 unlisted）。

字幕閘門（Mo 2026-12-25）：公開必過同目錄 subtitle_evidence.json
複核（media/subtitle_evidence.enforce_subtitle_gate），不公開
警告放行；不得繞過 bundle/閘門自寫上傳。
環境變數：YT_PRIVACY_STATUS（預設 unlisted）、
SUBTITLE_EVIDENCE_PATH（預設同目錄 subtitle_evidence.json）。
同目錄需 meta.json（title/description/tags/video/thumbnail）。
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))
os.chdir(HERE)
import youtube_uploader
from media.subtitle_evidence import enforce_subtitle_gate

privacy = youtube_uploader.env_privacy_status()
enforce_subtitle_gate(
    os.environ.get("SUBTITLE_EVIDENCE_PATH")
    or os.path.join(HERE, "subtitle_evidence.json"),
    privacy, "erchuang")
meta = json.load(open("meta.json", encoding="utf-8"))
yt = youtube_uploader.build_youtube_client()
video_id = youtube_uploader._insert_video(
    yt, meta.get("video", "long.mp4"), meta["title"],
    meta.get("description", ""), meta.get("tags", []),
    "名人訪談主片", privacy_status=privacy)
youtube_uploader.upload_thumbnail(
    yt, video_id, meta.get("thumbnail", "thumbnail.jpg"))
json.dump({"video_id": video_id,
           "url": f"https://www.youtube.com/watch?v={video_id}",
           "privacy": privacy},
          open("upload_result.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("VIDEO_ID", video_id, "privacy", privacy)
'''
if __name__ == "__main__":
    print(scaffold(json.load(open(sys.argv[1]))))
