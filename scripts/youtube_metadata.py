"""YouTube title, highlights, and chapter metadata generation."""

import re

from presentation import format_usd, sanitize_text
from scripts.ai_provider import call_gemini


def _generate_yt_title(mdata, editorial_brief, full_script, is_test):
    """生成適合手機閱讀的 24–42 字主題型標題，不以固定行情數據湊標題。"""
    cur_p = mdata.get("cur_p", 0)
    btc_pct = mdata.get("btc_pct", 0)
    fng = mdata.get("fng_num")
    fng_available = isinstance(fng, (int, float)) and not isinstance(fng, bool)
    fng_prompt_value = str(int(fng)) if fng_available else "本次未取得（不可推測或沿用舊值）"
    core_conflict = editorial_brief.get("core_conflict", "")
    opening_hook = editorial_brief.get("opening_hook", "")

    # 嘗試用 Gemini 生成高點擊標題
    if not is_test:
        prompt = f"""你是一位專業的加密貨幣 YouTube 頻道標題優化師。
請根據本集真正的研究主題，撰寫一個 24–42 字元（含標點與頻道尾綴）的繁體中文 YouTube 標題。

核心要求：
1. 讓觀眾一眼知道本集在研究哪個事件、資產或關鍵問題，並留下合理的好奇心缺口。
2. 優先使用具體事件、數據衝突或反直覺發現；只有當價格或恐慌指數是本集核心時才放入標題。
3. 禁止用「加密貨幣晨報」「BTC、ETH」等公版格式，也禁止與本集內容無關的恐慌指數或行情數字。
4. 不誇大、不製造假危機、不承諾漲跌，不使用稿件未支持的數字。
5. 結尾加上「｜幣看趨勢」，總長嚴格控制在 24–42 字元。

當日數據：
- BTC 現價：{format_usd(cur_p)}，24H 漲跌：{btc_pct:+.2f}%
- 恐慌貪婪指數：{fng_prompt_value}
- 核心矛盾：{core_conflict}
- 開場鉤子：{opening_hook}

只輸出標題文字，不要任何多餘內容。"""
        try:
            title = call_gemini(prompt, max_output_tokens=200, timeout=30).strip()
            title = sanitize_text(title)
            if 24 <= len(title) <= 42 and title.endswith("｜幣看趨勢"):
                return title
            print(f"Gemini 標題長度 {len(title)} 不在 24-42 範圍或缺少頻道尾綴，使用備援。")
        except Exception as e:
            print(f"Gemini 標題生成失敗，使用備援：{e}")

    # 備援：依數據動態組裝
    seed = (
        core_conflict
        or opening_hook
        or editorial_brief.get("title")
        or editorial_brief.get("editorial_lead")
        or "今日加密市場的關鍵矛盾"
    )
    seed = re.sub(r"^[\s，。！？：；]+|[\s，。！？：；]+$", "", sanitize_text(str(seed)))
    suffix = "｜幣看趨勢"
    title = f"{seed[:42 - len(suffix)]}{suffix}"
    if len(title) < 24:
        extra = sanitize_text(str(editorial_brief.get("editorial_lead") or ""))
        room = 42 - len(suffix) - len(title)
        if extra and room > 0:
            title = f"{title[:-len(suffix)]}：{extra[:room]}{suffix}"
    return title


def _generate_yt_highlights(mdata, editorial_brief, slide_titles, is_test):
    """依本集核心主軸與實際分鏡生成說明欄看點，不強制塞入行情或預測。"""
    highlights = []
    core_conflict = editorial_brief.get("core_conflict", "")
    editorial_lead = editorial_brief.get("editorial_lead", "")
    if core_conflict:
        highlights.append(f"核心問題：{core_conflict[:60]}")
    elif editorial_lead:
        highlights.append(f"本集主軸：{editorial_lead[:60]}")

    for title in slide_titles or []:
        if title and not any(title[:18] in item for item in highlights):
            highlights.append(f"本集拆解：{title[:50]}")
        if len(highlights) == 3:
            break

    return highlights[:3]


def _generate_yt_chapters(full_script, slide_titles, intro_duration=15.0):
    """依逐字稿錨點與 slide_titles 生成 YouTube 章節時間軸。"""
    import re as _re
    chapters = []
    anchor_pattern = _re.compile(r"\[SLIDE_(\d+)\]")
    lines = full_script.splitlines()

    # 計算每句字數比例，估算每個 slide 的起始秒數
    total_chars = 0
    slide_chars = {}
    current_slide = 1
    for line in lines:
        text = anchor_pattern.sub("", line).strip()
        if not text:
            continue
        m = anchor_pattern.search(line)
        if m:
            current_slide = int(m.group(1))
        slide_chars[current_slide] = slide_chars.get(current_slide, 0) + len(text)
        total_chars += len(text)

    if total_chars == 0:
        return chapters

    # 以 4.5 字/秒估算語速
    chars_per_sec = 4.5
    elapsed = intro_duration
    for slide_num in sorted(slide_chars.keys()):
        duration = slide_chars[slide_num] / chars_per_sec
        mins = int(elapsed // 60)
        secs = int(elapsed % 60)
        title = slide_titles[slide_num - 1] if slide_num - 1 < len(slide_titles) else f"段落 {slide_num}"
        chapters.append(f"{mins:02d}:{secs:02d} {title}")
        elapsed += duration

    return chapters
