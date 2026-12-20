"""Unit tests for dual-track subtitle/TTS number system & VTuber seating/waveform invariants."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from video_engine_v2.text_tracks import (
    build_tts_text,
    normalize_display_text,
    prepare_dual_track,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestBuildTtsText:
    @pytest.mark.parametrize(
        "display, expected",
        [
            ("$47,067", "四萬七千零六十七美元"),
            ("$47K", "四萬七千美元"),
            ("$3.13億", "三點一三億美元"),
            ("3.13億美元", "三點一三億美元"),
            ("+3.18%", "正百分之三點一八"),
            ("+$3.18%", "正百分之三點一八"),
            ("-2.45%", "負百分之二點四五"),
            ("-$902.4M", "負九億零二百四十萬美元"),
            ("+$47.7M", "正四千七百七十萬美元"),
            ("-$8.43B", "負八十四點三億美元"),
            ("$22T", "二十二兆美元"),
            ("$22.0T", "二十二兆美元"),
            ("$1.9T", "一點九兆美元"),
            ("+$3.5T", "正三點五兆美元"),
            ("58.6%", "百分之五十八點六"),
            ("12", "十二"),
            ("11週", "十一週"),
            ("24小時", "二十四小時"),
            ("2026/12/20", "二零二六年十二月二十日"),
            ("2026年12月20日", "二零二六年十二月二十日"),
            ("$1,559.61", "一千五百五十九點六一美元"),
            ("0.919", "零點九一九"),
            ("-0.088", "負零點零八八"),
            ("+0.18", "正零點一八"),
            ("T+2", "T加二"),
            ("Q4", "第四季"),
        ],
    )
    def test_required_examples(self, display: str, expected: str) -> None:
        assert build_tts_text(display) == expected

    def test_no_raw_digits_left_in_spoken_track(self) -> None:
        samples = [
            "BTC $47,067 (+3.18%)，24小時爆倉 $3.13億，恐慌指數 12！",
            "BTC ETF 單週流出 -$902.4M，Q4 累計 -$8.43B，ETH 轉正 +$47.7M 終結 11週流出。",
            "2026/12/20 老莫分數 +0.18，MVRV 0.919，NUPL -0.088，RSI 21.1。",
        ]
        for s in samples:
            spoken = build_tts_text(s)
            assert not re.search(r"\d", spoken), f"Raw digit leaked into TTS: {spoken}"
            assert "點" in spoken or "." not in s


class TestNormalizeDisplayText:
    def test_converts_chinese_numerals_to_arabic(self) -> None:
        assert "$47,067" in normalize_display_text("比特幣報四萬七千零六十七美元")
        assert "$3.13億" in normalize_display_text("三點一三億美元空單爆倉")
        assert "3.18%" in normalize_display_text("二十四小時上漲三點一八趴")
        assert "24小時" in normalize_display_text("二十四小時上漲三點一八趴")
        assert "11週" in normalize_display_text("終結連續十一週的淨流出")
        assert "第3次" in normalize_display_text("SEC 單週第三次釋出友善信號")
        assert "2026年12月20日" in normalize_display_text("二零二六年十二月二十號的幣圈報報")
        assert "T+2" in normalize_display_text("以前的T加二結算")
        assert "+0.18" in normalize_display_text("整體分數正零點一八")
        assert "-0.088" in normalize_display_text("NUPL轉負零點零八八")
        assert "12" in normalize_display_text("恐慌指數竟然只有十二")
        assert "29項" in normalize_display_text("二十九項新鮮指標")
        assert "200日" in normalize_display_text("離兩百日均線")
        assert "1.56%" in normalize_display_text("縮水一點五六趴")

    def test_preserves_natural_chinese_idioms(self) -> None:
        idiom_line = "冰火兩重天，一波拉升一舉突破，萬一第一時間一下子沒反應過來，一直一起老話一句！"
        out = normalize_display_text(idiom_line)
        for idiom in ("冰火兩重天", "一波", "一舉", "萬一", "第一時間", "一下子", "一直", "一起", "老話一句"):
            assert idiom in out, f"Idiom broken: {idiom} not in {out}"

    def test_preserves_semantic_ass_tags(self) -> None:
        raw = "BTC 衝破 <g>$47,000</g>！<r>$3.13 億</r>空單血洗"
        out = normalize_display_text(raw)
        assert "<g>$47,000</g>" in out
        assert "<r>$3.13億</r>" in out

    def test_dual_track_roundtrip(self) -> None:
        disp, tts = prepare_dual_track("比特幣報四萬七千零六十七美元，二十四小時上漲三點一八趴。")
        assert "$47,067" in disp
        assert "24小時" in disp
        assert "3.18%" in disp
        assert "四萬七千零六十七美元" in tts
        assert "二十四小時" in tts
        assert "百分之三點一八" in tts
        assert not re.search(r"\d", tts)


class TestVtuberSeatingAndNoWaveforms:
    def test_cat_left_dog_right_and_zero_waveforms_in_scenes_html(self) -> None:
        html = (REPO_ROOT / "video_engine_v2" / "scenes_v2.html").read_text(encoding="utf-8")
        assert "drawEQ" not in html, "Waveform/EQ bars must be completely removed"
        assert "ctx.rotate(tilt)" not in html, "Cardboard-cutout rotation tilt must be removed"
        m_cat = re.search(r"CAT_SEAT_X\s*=\s*(\d+)", html)
        m_dog = re.search(r"DOG_SEAT_X\s*=\s*(\d+)", html)
        assert m_cat and m_dog, "Explicit CAT_SEAT_X and DOG_SEAT_X constants required"
        cat_x, dog_x = int(m_cat.group(1)), int(m_dog.group(1))
        assert cat_x < 960, f"以太喵 must be seated LEFT (<960), got {cat_x}"
        assert dog_x > 960, f"比特汪 must be seated RIGHT (>960), got {dog_x}"
        assert cat_x < dog_x, f"貓左狗右 violated: cat_x={cat_x}, dog_x={dog_x}"

    def test_five_poses_per_host_exist(self) -> None:
        pose_dir = REPO_ROOT / "assets" / "vtuber_v2" / "poses"
        for who in ("cat", "dog"):
            for pose in ("listen_calm", "explain_open", "point_emphasis", "shrug_roast", "react_surprise"):
                p = pose_dir / f"{who}_{pose}.png"
                assert p.exists() and p.stat().st_size > 10_000, f"Missing pose sprite: {p}"


class TestSubtitleTtsNumericalParity:
    """Regression: subtitle numbers must match the spoken numbers (e.g. '5%' must never become '50%')."""

    def test_five_percent_never_becomes_fifty(self) -> None:
        assert normalize_display_text("哈哈你看看，狗狗幣反彈將近五趴領漲主流幣") == "哈哈你看看，狗狗幣反彈將近5%領漲主流幣"
        assert normalize_display_text("將近5%") == "將近5%"
        assert build_tts_text("將近5%") == "將近百分之五"
        assert build_tts_text(normalize_display_text("5趴")) == "百分之五"
        assert "五十" not in build_tts_text("將近5%")

    def test_arabic_amount_plus_chinese_scale_not_corrupted_to_zero(self) -> None:
        assert normalize_display_text("Q4 至今 BTC ETF 累計失血 <r>-$84.26 億美元</r>") == "Q4 至今 BTC ETF 累計失血 <r>-$84.26億</r>"
        assert normalize_display_text("Bullish 砸 <y>$42 億美元</y>收購 Equiniti") == "Bullish 砸 <y>$42億</y>收購 Equiniti"
        assert "$0<" not in normalize_display_text("<y>$42 億美元</y>")

    def test_tts_reads_years_quarters_and_tplus_next_to_chinese(self) -> None:
        assert build_tts_text("歡迎回到2026年12月20日的幣圈報報") == "歡迎回到二零二六年十二月二十日的幣圈報報"
        assert build_tts_text("預計2027年1月6日完成交割") == "預計二零二七年一月六日完成交割"
        assert build_tts_text("以前的 T+2結算") == "以前的 T加二結算"
        assert build_tts_text("整個Q4截至12月18日") == "整個第四季截至十二月十八日"

    def test_episode_subtitle_numbers_match_spoken_numbers(self) -> None:
        import json
        from video_engine_v2.subtitles import split_beat_into_cues  # noqa: F401
        ep = json.loads((REPO_ROOT / "episodes" / "2026-12-20" / "episode_20261220.json").read_text(encoding="utf-8"))
        assert "$0<" not in json.dumps(ep, ensure_ascii=False)
        pct = re.compile(r"(\d+(?:\.\d+)?)%")
        for b in ep["beats"]:
            spoken = build_tts_text(normalize_display_text(b["text"]))
            assert not re.search(r"\d", spoken), f"{b['id']} raw digit in TTS: {spoken}"
            sub = re.sub(r"</?[rgcy]>", "", b.get("sub", ""))
            for v in pct.findall(sub):
                # every % figure in a custom subtitle must be spoken as 百分之<same number> somewhere in the beat,
                # or be a rounded form of a spoken figure (e.g. 4.89% -> 近5%)
                said = decimal_cn(v)
                if f"百分之{said}" in spoken:
                    continue
                assert v == "5" and "百分之四點八九" in spoken, f"{b['id']} subtitle {v}% not matched by TTS: {spoken}"


def decimal_cn(v: str) -> str:
    from video_engine_v2.text_tracks import decimal_str_to_mandarin
    return decimal_str_to_mandarin(v)


class TestPoseAlignmentZeroDrift:
    def test_all_poses_head_aligned_to_reference(self) -> None:
        import numpy as np
        from PIL import Image
        d = REPO_ROOT / "assets" / "vtuber_v2" / "poses"

        def comp(p):
            a = np.asarray(Image.open(p).convert("RGBA"), dtype=np.float32)
            al = a[:, :, 3:4] / 255.0
            return a[:, :, :3] * al + 18.0 * (1 - al)

        for who, box in (("cat", (40, 330, 150, 640)), ("dog", (40, 340, 150, 650))):
            ref = comp(d / f"{who}_listen_calm.png")
            y0, y1, x0, x1 = box
            for pose in ("explain_open", "point_emphasis", "shrug_roast", "react_surprise"):
                mov = comp(d / f"{who}_{pose}.png")
                best = (1e18, 0, 0)
                for dy in range(-6, 7):
                    for dx in range(-6, 7):
                        v = float(np.abs(ref[y0:y1, x0:x1] - mov[y0 + dy:y1 + dy, x0 + dx:x1 + dx]).mean())
                        if v < best[0]:
                            best = (v, dy, dx)
                assert (best[1], best[2]) == (0, 0), f"{who}_{pose} drifts by dy={best[1]} dx={best[2]}"

    def test_no_pose_crossfade_ghosting_and_integer_anchor(self) -> None:
        html = (REPO_ROOT / "video_engine_v2" / "scenes_v2.html").read_text(encoding="utf-8")
        assert "pick.blend < 1.0" not in html
        assert "ctx.translate(Math.round(cx), Math.round(cy));" in html

    def test_bare_chinese_unit_not_corrupted_to_zero(self) -> None:
        assert normalize_display_text("S&P 500 百年年化 10.4%") == "S&P 500 百年年化 10.4%"
        assert normalize_display_text("S&P 500 10年年化 10.4%") == "S&P 500 10年年化 10.4%"
