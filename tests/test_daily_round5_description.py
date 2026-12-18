"""Daily 修正第五輪：說明欄／詮釋資料（run 49108840641 驗收項目 8、9、10
相關部分＋根因第 4、8 點）。

驗收證據（run 49108840641，publish_bundle.json＋VERDICT.md）：
- 說明欄數據塊寫 BTC $47,641、ETH $1,469（+0.26%），與口播／標題／
  Hook／縮圖／首評論的 $47,795／$1,463（+1.84%）矛盾；$47,641 出自
  研究檔且自承「來源未提供」；ETH／均線／RSI 數字在整個 artifact 內
  無來源。
- 說明欄仍有「紀律DCA」＋#DCA（首評論第四輪已修乾淨，說明欄沒修）。
- youtube_metadata.txt 只含 4,701／17,422 字元（27%），在署名條目
  中間斷掉，無章節／數據／hashtag。
- 2 個章節缺卡開頭：92.352s「恐懼貪婪指數7」、166.56s「錢週一到週
  三進」無章節邊界，內容包在前一張卡的（續）章節裡。
- 口播字數差 39 字：pipeline 稱 3,438 字、驗收自算 3,477 字。
- layout audit 文字層面出現殘缺字幕 "Hylo對同 1"（slide 21
  media_caption）。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round5_description.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build_and_upload  # noqa: E402
import presentation  # noqa: E402
import youtube_uploader  # noqa: E402
from daily_learner import _plain_length  # noqa: E402
from media.main_renderer import (  # noqa: E402
    _final_spoken_chars,
    build_daily_description,
    script_market_numbers,
    select_daily_chapter_indexes,
)
from media.timeline import extract_dialogues_and_slide_anchors  # noqa: E402
from scripts.brief import _spoken_chars as brief_spoken_chars  # noqa: E402
from scripts.content_integrity import (  # noqa: E402
    dialogue_char_count,
    spoken_char_count,
)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# run 49108840641 同一集的劇本數字（口播）：現價 47,795、+2.82%、恐貪 7。
SCRIPT_TITLE = "比特幣ETF終結六週流出！47,795美元反彈，Ledger漏洞快搬幣｜幣看深潛"
CHAPTER_LINES = "\n".join([
    "00:00 主題動畫片頭",
    "00:15 本集主題導讀",
    "00:20 比特幣站回47,795美元",
    "01:32 恐懼貪婪指數7：極度恐懼",
    "02:11 比特幣ETF終結六週流出",
    "02:46 錢週一到週三進、週四週五出",
])


def _make_sdata():
    return {
        "yt_title": SCRIPT_TITLE,
        "full_script": (
            "比特幣站回47,795美元，24小時漲2.82%，一週漲了大約13.6%。"
            "恐懼貪婪指數今天只有7，都是極度恐懼。"
            "以太幣現價1,463美元，24小時漲1.84%。"
        ),
        "visual_slides": [{"title": "比特幣站回47,795美元", "body": "比特幣站回47,795美元。"}],
    }


def _make_desc(**kwargs):
    params = {
        "today_str": "2026年12月13日",
        "slide_count": 14,
        "chapter_lines": CHAPTER_LINES,
        "price_value": 47795.0,
        "pct_value": 2.82,
        "fng_num": 7,
    }
    params.update(kwargs)
    return build_daily_description(**params)


# ── 1. 說明欄數據塊與口播同一數字源 ───────────────────────────────

def test_script_market_numbers_returns_script_numbers():
    """單一數字源：劇本數字 47,795／+2.82%／7，不受渲染時 mdata 影響。"""
    price, pct, fng = script_market_numbers(
        _make_sdata(), {"cur_p": 47641, "btc_pct": 0.26, "fng_num": 42}
    )
    assert price == 47795.0
    assert pct == 2.82
    assert fng == 7


def test_description_data_block_uses_script_numbers_only():
    """說明欄數據塊只寫劇本數字；渲染時數字（47,641／1,469／均線／RSI）
    一個字都不能出現；ETH 數據塊直接刪除（劇本沒有 ETH 價格）。"""
    desc = _make_desc()
    assert "BTC 現價：$47,795（24H +2.82%）" in desc
    assert "恐懼貪婪指數 7" in desc
    assert "📊 本集數據（與口播一致）：" in desc
    for stale in (
        "47,641", "1,469", "73,134", "69,762", "87,047", "68,604",
        "32.26", "35.87", "2,203", "2,058", "+0.26%",
        "BTC 核心數據", "ETH 核心數據", "ETH 即時價格",
        "日線均線", "週線均線", "14日 RSI",
    ):
        assert stale not in desc, f"stale render-time number leaked: {stale!r}"
    assert "00:00 主題動畫片頭" in desc
    assert "01:32 恐懼貪婪指數7：極度恐懼" in desc


def test_description_data_block_without_pct_or_fng():
    """劇本缺漲跌／恐貪時只寫現價，不拿渲染時數字湊。"""
    desc = _make_desc(pct_value=None, fng_num=None)
    assert "BTC 現價：$47,795" in desc
    assert "24H" not in desc
    # 數據行不得寫恐貪（章節標題裡的「恐懼貪婪指數7」是另一回事）。
    assert "恐懼貪婪指數 7" not in desc
    assert "📊 本集數據（與口播一致）：\nBTC 現價：$47,795\n\n" in desc


# ── 2. 說明欄 DCA 清除 ────────────────────────────────────────────

def test_description_has_no_dca_anywhere():
    """說明欄全文不得出現 DCA／定投／定期定額／帳本／紀律DCA／#DCA。"""
    desc = _make_desc()
    for word in ("DCA", "定投", "定期定額", "帳本", "紀律DCA", "#DCA"):
        assert word not in desc, f"DCA wording leaked: {word!r}"
    assert "#比特幣 #加密貨幣 #區塊鏈 #BTC #ETH #SOL" in desc


