"""Daily 第七輪：章節邊界＋宣稱一致（run 49162120923 驗收項目 7、根因 3）。

第六輪 render：23 章、首章 00:00、已內嵌 mp4 且與 bundle 一致，但
8/28 張投影片（皆「（續）」頁）缺章節邊界，說明欄卻宣稱「依28張圖卡
時間對齊」——宣稱與實際不符。

做法（選項 2）：不為每張圖卡硬建邊界。缺邊界的續頁是因為前一卡持有
未滿 10 秒（本輪圖卡持有 8.53–29.77 秒）；硬建邊界會讓前一章短於
YouTube 章節最短 10 秒，整組章節不建立。改為說明欄宣稱實際章數與
併章規則；同時移除 15 秒處只有約 4.5 秒的「本集主題導讀」章（首卡
約 19.56 秒上屏），它本身就違反最短 10 秒。bundle／mp4 內嵌／說明欄
三處由 build_daily_chapters 單一來源生成，逐條一致。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round7_chapters.py -q
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build_and_upload  # noqa: E402
from media.main_renderer import (  # noqa: E402
    build_daily_description,
    select_daily_chapter_indexes,
)

_LINE = re.compile(r"^(\d{2}):(\d{2})\s+(.+)$")


def _parse_lines(chapter_lines):
    parsed = []
    for line in chapter_lines.splitlines():
        match = _LINE.match(line)
        assert match, f"bad chapter line: {line!r}"
        parsed.append((int(match.group(1)) * 60 + int(match.group(2)),
                       match.group(3)))
    return parsed


def _description(slide_count, chapter_lines):
    return build_daily_description(
        today_str="2026年12月14日",
        slide_count=slide_count,
        chapter_lines=chapter_lines,
        price_value=47995.0,
        pct_value=0.39,
        fng_num=7,
    )


def _round6_equivalent():
    """28 張圖卡、8 張（續）頁的等價案例（第六輪形狀）。

    20 張主題卡，其中 8 張持有只有 8.53 秒、其後接（續）頁：續頁起點
    與前一章間隔 8.53 秒 <10，不建邊界（第六輪 8/28 缺邊界的形狀）。
    其餘圖卡持有 18–20 秒。首卡 19.56 秒（片頭 15＋銜接 4.5＋錨點）。
    """
    titles = []
    starts = {}
    cursor = 19.56
    continuation_numbers = []
    for topic in range(1, 21):
        titles.append(f"主題{topic}：市場重點{topic}")
        starts[len(titles)] = cursor
        if topic % 2 == 0 and topic <= 16:
            cursor += 8.53
            titles.append(f"主題{topic}：市場重點{topic}（續）")
            starts[len(titles)] = cursor
            continuation_numbers.append(len(titles))
            cursor += 18.0
        else:
            cursor += 20.0
    outro_start = cursor + 2.5
    return {
        "titles": titles,
        "starts": starts,
        "continuations": continuation_numbers,
        "outro_start": outro_start,
        "duration": outro_start + 12.0,
    }


def _build(fixture):
    from media.main_renderer import build_daily_chapters

    return build_daily_chapters(
        fixture["starts"],
        fixture["titles"],
        len(fixture["titles"]),
        has_intro_video=True,
        intro_animation_duration=15.0,
        outro_start_seconds=fixture["outro_start"],
        video_duration_seconds=fixture["duration"],
    )


# ── 1. 宣稱與實際一致（舊程式在此失敗：宣稱依28張對齊） ─────────────

def test_description_claim_matches_actual_chapter_count_not_slide_count():
    """28 張圖卡、實際 23 章（第六輪原形狀，含導讀章）時，說明欄必須
    宣稱實際章數，不得宣稱依 28 張圖卡對齊。"""
    fixture = _round6_equivalent()
    assert len(fixture["titles"]) == 28
    assert len(fixture["continuations"]) == 8
    indexes = select_daily_chapter_indexes(
        fixture["starts"], fixture["titles"], 28,
        has_intro_video=True, intro_animation_duration=15.0,
    )
    assert len(indexes) == 20
    # 第六輪原組裝：片頭＋導讀＋20 張圖卡章＋片尾＝23 章。
    entries = [(0.0, "主題動畫片頭"), (15.0, "本集主題導讀")]
    entries += [(fixture["starts"][n], fixture["titles"][n - 1])
                for n in indexes]
    entries.append((fixture["outro_start"], "片尾互動與推薦影片"))
    assert len(entries) == 23
    chapter_lines = "\n".join(
        f"{int(round(s)) // 60:02d}:{int(round(s)) % 60:02d} {t}"
        for s, t in entries
    )
    desc = _description(28, chapter_lines)
    assert "依28張圖卡時間對齊" not in desc
    assert "共23章" in desc
    assert "未滿10秒" in desc and "併入前一章" in desc
    assert chapter_lines in desc


# ── 2. 28 張含 8 續頁：邊界、首章、每章 ≥10 秒、宣稱 ───────────────

def test_28_slides_8_continuations_boundaries_and_claim():
    fixture = _round6_equivalent()
    entries, chapter_lines = _build(fixture)
    parsed = _parse_lines(chapter_lines)

    # 首章 00:00；導讀章（約 4.5 秒）已併入首章，不再製造短章。
    assert entries[0] == (0.0, "主題動畫片頭")
    assert parsed[0][0] == 0
    assert "本集主題導讀" not in chapter_lines

    # 20 張主題卡建邊界、8 張續頁併入前一章；加片頭與片尾共 22 章。
    slide_titles_in_chapters = [title for _, title in entries[1:-1]]
    assert len(entries) == 22
    assert len(slide_titles_in_chapters) == 20
    assert not any(title.endswith("（續）")
                   for title in slide_titles_in_chapters)
    for number in fixture["continuations"]:
        assert fixture["titles"][number - 1] not in slide_titles_in_chapters

    # 每章至少 10 秒（YouTube 規則，含最後一章到片尾）。
    starts = [start for start, _ in entries]
    for prev, cur in zip(starts, starts[1:]):
        assert round(cur) - round(prev) >= 10, f"chapter <10s: {prev}->{cur}"
    assert fixture["duration"] - starts[-1] >= 10

    # entries 與 chapter_lines 逐條對應（同一來源）。
    assert parsed == [(int(round(s)), t) for s, t in entries]

    # 說明欄宣稱實際章數 22，不宣稱依 28 張對齊；價格／DCA 不退化。
    desc = _description(28, chapter_lines)
    assert "共22章" in desc
    assert "依28張" not in desc
    assert chapter_lines in desc
    assert "BTC 現價：$47,995（24H +0.39%）" in desc
    for word in ("DCA", "定投", "帳本"):
        assert word not in desc


def test_every_slide_gets_boundary_when_holds_allow():
    """持有都 ≥10 秒時每張圖卡（含續頁）都建邊界——不建邊界只是
    10 秒規則的結果，不是續頁一律不建。"""
    from media.main_renderer import build_daily_chapters

    titles = ["主題A", "主題A（續）", "主題B", "主題B（續）"]
    starts = {1: 19.56, 2: 40.0, 3: 60.0, 4: 80.0}
    entries, chapter_lines = build_daily_chapters(
        starts, titles, 4,
        has_intro_video=True, intro_animation_duration=15.0,
        outro_start_seconds=102.5, video_duration_seconds=114.5,
    )
    assert [t for _, t in entries] == [
        "主題動畫片頭", "主題A", "主題A（續）", "主題B", "主題B（續）",
        "片尾互動與推薦影片",
    ]
    assert "共6章" in _description(4, chapter_lines)


def test_no_intro_first_chapter_0000_and_short_outro_merged():
    """無片頭時首章仍 00:00（第 1 張圖卡）；片尾與前一章間隔未滿
    10 秒時不建片尾章，不製造不合格章節。"""
    from media.main_renderer import build_daily_chapters

    titles = ["開場主題", "第二主題", "結尾主題"]
    starts = {1: 0.0, 2: 30.0, 3: 60.0}
    entries, chapter_lines = build_daily_chapters(
        starts, titles, 3,
        has_intro_video=False, intro_animation_duration=15.0,
        outro_start_seconds=66.0, video_duration_seconds=78.0,
    )
    assert entries[0] == (0.0, "開場主題")
    assert _parse_lines(chapter_lines)[0][0] == 0
    assert "片尾互動與推薦影片" not in chapter_lines
    starts_list = [s for s, _ in entries]
    for prev, cur in zip(starts_list, starts_list[1:]):
        assert round(cur) - round(prev) >= 10


# ── 3. bundle／說明欄／entries 三處逐條一致 ─────────────────────────

def test_bundle_description_and_entries_agree_line_by_line(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fixture = _round6_equivalent()
    entries, chapter_lines = _build(fixture)
    desc = _description(28, chapter_lines)
    bundle = build_and_upload.build_daily_publish_bundle(
        main_render={
            "video_title": "槓桿洗掉一百億美元｜幣看深潛",
            "v_desc": desc,
            "chapter_lines": chapter_lines,
            "output_path": "output.mp4",
            "thumb_path": "thumb.jpg",
        },
        short_video_path=None,
        yt_title="槓桿洗掉一百億美元｜幣看深潛",
        yt_description=desc,
        short_title="槓桿洗掉一百億美元 #Shorts",
        first_comment="test",
        main_video_id="PREVIEW_NO_UPLOAD",
        today_str="2026年12月14日",
        broll_credits="",
    )
    # bundle 章節 == 說明欄章節行 == entries 逐條（時間取整秒＋標題）。
    assert bundle["chapters"] == chapter_lines.splitlines()
    assert bundle["chapters"][0].startswith("00:00")
    for line in bundle["chapters"]:
        assert line in desc
    assert _parse_lines("\n".join(bundle["chapters"])) == [
        (int(round(s)), t) for s, t in entries
    ]
    on_disk = json.loads(
        (tmp_path / "publish_bundle.json").read_text(encoding="utf-8"))
    assert on_disk["chapters"] == bundle["chapters"]


# ── 4. mp4 內嵌章節與 entries／chapter_lines 逐條一致 ───────────────

@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                    reason="ffmpeg/ffprobe not available")
def test_embedded_mp4_chapters_match_entries_and_lines(tmp_path):
    from media.audio import embed_chapters_into_mp4
    from media.main_renderer import build_daily_chapters

    titles = ["比特幣站回47,995美元", "恐懼貪婪指數7", "今日結論"]
    starts = {1: 19.56, 2: 40.0, 3: 60.0}
    entries, chapter_lines = build_daily_chapters(
        starts, titles, 3,
        has_intro_video=True, intro_animation_duration=15.0,
        outro_start_seconds=82.5, video_duration_seconds=94.5,
    )
    video = tmp_path / "chapters.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi",
         "-i", "color=c=black:s=64x64:r=1:d=95",
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
         "-t", "95", "-c:v", "mpeg4", "-c:a", "aac", str(video)],
        check=True, capture_output=True, text=True, timeout=120,
    )
    result = embed_chapters_into_mp4(str(video), entries)
    assert result == {"status": "ok", "chapter_count": len(entries)}
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_chapters", "-of", "json",
         str(video)],
        check=True, capture_output=True, text=True, timeout=60,
    )
    embedded = json.loads(probe.stdout)["chapters"]
    assert [(round(float(c["start_time"])), c["tags"]["title"])
            for c in embedded] == _parse_lines(chapter_lines)
    assert float(embedded[0]["start_time"]) == 0.0


# ── 5. 章節標題不得含內部名稱 ───────────────────────────────────────

def test_chapter_titles_have_no_internal_names():
    from media.main_renderer import build_daily_chapters, public_chapter_title

    assert public_chapter_title("Mini Story：比特幣小故事") == "幣圈小故事：比特幣小故事"
    assert public_chapter_title("MINI_STORY 段落") == "幣圈小故事 段落"
    assert public_chapter_title("SLIDE_3 市場重點") == "市場重點"
    assert public_chapter_title("段落 3：市場重點") == "市場重點"
    assert public_chapter_title("") == "本集重點"

    titles = ["Mini Story：比特幣小故事", "Book Deep Dive 導讀", "今日結論"]
    starts = {1: 19.56, 2: 45.0, 3: 70.0}
    entries, chapter_lines = build_daily_chapters(
        starts, titles, 3,
        has_intro_video=True, intro_animation_duration=15.0,
        outro_start_seconds=92.5, video_duration_seconds=104.5,
    )
    desc = _description(3, chapter_lines)
    for internal in ("Mini Story", "mini_story", "MINI_STORY",
                     "Book Deep Dive", "SLIDE_"):
        assert internal not in chapter_lines
        assert internal not in desc
        assert all(internal not in title for _, title in entries)
    assert "幣圈小故事：比特幣小故事" in chapter_lines
