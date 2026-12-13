"""Daily 修正第四輪第 9 項：測試模式 artifact 缺 publish_bundle.json。

對照 run 49093969374 的 VERDICT（6/14）：主片渲染成功、QA 閘門
（true peak）擋下後，流程在 require_publish_ready 中斷，根本走不到
步驟 5 尾巴的 write_publish_bundle，artifact 因此缺 publish_bundle.json，
上輪的「+0.90%／紀律定投」首評論模板無從驗收。

修復：標題／說明欄／首評論先在 QA 閘門前組好，測試模式在閘門前預寫
publish_bundle.json（只寫檔案，絕不上傳／發佈）；首評論改由
build_daily_first_comment 一次算好（劇本數字），直接上傳、bundle、
雲端一鍵發佈三路共用同一則，不再讓上傳路徑各自用渲染時 mdata 重算。

執行：PYTHONPATH=. /home/hatch/.venv-test/bin/pytest tests/test_daily_round4_bundle.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build_and_upload  # noqa: E402
from scripts.publish_preview_release import build_release_notes  # noqa: E402

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# run 49093969374 同一集的劇本數字（口播）：現價 47,795、+2.82%、恐貪 7。
CHAPTER_LINES = [
    "00:00 主題動畫片頭",
    "00:15 本集主題導讀",
    "00:45 比特幣ETF資金流向",
    "01:05 本週行情回顧",
    "01:30 ETF終結六週流出",
    "02:20 資金流入數據",
    "03:00 47,795美元反彈解析",
    "03:50 反彈能否延續",
    "04:10 恐懼貪婪指數7",
    "05:20 Ledger漏洞警示",
    "06:30 快搬幣自查清單",
    "07:10 硬體錢包操作",
    "07:40 以太幣ETF動態",
    "08:50 技術面均線與RSI",
    "09:40 六大主流幣總表",
    "10:30 市場風險提醒",
    "11:00 結論與展望",
]

SCRIPT_TITLE = "比特幣ETF終結六週流出！47,795美元反彈，Ledger漏洞快搬幣｜幣看深潛"

# 上輪出錯的渲染時重抓數字（與劇本矛盾）：現價 47,912、漲跌 +0.90%。
STALE_MDATA = {"cur_p": 47912, "btc_pct": 0.90, "fng_num": 42}


def _make_sdata(*, price_text=None, pct_text=None, fng_text=None):
    body = (
        (price_text if price_text is not None else "比特幣站回47,795美元")
        + (pct_text if pct_text is not None else "（+2.82%）")
        + "。"
    )
    full_script = body + (fng_text if fng_text is not None else "恐懼貪婪指數 7。")
    return {
        "yt_title": SCRIPT_TITLE,
        "yt_highlights": ["比特幣ETF終結六週流出", "47,795美元反彈"],
        "full_script": full_script,
        "visual_slides": [{"title": "比特幣ETF終結六週流出", "body": body}],
        "slide_news_details": [{"title": "比特幣ETF終結六週流出"}],
    }


def _make_main_render():
    return {
        "video_title": SCRIPT_TITLE,
        "v_desc": "\n".join(CHAPTER_LINES),
        "chapter_lines": "\n".join(CHAPTER_LINES),
        "output_path": "output.mp4",
        "thumb_path": "thumb.jpg",
    }


@pytest.fixture
def isolated_cwd(tmp_path, monkeypatch):
    """bundle 只寫 publish_bundle.json 到工作目錄：隔離 cwd，順便證明無其他副作用。"""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _write_bundle(tmp_path, *, main_video_id="PREVIEW_NO_UPLOAD", show_dca=False):
    sdata = _make_sdata()
    comment = build_and_upload.build_daily_first_comment(sdata, STALE_MDATA, show_dca)
    return build_and_upload.build_daily_publish_bundle(
        main_render=_make_main_render(),
        short_video_path="short.mp4",
        yt_title=SCRIPT_TITLE,
        yt_description="00:00 主題動畫片頭\n00:15 本集主題導讀\n",
        short_title="比特幣ETF終結六週流出 #Shorts",
        first_comment=comment,
        main_video_id=main_video_id,
        today_str="2026年12月13日",
        broll_credits="",
    )


def test_test_mode_bundle_has_chapters_and_script_comment(isolated_cwd):
    """核心：測試模式產出的 bundle 章節第一章 00:00、首評論是劇本數字。"""
    bundle = _write_bundle(isolated_cwd)
    bundle_path = isolated_cwd / "publish_bundle.json"
    assert bundle_path.is_file()
    on_disk = json.loads(bundle_path.read_text(encoding="utf-8"))
    assert on_disk == bundle
    assert len(on_disk["chapters"]) == 17
    assert on_disk["chapters"][0].startswith("00:00")
    assert on_disk["chapters"][0].endswith("主題動畫片頭")
    comment = on_disk["first_comment"]
    # 非 DCA 分支的模板只寫漲跌＋恐貪、不寫現價（見 _build_engagement_comment）：
    # 驗的是漲跌用劇本 +2.82%（不是渲染時重抓的 +0.90%）、恐貪用劇本 7。
    assert "+2.82%" in comment
    assert "+0.90%" not in comment
    assert "恐慌貪婪指數 7" in comment
    for word in ("定投", "DCA", "定期定額", "紀律定投", "帳本"):
        assert word not in comment, word
    assert on_disk["main_title"] == SCRIPT_TITLE
    assert on_disk["tags"]
    assert "PREVIEW_NO_UPLOAD" in on_disk["short_description"]
    # 只寫 bundle 一個檔：沒有上傳旗標、沒有 metadata、沒有任何影片檔。
    assert sorted(os.listdir(isolated_cwd)) == ["publish_bundle.json"]


def test_first_comment_uses_script_numbers_not_stale_mdata():
    """上輪錯誤重現：渲染時重抓的 47,912／+0.90% 絕不能進首評論。
    非 DCA 分支模板只寫漲跌＋恐貪（不寫現價），驗漲跌與恐貪；
    show_dca 分支模板寫現價，另驗現價也是劇本數字。"""
    comment = build_and_upload.build_daily_first_comment(
        _make_sdata(), STALE_MDATA, show_dca=False
    )
    assert "+2.82%" in comment
    assert "恐慌貪婪指數 7" in comment
    assert "+0.90%" not in comment
    assert "0.90%" not in comment
    assert "42" not in comment  # 渲染時恐貪 42 也不得出現
    dca_comment = build_and_upload.build_daily_first_comment(
        _make_sdata(), STALE_MDATA, show_dca=True
    )
    assert "$47,795" in dca_comment
    assert "$47,912" not in dca_comment


def test_first_comment_never_mentions_dca():
    """上輪錯誤重現：二選一不得提 DCA／定投／定期定額／帳本，show_dca 兩路皆然。"""
    forbidden = ("定投", "DCA", "定期定額", "紀律定投", "帳本")
    for show_dca in (False, True):
        comment = build_and_upload.build_daily_first_comment(
            _make_sdata(), STALE_MDATA, show_dca
        )
        for word in forbidden:
            assert word not in comment, (show_dca, word, comment)


def test_first_comment_raises_when_script_has_no_numbers():
    """劇本缺價／缺漲跌時大聲失敗，不拿渲染時數字湊。"""
    with pytest.raises(RuntimeError):
        build_and_upload.build_daily_first_comment(
            _make_sdata(price_text="比特幣走勢震盪"), STALE_MDATA, False
        )
    with pytest.raises(RuntimeError):
        build_and_upload.build_daily_first_comment(
            _make_sdata(pct_text=""), STALE_MDATA, False
        )


def test_bundle_matches_formal_mode_except_video_url(isolated_cwd):
    """測試模式 bundle 與正式模式內容一致，只差主片連結的影片 ID。"""
    preview = _write_bundle(isolated_cwd, main_video_id="PREVIEW_NO_UPLOAD")
    formal = _write_bundle(isolated_cwd, main_video_id="dQw4w9WgXcQ")
    for key in ("pipeline_type", "main_video_path", "short_video_path", "thumb_path",
                "main_title", "main_description", "short_title", "tags",
                "first_comment", "chapters"):
        assert preview[key] == formal[key], key
    assert "PREVIEW_NO_UPLOAD" in preview["short_description"]
    assert "dQw4w9WgXcQ" in formal["short_description"]
    assert "PREVIEW_NO_UPLOAD" not in formal["short_description"]


def test_bad_chapters_still_rejected(isolated_cwd):
    """回歸：章節驗證未被繞過——第一章不是 00:00 照樣擋下。"""
    sdata = _make_sdata()
    comment = build_and_upload.build_daily_first_comment(sdata, STALE_MDATA, False)
    bad_render = _make_main_render()
    bad_render["chapter_lines"] = "\n".join(
        ["00:05 主題動畫片頭"] + CHAPTER_LINES[1:]
    )
    with pytest.raises(ValueError):
        build_and_upload.build_daily_publish_bundle(
            main_render=bad_render,
            short_video_path="short.mp4",
            yt_title=SCRIPT_TITLE,
            yt_description="",
            short_title="比特幣ETF終結六週流出 #Shorts",
            first_comment=comment,
            main_video_id="PREVIEW_NO_UPLOAD",
            today_str="2026年12月13日",
            broll_credits="",
        )
    assert not (isolated_cwd / "publish_bundle.json").exists()


def test_bundle_writing_never_touches_youtube_client(isolated_cwd, monkeypatch):
    """回歸：產 bundle 不得觸發真實上傳／OAuth——YouTube client 建了就炸。"""
    import youtube_uploader

    monkeypatch.setattr(
        youtube_uploader, "build_youtube_client",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not build client")),
    )
    monkeypatch.setattr(
        youtube_uploader, "upload_episode_outputs",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not upload")),
    )
    _write_bundle(isolated_cwd)
    assert (isolated_cwd / "publish_bundle.json").is_file()


def test_release_notes_use_current_run_id():
    """release notes 用當次 run ID：換 run ID 就換連結，不殘留舊 run。"""
    env = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "mohjj0206/daily-crypto-podcast",
        "GITHUB_RUN_ID": "49093969374",
        "GITHUB_SHA": "0daa2429f03eee6e72909f1a32dd6d0dd1b1617e",
    }
    notes = build_release_notes("daily", env=env)
    assert "49093969374" in notes
    assert "actions/runs/49093969374" in notes
    assert "0daa2429f03eee6e72909f1a32dd6d0dd1b1617e" in notes
    assert "\\n" not in notes  # 真換行，不是字面 \n
    other = build_release_notes("daily", env={**env, "GITHUB_RUN_ID": "49093969375"})
    assert "49093969375" in other
    assert "49093969374" not in other


def test_main_writes_bundle_before_qa_gate_in_test_mode():
    """接線回歸：測試模式預寫 bundle 必須在 require_publish_ready 之前，
    且被 if is_test 守住、try/except 包住（預寫失敗不掩蓋 QA 裁決）；
    正式上傳必須帶 engagement_comment=first_comment（劇本數字首評論）。
    youtube_metadata.txt（主片）同樣在閘門前預寫，否則 QA 未過的測試 run
    artifact 缺它（與 bundle 同一問題）。"""
    source = (REPO_ROOT and os.path.join(REPO_ROOT, "build_and_upload.py"))
    text = open(source, encoding="utf-8").read()
    gate_pos = text.index('require_publish_ready("production_qa_report.json"')
    prewrite_pos = text.index("build_daily_publish_bundle(", text.index("if is_test:"))
    assert prewrite_pos < gate_pos
    assert text.index("if is_test:") < prewrite_pos
    assert "except Exception as bundle_error:" in text[prewrite_pos:gate_pos]
    assert "engagement_comment=first_comment" in text
    # 預寫區塊與閘門之間沒有任何上傳呼叫。
    between = text[prewrite_pos:gate_pos]
    assert "build_youtube_client" not in between
    assert "upload_episode_outputs" not in between
    # 正式模式 QA 未過時不預寫：預寫只出現在 if is_test 區塊內。
    assert text.count("build_daily_publish_bundle(") == 3  # 定義＋預寫＋正式覆寫
    # youtube_metadata.txt 主片段同在預寫區塊內、閘門之前。
    metadata_pos = text.index('_write_metadata("主片", yt_title, yt_description, "w")')
    assert text.index("if is_test:") < metadata_pos < gate_pos