def test_publish_bundle_tags_have_no_dca():
    """發佈標籤同樣不得出現 DCA（說明欄模板與 hashtag 生成路徑全檢）。"""
    bundle = build_and_upload.build_daily_publish_bundle(
        main_render={
            "video_title": SCRIPT_TITLE,
            "v_desc": "test",
            "chapter_lines": CHAPTER_LINES,
            "output_path": "output.mp4",
            "thumb_path": "thumb.jpg",
        },
        short_video_path=None,
        yt_title=SCRIPT_TITLE,
        yt_description="test",
        short_title="比特幣ETF終結六週流出 #Shorts",
        first_comment="test",
        main_video_id="PREVIEW_NO_UPLOAD",
        today_str="2026年12月13日",
        broll_credits="",
    )
    assert not any("DCA" in tag for tag in bundle["tags"])
    assert "DCA" not in bundle["main_description"]
    assert "DCA" not in bundle["short_description"]


# ── 3. youtube_metadata.txt 截斷修復＋完整性驗證 ────────────────

@pytest.fixture
def isolated_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _long_description():
    """模擬 run 49108840641 的 17,422 字說明欄：重點＋章節＋數據＋
    hashtag 在前，約 16,000 字的 B-roll 署名在後（舊順序相反）。"""
    credits = "\n\n動態影像素材來源與授權\n" + "\n".join(
        f"- bitcoin, wallpaper 4k, cool backgrounds, digital asset {n}｜"
        "Pixabay contributor｜https://pixabay.com/videos/id-44637/｜"
        "授權：https://pixabay.com/service/license/"
        for n in range(120)
    ) + "\nPixabay 原則上不強制署名，此處列出來源供觀眾查核。\n"
    v_desc = (
        "歡迎收聽【幣看深潛｜每日晨報】！\n\n"
        "本集簡報章節：\n" + CHAPTER_LINES + "\n\n"
        "本集數據（與口播一致）：\nBTC 現價：$47,795（24H +2.82%） • 恐懼貪婪指數 7\n\n"
        "免責聲明：\n本內容不構成投資建議。\n\n"
        "#比特幣 #加密貨幣 #區塊鏈 #BTC #ETH #SOL #技術分析 #均線 #RSI #恐慌指數 #幣看深潛\n\n"
        "背景音樂：Wallpaper — Kevin MacLeod（incompetech.com），CC BY 4.0"
    )
    return "【幣看深潛｜報導與研究整理】本內容為教育與研究整理。\n\n" + v_desc + credits


