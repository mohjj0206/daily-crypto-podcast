"""主影片縮圖標題排版與衝擊式縮圖繪製。"""

import os
import re

# 主品牌統一為幣看深潛；縮圖主標最多 5 個大字。
BRAND_NAME = "幣看深潛"
THUMB_MAIN_TITLE_MAX_CHARS = 5


_ASCII_RUN = re.compile(r"[A-Za-z0-9]+")


def _text_ink_width(draw, text, font):
    """文字墨水寬（bbox 右緣 − 左緣）；textbbox 的 [2] 單獨不是寬度。"""
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0]


def _ascii_run_end(text, cut):
    """切點落在連續 ASCII 字母／數字串內時，回傳該字串的結尾位置；否則回 cut。"""
    if cut <= 0 or cut >= len(text):
        return cut
    if not (text[cut - 1].isascii() and text[cut - 1].isalnum()):
        return cut
    if not (text[cut].isascii() and text[cut].isalnum()):
        return cut
    match = _ASCII_RUN.match(text, cut)
    return match.end() if match else cut


def truncate_thumb_main_title(text, max_chars=THUMB_MAIN_TITLE_MAX_CHARS):
    """縮圖主標最多 max_chars 個大字；超過就截斷並記錄（不靜默通過）。

    邊界感知截斷（2026-12-13 修復「比特幣ET」）：絕不在連續的 ASCII
    字母／數字串（縮寫、代碼、數字，如 ETF、BTC、47795）中間切斷。若切點
    落在這種字串內，向後延伸到該字串結尾（「比特幣ETF終結六週流出」→
    「比特幣ETF」）。延伸優先於回退——關鍵詞必須完整留著。
    """
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(raw) <= max_chars:
        return raw, False
    cut = _ascii_run_end(raw, max_chars)
    truncated = raw[:cut]
    print(
        f"[Thumbnail] 縮圖主標 {len(raw)} 字超過 {max_chars} 字上限，"
        f"已截斷為「{truncated}」；請改用更短的主標。"
    )
    return truncated, True


_SYSTEM_CJK_FONT_PATHS = (
    r"C:\Windows\Fonts\msjh.ttc",
    r"C:\Windows\Fonts\mingliu.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
)


def _find_system_cjk_font():
    """Locate a system CJK font (same search order as media_engine.get_system_font_path)."""
    for path in _SYSTEM_CJK_FONT_PATHS:
        if os.path.isfile(path):
            return path
    return None