def test_write_metadata_keeps_full_description(isolated_cwd):
    """youtube_metadata.txt 必須寫入完整說明欄（舊版只剩 27%，在署名
    條目中間斷掉，無章節／數據／hashtag）。"""
    description = _long_description()
    assert len(description) > 17000, len(description)
    youtube_uploader._write_metadata("主片", SCRIPT_TITLE, description, "w")
    written = (isolated_cwd / "youtube_metadata.txt").read_text(encoding="utf-8")
    assert description in written
    assert written.strip().endswith("Pixabay 原則上不強制署名，此處列出來源供觀眾查核。")
    for marker in (
        "00:00 主題動畫片頭", "01:32 恐懼貪婪指數7：極度恐懼",
        "BTC 現價：$47,795（24H +2.82%）", "恐懼貪婪指數 7",
        "#比特幣", "#幣看深潛", "動態影像素材來源與授權",
        "背景音樂：Wallpaper",
    ):
        assert marker in written, f"missing from metadata file: {marker!r}"


def test_safe_description_limits_characters_not_bytes():
    """上傳 payload 上限是 5000 字元（YouTube 實際限制），不是 5000 位元組：
    舊版位元組截斷讓中文說明欄約 1,600 字就被切斷。"""
    assert len(youtube_uploader._safe_description("幣" * 6000)) == 5000
    assert youtube_uploader._safe_description("幣" * 2000) == "幣" * 2000
    assert "\x00" not in youtube_uploader._safe_description("BTC\x00分析")


def test_assemble_daily_description_puts_essentials_before_credits():
    """說明欄組裝：章節／數據／hashtag 在前、署名在後；即使上傳端截斷
    到 5000 字，要點仍在截斷範圍內。"""
    description = build_and_upload.assemble_daily_description(
        highlights_block="比特幣ETF終結六週流出",
        broll_credits="\n\n動態影像素材來源與授權\n" + ("- 素材授權行\n" * 2000),
        v_desc=_make_desc(),
    )
    assert description.index("本集簡報章節") < description.index("動態影像")
    assert description.index("本集數據") < description.index("動態影像")
    assert description.index("#比特幣") < description.index("動態影像")
    truncated = youtube_uploader._safe_description(description)
    assert len(truncated) == 5000
    for marker in ("00:00 主題動畫片頭", "BTC 現價：$47,795", "#比特幣", "#幣看深潛"):
        assert marker in truncated, f"essentials lost to truncation: {marker!r}"


# ── 4. 章節邊界對齊卡開頭 ────────────────────────────────────────

# run 49108840641 的 29 張投影片（起點＋標題）：起點由
# daily_slide_layout_audit.jsonl 各頁 duration 累加（首頁 19.56s＝片頭
# 15s＋過場 4.5s＋錨點偏移）；92.352s／166.56s 兩處起點與 VERDICT 一致。
RUN_SLIDES = [
    (19.56, "比特幣站回47,795美元"),
    (49, "比特幣站回47,795美元（續）"),
    (59, "週五跌破46,000美元又收回"),
    (83, "週五跌破46,000美元又收回（續）"),
    (92.352, "恐懼貪婪指數7：極度恐懼"),
    (121, "恐懼貪婪指數7：極度恐懼（續）"),
    (131, "比特幣ETF終結六週流出"),
    (158, "比特幣ETF終結六週流出（續）"),
    (166.56, "錢週一到週三進、週四週五出"),
    (195, "錢週一到週三進、週四週五出（續）"),
    (210, "以太幣ETF連11週流出"),
    (240, "以太幣ETF連11週流出（續）"),
    (261, "XRP、SOL、ZEC的ETF也失血"),
    (290, "XRP、SOL、ZEC的ETF也失血（續）"),
    (311, "Ledger漏洞：舊版App恐洩私鑰"),
    (339, "Ledger漏洞：舊版App恐洩私鑰（續）"),
    (359, "中招了怎麼辦：更新再搬幣"),
    (386, "中招了怎麼辦：更新再搬幣（續）"),
    (406, "Hylo十二秒被搬走520萬美元"),
    (435, "Hylo十二秒被搬走520萬美元（續）"),
    (462, "七月審計早就警告過"),
    (491, "七月審計早就警告過（續）"),
    (510, "量子陰影與三萬美元預言"),
    (540, "量子陰影與三萬美元預言（續）"),
    (558, "AI貨幣、DeFi信任與監管動作"),
    (587, "AI貨幣、DeFi信任與監管動作（續）"),
    (600, "今日結論：錢回來了，怕還在"),
    (630, "今日結論：錢回來了，怕還在（續）"),
    (653, "今日結論：錢回來了，怕還在（續）"),
]


def _run_chapter_indexes():
    starts = {n + 1: start for n, (start, _) in enumerate(RUN_SLIDES)}
    titles = [title for _, title in RUN_SLIDES]
    return select_daily_chapter_indexes(
        starts, titles, len(RUN_SLIDES),
        has_intro_video=True, intro_animation_duration=15.0,
    )


def test_chapter_boundaries_align_to_new_card_starts():
    """92.352s 恐懼貪婪指數7、166.56s 錢週一到週三進必須有章節邊界；
    被取代的是前一張（續）頁，不是新卡。"""
    indexes = _run_chapter_indexes()
    assert 5 in indexes, "92.352s 恐懼貪婪指數7 缺章節邊界"
    assert 9 in indexes, "166.56s 錢週一到週三進 缺章節邊界"
    assert 4 not in indexes, "短（續）頁應併回前一章，不佔章節"
    assert 8 not in indexes, "短（續）頁應併回前一章，不佔章節"
    assert len(indexes) == 27
    starts = {n + 1: start for n, (start, _) in enumerate(RUN_SLIDES)}
    chapter_starts = [starts[n] for n in indexes]
    for prev, cur in zip(chapter_starts, chapter_starts[1:]):
        assert round(cur) - round(prev) >= 10, f"chapter gap <10s: {prev} -> {cur}"


def test_chapter_selection_general_rule_not_hardcoded():
    """一般性規則（非 hardcode 兩處）：新主題卡在（續）頁後 9 秒出現時，
    （續）頁讓位；新主題卡在新主題卡後 9 秒出現時，維持原狀。"""
    starts = {1: 19.5, 2: 40.0, 3: 49.0, 4: 58.0}
    indexes = select_daily_chapter_indexes(
        starts, ["A", "A（續）", "B", "B（續）"], 4,
        has_intro_video=True, intro_animation_duration=15.0,
    )
    assert indexes == [1, 3]
    starts = {1: 19.5, 2: 40.0, 3: 48.0}
    indexes = select_daily_chapter_indexes(
        starts, ["A", "B", "C"], 3,
        has_intro_video=True, intro_animation_duration=15.0,
    )
    assert indexes == [1, 2]


# ── 5. 口播字數統一計數 ───────────────────────────────────────────

def _load_run_script():
    with open(os.path.join(REPO_ROOT, "cache_last_script.json"), encoding="utf-8") as handle:
        return json.load(handle)["full_script"]


def _final_dialogues(full_script):
    """劇本對話＋渲染器結尾致意句（media/main_renderer.py 原樣邏輯）。"""
    dialogues, _ = extract_dialogues_and_slide_anchors(full_script, 14)
    final_role, final_text = dialogues[-1]
    closing = "今天的《幣看深潛》就到這裡，感謝你的收看與陪伴！"
    dialogues = list(dialogues)
    dialogues[-1] = (final_role, str(final_text).rstrip("。！？!? ") + "。" + closing)
    farewell_role = "男" if final_role in ("女", "F") else "女"
    dialogues.append((farewell_role, "我們下次見！"))
    return dialogues


def test_word_count_39_char_gap_decomposed():
    """39 字差的來源（run 49108840641：pipeline 3,438 vs 驗收 3,477）：
    30 字＝渲染器在劇本外補的結尾致意句（劇本計數看不到）；9 字＝
    段落內空白（驗收 raw len 計入，spoken_char_count 不計）。"""
    # cache 每集更新，字數改為不變量斷言（舊版硬編碼 run 49108840641
    # 的 3438/3468/3477，cache 換集即誤報）：三種計數必須一致，
    # 結尾致意句固定 +30 字，raw len 與口播計數差＝段落內空白數。
    full_script = _load_run_script()
    base = spoken_char_count(full_script)
    assert base > 0
    assert brief_spoken_chars(full_script) == base
    assert _plain_length(full_script) == base
    dialogues, _ = extract_dialogues_and_slide_anchors(full_script, 14)
    assert dialogue_char_count(dialogues) == base
    final = _final_dialogues(full_script)
    assert len(final) == len(dialogues) + 1
    assert dialogue_char_count(final) == base + 30
    assert _final_spoken_chars(final) == base + 30
    raw_len = sum(len(text) for _, text in final)
    assert raw_len >= dialogue_char_count(final)
    assert raw_len - dialogue_char_count(final) == sum(
        len(text) - spoken_char_count(text) for _, text in final
    )
    assert dialogue_char_count(final) - dialogue_char_count(dialogues) == 30
    assert spoken_char_count("今天的《幣看深潛》就到這裡，感謝你的收看與陪伴！") == 24
    assert spoken_char_count("我們下次見！") == 6