def thumb_title_fits(hook, font_path, max_width, max_lines=2, min_size=30, height=720):
    """Adaptive-fit check for a thumbnail title: full text, no truncation.

    Tries font sizes from 112 down to min_size and returns (fits, size, lines).
    A title fits when it wraps into at most max_lines lines, every line fits
    max_width, and the total height fits 48% of the thumbnail height. This is
    the single source of truth for both drawing and mobile validation, so the
    drawn title and the checked title can never disagree again.
    """
    from PIL import Image, ImageDraw, ImageFont
    raw = re.sub(r"\s+", " ", str(hook or "")).strip()
    if not raw:
        return False, min_size, []
    image = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(image)
    for size in range(min(112, int(height * 0.19)), min_size - 1, -2):
        candidate = ImageFont.truetype(font_path, size)
        stroke = max(3, candidate.size // 13)
        lines = split_thumb_title(raw, candidate, draw, max_width, max_lines=max_lines)
        line_height = int(candidate.size * 1.22)
        total_height = line_height * max(1, len(lines))
        fits_width = all(
            draw.textbbox((0, 0), line, font=candidate, stroke_width=stroke)[2] <= max_width
            for line in lines
        )
        if lines and len(lines) <= max_lines and fits_width and total_height <= int(height * 0.48):
            return True, size, lines
    return False, min_size, split_thumb_title(raw, ImageFont.truetype(font_path, min_size), draw, max_width, max_lines=max_lines)


def validate_thumb_mobile_readability(image, hook=None):
    """用 mobile_thumb_preview（360px）做手機預覽可讀檢查。

    不通過就回傳 ok=False 與原因，不靜默通過。檢查項目：360px 預覽可產出、
    封面尺寸不小於 1280x720、縮圖主標非空且完整標題（不截斷）能以 ≥30px
    字體在兩行內塞進標題區。舊的「主標 ≤5 字」規則已廢除——它就是標題
    第三次被截斷的根因（2026-12-13）。
    """
    reasons = []
    try:
        preview = mobile_thumb_preview(image)
    except Exception as error:
        return {
            "ok": False, "preview_width": None, "preview_height": None,
            "hook_chars": None, "reasons": [f"手機預覽縮圖失敗：{error}"],
        }
    width, height = image.size
    if width < 1280 or height < 720:
        reasons.append(f"封面尺寸 {width}x{height}，小於建議 1280x720")
    hook_chars = None
    if hook is not None:
        hook_text = re.sub(r"\s+", " ", str(hook or "")).strip()
        if not hook_text:
            reasons.append("縮圖主標為空")
        else:
            hook_chars = len(hook_text)
            font_path = _find_system_cjk_font()
            if font_path is None:
                reasons.append("找不到系統中文字體，無法做像素級標題檢查")
            else:
                # 標題區保守寬度：背景圖佔 46% 時最窄（約 49% 寬），以此為準。
                max_text_width = max(1, int(width * 0.49) - int(width * 0.07))
                fits, _size, lines = thumb_title_fits(
                    hook_text, font_path, max_text_width, max_lines=2, height=height,
                )
                if not fits:
                    reasons.append(
                        f"縮圖主標「{hook_text}」在 30px 字體下仍超過兩行或超出標題區，"
                        "請改用更短的完整子句"
                    )
                elif len(lines) > 2:
                    reasons.append(f"縮圖主標超過兩行（{len(lines)} 行）")
    return {
        "ok": not reasons,
        "preview_width": preview.size[0],
        "preview_height": preview.size[1],
        "hook_chars": hook_chars,
        "reasons": reasons,
    }


def split_thumb_title(text, font, draw, max_width, max_lines=3):
    """Wrap the complete title by measured pixel width; never discard trailing text.

    換行時把一段連續 [A-Za-z0-9]+ 當成不可拆的原子單位：裝不下就整段移到
    下一行，絕不把 ETF 拆成行尾 ET、行首 F（2026-12-13 修復）。
    """
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw:
        return []
    # Tokenize: each ASCII alphanumeric run is one atomic token; every other
    # character (CJK, punctuation, spaces) is its own token.
    tokens = []
    index = 0
    while index < len(raw):
        match = _ASCII_RUN.match(raw, index)
        if match:
            tokens.append(match.group(0))
            index = match.end()
        else:
            tokens.append(raw[index])
            index += 1
    lines, current = [], ""
    for token in tokens:
        candidate = current + token
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(current)
            current = token
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _cjk_chars(text):
    return "".join(ch for ch in str(text or "") if "\u4e00" <= ch <= "\u9fff")


def _fit_cjk_hook(text, fallback):
    compact = _cjk_chars(text)
    if 6 <= len(compact) <= 9:
        return compact
    if len(compact) > 9:
        return compact[:9]
    return fallback


def _data_thumb_hook(mdata):
    """市場數據兜底標題：編輯主題被截到剩片段時，改用可驗證的數據講一句完整話。"""
    mdata = mdata if isinstance(mdata, dict) else {}
    fng_num = mdata.get("fng_num")
    btc_pct = mdata.get("btc_pct")
    if isinstance(fng_num, (int, float)) and fng_num <= 10:
        mood = f"極度恐慌FNG{int(fng_num)}"
    elif isinstance(fng_num, (int, float)) and fng_num >= 90:
        mood = f"極度貪婪FNG{int(fng_num)}"
    else:
        return None
    if isinstance(btc_pct, (int, float)):
        direction = "BTC下跌" if btc_pct < 0 else "BTC上漲" if btc_pct > 0 else "BTC震盪"
        return mood + direction
    return mood


def _compact_thumb_text(text):
    """縮圖鉤子壓縮：留中英數，數字的小數點與 % 必須保留。

    直接刪標點會把「60.7%」變「607」（2026-12-16 縮圖實測），
    數字語意全毀；小數點（前後皆數字）與 %（前為數字）保留。
    """
    raw = str(text or "")
    out = []
    for i, char in enumerate(raw):
        if char.isalnum() or 0x3400 <= ord(char) <= 0x9fff:
            out.append(char)
        elif char == "." and out and out[-1].isdigit() \
                and i + 1 < len(raw) and raw[i + 1].isdigit():
            out.append(char)
        elif char == "%" and out and out[-1].isdigit():
            out.append(char)
    return "".join(out)


def _clause_thumb_hook(title, max_len=16):
    """從標題取第一個 8-16 字的完整子句；子句本身就是完整意思，不會截到一半。"""
    raw = re.sub(r"\s+", " ", str(title or "")).strip()
    if not raw:
        return None
    for clause in re.split(r"[，。！？、；：]", raw):
        compact = _compact_thumb_text(clause)
        if 8 <= len(compact) <= max_len:
            return compact
    return None


def _daily_thumb_hook(mdata, sdata):
    """Use this episode's editorial subject; market figures belong in fixed badges."""
    sdata = sdata if isinstance(sdata, dict) else {}
    slides = sdata.get("visual_slides")
    first_slide = slides[0] if isinstance(slides, list) and slides and isinstance(slides[0], dict) else {}
    candidates = (
        sdata.get("editorial_lead"),
        sdata.get("core_conflict"),
        sdata.get("topic_title"),
        sdata.get("video_title"),
        sdata.get("ai_title"),
        first_slide.get("title"),
    )
    # 衝突數字對（包裝單一領題）：投影片標題裡帶複合單位的大數字
    # （如 561萬顆BTC暴露）作第二行，不讓縮圖只有標題無數字對
    # （2026-12-23 縮圖下半空白、無 561 萬）。
    _conflict_line = ""
    for _d in (sdata.get("slide_news_details") or []):
        _st = str(_d.get("slide_title") or "") if isinstance(_d, dict) else ""
        _m = re.search(r"\d[\d,]*\s*(?:萬顆|億美元|萬美元|億顆|%)", _st)
        if _m and len(_compact_thumb_text(_st)) <= 14:
            _conflict_line = _compact_thumb_text(_st)
            break
    for candidate in candidates:
        title = re.sub(r"^【幣看(?:趨勢|深潛)】\s*", "", str(candidate or "")).strip()
        title = re.sub(r"\s*\([^)]*\)\s*$", "", title).strip()
        title = re.sub(r"^[「『“‘'\" ]+|[」』”’'\" ]+$", "", title).strip()
        title = re.sub(r"\s+", " ", title)
        if title and len(title) >= 5:
            # Thumbnail copy is a hook, not a miniature video title. Keep it
            # short enough to read at mobile size; BTC/FNG/price stay in badges.
            compact = _compact_thumb_text(title)
            if 5 <= len(compact) <= 16:
                # 近重複也擋：「121億選擇權聖誕到期」+「121億美元選擇權
                # 聖誕到期」只差單位詞，拼起來是同一句講兩次。
                _conflict_core = _conflict_line.replace("美元", "").replace("美金", "")
                return (compact + " " + _conflict_line
                        if _conflict_line and _conflict_line not in compact
                        and _conflict_core not in compact
                        and compact not in _conflict_core
                        else compact)
            if len(compact) < 5:
                continue
            # P0：超過 16 字不直接砍到一半。先找完整子句；找不到就改用數據兜底，
            # 不要讓「在極度恐慌FNG 5與近30日現貨」這種沒結論的片段上線。
            clause = _clause_thumb_hook(title)
            if clause:
                _conflict_core = _conflict_line.replace("美元", "").replace("美金", "")
                return (clause + " " + _conflict_line
                        if _conflict_line and _conflict_line not in clause
                        and _conflict_core not in clause
                        and clause not in _conflict_core
                        else clause)
            data_hook = _data_thumb_hook(mdata)
            if data_hook:
                return data_hook
            return compact[:12]
    # 通用兜底句不兌現領題（合理性 (g)）：先用查證數據兜底，
    # 再掃投影片標題完整子句，最後才退通用句（packaging_gate 會 flag）。
    data_hook = _data_thumb_hook(mdata)
    if data_hook:
        return data_hook
    for slide in slides if isinstance(slides, list) else []:
        if isinstance(slide, dict):
            clause = _clause_thumb_hook(slide.get("title") or "")
            if clause:
                return clause
    return "今天市場在怕什麼？"


def build_daily_thumb_bottom_stats(price_text, pct_text, fng_num):
    """P0：封面底部橫條的數據。只留一個最大數字徽章（BTC 現價），其餘兩項
    （24H 漲跌、恐慌貪婪）改為橫條裡的一般文字，不再各占一個右側徽章。
    pct_text 是變化數字：裸數字（例如 "+2.82%"）走舊約定＝24H 漲跌；
    已帶語意口徑的字串（例如 "近30日現貨成交量 +52.65%"，run 49131675876
    修復）直接採用，不再一律加 24H；「資料未取得」維持舊寫法。"""
    stats = [(f"BTC {price_text}", "#0f766e", True)]
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?%", str(pct_text).strip()) or str(pct_text).strip() == "資料未取得":
        stats.append((f"24H {pct_text}", "#475569", False))
    else:
        stats.append((str(pct_text), "#475569", False))
    if isinstance(fng_num, (int, float)):
        stats.append((f"恐慌貪婪 {int(fng_num)}", "#0369a1", False))
    else:
        stats.append(("恐慌貪婪 資料未取得", "#475569", False))
    return stats


def mobile_thumb_preview(image, width=360):
    """P0：把封面縮到 360px 手機寬度做實測，發布前先看小縮圖讀不讀得到。"""
    from PIL import Image

    source_width, source_height = image.size
    if source_width <= 0 or source_height <= 0:
        raise ValueError("封面尺寸必須大於 0。")
    height = max(1, round(source_height * width / source_width))
    return image.resize((int(width), height), Image.LANCZOS)


def _draw_impact_thumb(image, hook, badges, avatar_box, get_system_font_path, background_path=None, bottom_stats=None, avatar_path=None):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import subprocess

    # 縮圖主標不再截斷：完整標題用字數自適應字體＋最多兩行塞進標題區。
    # 舊的 5 字截斷（truncate_thumb_main_title）就是標題第三次只剩「比特幣ETF」
    # 的根因（2026-12-13）。若完整標題在 30px 下仍塞不進兩行，改用第一個
    # 8-16 字的完整子句（不斷詞），絕不把詞切一半。
    hook = re.sub(r"\s+", " ", str(hook or "")).strip()

    draw = ImageDraw.Draw(image)
    width, height = image.size
    draw.rectangle((0, 0, width, height), fill="#070b14")
    background_applied = False
    if background_path and os.path.isfile(str(background_path)):
        frame_path = "thumb_broll_frame.jpg"
        try:
            if str(background_path).lower().endswith((".mp4", ".mov", ".m4v", ".webm")):
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", "1", "-i", str(background_path),
                     "-frames:v", "1", "-vf",
                     f"scale={int(width * .46)}:{height}:force_original_aspect_ratio=increase,"
                     f"crop={int(width * .46)}:{height}", frame_path],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=30,
                )
                image_source = frame_path
            else:
                image_source = str(background_path)
            with Image.open(image_source) as source:
                panel_width = int(width * .46)
                panel = ImageOps.fit(source.convert("RGB"), (panel_width, height), method=Image.Resampling.LANCZOS)
                image.paste(panel, (width - panel_width, 0))
            # Blend the photo edge into the title area and keep badges legible.
            shade = Image.new("RGBA", (panel_width, height), (4, 9, 18, 76))
            image.paste(shade, (width - panel_width, 0), shade)
            background_applied = True
        except Exception as error:
            print(f"[Thumbnail] Pixabay still frame unavailable; using branded background: {error}")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, int(width * 0.035), height), fill="#f59e0b")
    font_path = get_system_font_path()
    text_x = int(width * 0.07)
    text_y = int(height * 0.22)
    # Reserve a hard exclusion zone for the avatar. The previous fixed 62%-width
    # title area extended underneath avatars starting at 66.7%, hiding the last glyph.
    badge_x = int(width * 0.68)
    if background_applied:
        max_text_width = max(1, int(width * 0.49) - text_x)
    elif avatar_box:
        max_text_width = max(1, int(avatar_box[0]) - text_x - max(24, int(width * 0.018)))
    else:
        max_text_width = max(1, width - text_x - int(width * 0.06))
    # Reserve the right-side badge column so long headlines cannot be covered by badges.
    max_text_width = min(max_text_width, badge_x - text_x - max(24, int(width * 0.018)))
    max_lines = 2
    fits, chosen_size, hook_lines = thumb_title_fits(
        hook, font_path, max_text_width, max_lines=max_lines, height=height,
    )
    if not fits:
        # 完整標題塞不進兩行：改用第一個 8-16 字的完整子句，絕不斷詞。
        short_hook = _clause_thumb_hook(hook) or _fit_cjk_hook(hook, hook)
        if short_hook and short_hook != hook:
            print(f"[Thumbnail] 縮圖主標過長，改用完整子句「{short_hook}」")
            hook = short_hook
            fits, chosen_size, hook_lines = thumb_title_fits(
                hook, font_path, max_text_width, max_lines=max_lines, height=height,
            )
    if fits:
        hook_font = ImageFont.truetype(font_path, chosen_size)
        chosen = True
    else:
        hook_font = ImageFont.truetype(font_path, 30)
        hook_lines = split_thumb_title(hook, hook_font, draw, max_text_width, max_lines=max_lines)
        chosen = False
    stroke_width = max(3, hook_font.size // 13)
    line_height = int(hook_font.size * 1.22)
    total_height = line_height * len(hook_lines)
    text_y = max(int(height * 0.12), int((height - total_height) * 0.52))
    for line in hook_lines:
        draw.text((text_x + 5, text_y + 5), line, font=hook_font, fill="#000000",
                  stroke_width=stroke_width, stroke_fill="#000000")
        draw.text((text_x, text_y), line, font=hook_font, fill="#fff7ed",
                  stroke_width=stroke_width, stroke_fill="#000000")
        text_y += line_height
    badge_height = max(54, int(height * 0.082))
    badge_gap = max(12, int(height * 0.022))
    badge_font_size = max(24, int(height * 0.043))
    total_badge_height = len(badges) * badge_height + max(0, len(badges) - 1) * badge_gap
    avatar_bottom = (avatar_box[1] + avatar_box[3]) if avatar_box else 0
    badge_y = max(int(height * 0.62), avatar_bottom + int(height * 0.025)) if avatar_box else int((height - total_badge_height) / 2)
    right_edge = width - int(width * 0.04)
    badge_x = int(width * 0.68)
    for label, fill in badges:
        draw.rounded_rectangle(
            (badge_x, badge_y, right_edge, badge_y + badge_height),
            radius=18, fill=fill,
        )
        font = ImageFont.truetype(font_path, badge_font_size)
        label = str(label or "")
        max_badge_width = right_edge - badge_x - 40
        while label and draw.textbbox((0, 0), label, font=font)[2] > max_badge_width and font.size > 18:
            font = ImageFont.truetype(font_path, font.size - 2)
        draw.text(
            (badge_x + 20, badge_y + max(0, (badge_height - font.size) // 2)),
            label, font=font, fill="#ffffff",
        )
        badge_y += badge_height + badge_gap
    # P0：右側徽章欄改到底部橫條。只留一個最大數字徽章，其餘數據放橫條，
    # 徽章不再疊在人臉或主持人頭像上；橫條位於畫面底部，避開頭像區。
    if bottom_stats:
        bar_height = max(56, int(height * 0.085))
        bar_y = height - bar_height - max(12, int(height * 0.025))
        bar_right = width - int(width * 0.04)
        draw.rounded_rectangle(
            (text_x, bar_y, bar_right, bar_y + bar_height),
            radius=18, fill="#0f172a", outline="#f59e0b", width=3,
        )
        cursor_x = text_x + 24
        for index, (label, fill, prominent) in enumerate(bottom_stats):
            if index:
                sep_font = ImageFont.truetype(font_path, max(24, int(height * 0.038)))
                draw.text(
                    (cursor_x, bar_y + (bar_height - sep_font.size) // 2),
                    "・", font=sep_font, fill="#94a3b8",
                )
                cursor_x += draw.textbbox((0, 0), "・", font=sep_font)[2] + 12
            font_size = max(30, int(height * 0.05)) if prominent else max(24, int(height * 0.038))
            font = ImageFont.truetype(font_path, font_size)
            text = str(label or "")
            # Pill 必須以「最終字體量出的文字墨水寬」＋兩側留白來畫：先量最終字、
            # 再畫 pill、再寫字（2026-12-13 修復「BTC $47,712」溢出綠色 pill）。
            # textbbox 的 [2] 是右緣座標不是墨水寬，必須用 [2]-[0]。
            while (
                text
                and _text_ink_width(draw, text, font) > max(40, bar_right - cursor_x - 24)
                and font.size > 18
            ):
                font = ImageFont.truetype(font_path, font.size - 2)
            ink_box = draw.textbbox((0, 0), text, font=font)
            ink_w = ink_box[2] - ink_box[0]
            ink_h = ink_box[3] - ink_box[1]
            text_x0 = cursor_x + (8 if prominent else 0)
            if prominent:
                # Pill 高度跟著墨水高走：Noto CJK 的墨水高約為 font.size 的
                # 1.3 倍，舊的固定 pill（bar_y+10 ~ bar_y+bar_height-10）配
                # font.size 置中，數字下緣會溢出 pill（2026-12-13）。
                pill_pad_y = 10
                pill_h = min(bar_height - 4, ink_h + 2 * pill_pad_y)
                pill_y0 = bar_y + max(0, (bar_height - pill_h) // 2)
                draw.rounded_rectangle(
                    (text_x0 - 12, pill_y0, text_x0 + ink_w + 12, pill_y0 + pill_h),
                    radius=14, fill=fill,
                )
            # 以墨水框置中（減去 textbbox 的 top 偏移），不用 font.size 置中。
            text_y = bar_y + (bar_height - ink_h) // 2 - ink_box[1]
            draw.text(
                (text_x0, text_y),
                text, font=font, fill="#ffffff" if prominent else "#e2e8f0",
            )
            cursor_x = text_x0 + ink_w + (12 + 20 if prominent else 12)
    # 表情幀優先（Mo 2026-12-15：縮圖表情依情緒輪替，不再永遠同一張）；
    # avatar_path 缺檔時 fallback 既有 avatar.png，不擋片。
    _avatar_src = avatar_path if avatar_path and os.path.isfile(str(avatar_path)) else "avatar.png"
    if avatar_box and not background_applied and os.path.exists(_avatar_src):
        left, top, box_w, box_h = avatar_box
        with Image.open(_avatar_src) as avatar:
            # contain＋內縮：貓耳不被框裁掉（2026-12-23 縮圖）
            avatar = ImageOps.contain(
                avatar.convert("RGBA"), (box_w - 32, box_h - 32),
                Image.LANCZOS)
            image.paste(avatar,
                        (left + (box_w - avatar.width) // 2,
                         top + (box_h - avatar.height) // 2), avatar)
        draw.rounded_rectangle(
            (left - 8, top - 8, left + box_w + 8, top + box_h + 8),
            radius=28, outline="#f59e0b", width=8,
        )
    # 成圖後跑一次手機預覽可讀檢查；不通過只記錄警告，不靜默通過。
    readability = validate_thumb_mobile_readability(image, hook)
    if not readability["ok"]:
        print(f"[Thumbnail] 手機可讀檢查未通過：{'；'.join(readability['reasons'])}")



def write_tutorial_thumb(tutorial, *, presentation, get_system_font_path):
    from PIL import Image
    title = presentation.strip_bracket_tags(
        tutorial.get("title") or tutorial.get("lesson_title") or "成本帶怎麼看"
    )
    hook = _fit_cjk_hook(title, "成本帶怎麼看")
    image = Image.new("RGB", (1280, 720), "#070b14")
    _draw_impact_thumb(
        image, hook,
        [(str(tutorial.get("ep_id") or BRAND_NAME), "#d97706")],
        (860, 36, 360, 360) if os.path.exists("avatar.png") else None,
    )
    image.save("thumb_tutorial.jpg", "JPEG", quality=92)
    return "thumb_tutorial.jpg"


# ── Shorts 直式縮圖（Mo 2026-12-15） ─────────────────────────────────
# Studio 對 Shorts 縮圖做直式中央裁切：橫式 1280x720 左文右貓構圖
# 左右文字會被裁掉。Shorts 縮圖一律直式 1080x1920，關鍵文字與貓臉
# 全部落在中央安全區（左右各留 90px、上下避 Shorts UI），左右不放
# 重要資訊。
SHORTS_THUMB_SIZE = (1080, 1920)
SHORTS_THUMB_SAFE_X = 90


def build_shorts_vertical_thumb(lines, expression_path=None,
                                brand="幣圈報報"):
    """lines: [(文字, 顏色), ...] 由上而下置中大字；回傳 PIL Image。"""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    width, height = SHORTS_THUMB_SIZE
    image = Image.new("RGB", (width, height), "#070b14")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 14), fill="#f59e0b")
    font_path = next((p for p in _SYSTEM_CJK_FONT_PATHS
                      if os.path.exists(p)), None)
    max_text_width = width - 2 * SHORTS_THUMB_SAFE_X
    y = 120
    for text, color in lines:
        text = str(text or "").strip()
        if not text:
            continue
        size = 150
        while size > 60:
            font = ImageFont.truetype(font_path, size)
            if _text_ink_width(draw, text, font) <= max_text_width:
                break
            size -= 6
        font = ImageFont.truetype(font_path, size)
        ink = _text_ink_width(draw, text, font)
        x = (width - ink) // 2
        stroke = max(4, size // 14)
        draw.text((x, y), text, font=font, fill=color,
                  stroke_width=stroke, stroke_fill="#000000")
        y += int(size * 1.28)
    if expression_path and os.path.exists(expression_path):
        cat = Image.open(expression_path).convert("RGB")
        cat_h = height - y - 170
        cat = ImageOps.fit(cat, (width, cat_h),
                           method=Image.Resampling.LANCZOS)
        image.paste(cat, (0, y + 30))
        draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_path, 54)
    ink = _text_ink_width(draw, brand, font)
    draw.text(((width - ink) // 2, height - 120), brand, font=font,
              fill="#fbbf24", stroke_width=3, stroke_fill="#000000")
    return image