# ── 6. "Hylo對同 1" 殘缺 caption ─────────────────────────────────

HYLO_SCRIPT = (
    "[SLIDE_1]\n"
    "男：另一件安全大事在Solana上。DeFi協議Hylo上週五被駭，駭客12秒搬走520萬美元，"
    "協議總共損失大約986萬美元的hyUSD穩定幣。\n"
    "女：手法是閃電貸：駭客借了大約32萬2千枚SOL，價值約1,800萬美元，先捐2萬5千枚SOL進質押池，"
    "讓即時匯率從1.09跳到1.23，製造出大約13%的價差。\n"
    "男：Hylo對同一個hyloSOL用了兩種匯率：一個即時更新，一個每兩天才更新一次。"
    "駭客就在這個縫隙裡來回套利，11筆交易、12秒收工，還在鏈上留言gg no re，意思就是打完了，不用再來一次。\n"
    "女：結果hyUSD脫鉤到0.72美元，質押版的eHYUSD跌到0.34美元左右，跌了78%。協議現在還暫停著。"
)


def test_condense_slide_line_keeps_hylo_word_whole():
    """殘缺 caption 根因：sanitize 把「一個」轉成「1個」，condense 把裸
    「1」當核心數字，產出「Hylo對同 1」。裸整數不得當核心數字。"""
    assert presentation.condense_slide_line("Hylo對同一個hyloSOL用了兩種匯率") == (
        "Hylo對同1個hyloSOL用了兩種匯率"
    )
    condensed = presentation.condense_slide_line(
        "Hylo對同一個hyloSOL用了兩種匯率：一個即時更新，一個每兩天才更新一次"
    )
    assert condensed.startswith("Hylo對同1個hyloSOL用了兩種匯率")
    assert "Hylo對同 1" not in condensed


def test_condense_slide_line_does_not_return_bare_number():
    """「11筆交易、12秒收工…」舊版濃縮成孤零零一個「11」。"""
    assert presentation.condense_slide_line(
        "11筆交易、12秒收工，還在鏈上留言gg no re"
    ) == "11筆交易、12秒收工"


def test_condense_slide_line_still_keeps_real_metrics():
    """真指標仍要濃縮成「短詞＋核心數字」，不得退化。"""
    condensed = presentation.condense_slide_line("比特幣站回47,795美元，24小時漲2.82%")
    assert "47,795美元" in condensed
    assert "比特幣站回" in condensed
    assert presentation.condense_slide_line("上週淨流入5.709億美元") == "上週淨流入5.709億美元"
    assert presentation.condense_slide_line("駭客12秒搬走520萬美元") == "駭客12秒搬走520萬美元"


def test_condensed_line_is_intact_catches_dangling_digit():
    """詞完整性檢查網要能抓到「Hylo對同 1」這類數字被空格切斷的殘字；
    完整數字 token 前的空格（「搬走 520萬美元」）不算斷詞。"""
    issues = presentation.condensed_line_is_intact(
        "Hylo對同 1", "Hylo對同1個hyloSOL用了兩種匯率"
    )
    assert issues, "expected the dangling-digit caption to be flagged"
    assert presentation.condensed_line_is_intact(
        "搬走 520萬美元", "搬走520萬美元，協議總共損失大約986萬美元"
    ) == []
    assert presentation.condensed_line_is_intact("Hylo的V2", "Hylo的V2版本即將上線") == []


def test_narration_fragment_pool_has_no_broken_hylo_caption():
    """真實呼叫路徑：口播片段池（拆頁／疊層 caption 的來源）不得含有
    殘缺 caption；Hylo 句必須完整。"""
    slides = [{"title": "Hylo12秒被搬走520萬美元（續）"}]
    presentation.fill_slide_bodies_from_narration(slides, HYLO_SCRIPT)
    fragments = [item["text"] for item in slides[0]["_narration_fragments"]]
    assert "Hylo對同 1" not in fragments
    assert "11" not in fragments
    assert "Hylo對同1個hyloSOL用了兩種匯率" in fragments
    assert "11筆交易" in fragments
    raws = {
        item["text"]: item["raw_text"]
        for item in slides[0]["_narration_fragments"]
    }
    for line in fragments:
        assert not presentation.condensed_line_is_intact(line, raws[line]), (
            f"broken caption in fragment pool: {line!r}"
        )
