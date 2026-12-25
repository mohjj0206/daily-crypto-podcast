"""共用品牌片尾畫面與影片輸出。"""

import json
import os
import re
import subprocess
import unicodedata


# Hook 卡標題顯示寬度預算（第六輪）：中文字 1 單位、英數字約 0.55、
# 空格 0.3；12.6 單位在 130px 標題字下約 1560px（粗體實測），低於
# Hook 卡可用寬（1920 - 2*inset - 40 ≈ 1766px）。
HOOK_TITLE_MAX_DISPLAY_UNITS = 12.6

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[,.%][A-Za-z0-9]+)*|[^\x00-\x7f]|.")

_RSI_CONTEXT_WORDS = ("超賣", "超買", "極端值", "乖離")
_HOOK_TITLE_LEADING_FILLERS = ("在", "當", "隨著", "目前", "今天", "今日", "最新")
_HOOK_TITLE_TAIL_BOUNDARIES = ("並於", "並在", "並且", "以及", "之後", "同時", "而且")
_HOOK_TITLE_DROPPABLE_MODIFIERS = ("極端值", "歷史")
_HOOK_TITLE_DROPPABLE_VERBS = ("下探", "跌至", "漲至", "來到", "逼近", "衝上", "失守", "跌破", "站上")
_HOOK_TITLE_DROPPABLE_SUBJECTS = ("比特幣", "以太幣", "以太坊", "BTC", "ETH")
_HOOK_TITLE_TRAILING_PARTICLES = ("之際", "之時", "的", "了", "並", "且")
_RSI_NUMBER_RE = re.compile(r"(?<![\d,])(\d+\.\d+)(?![\d,])")


def _display_width_units(text):
    """以中文字寬為單位估算標題顯示寬度（英數字約 0.55、空格 0.3）。"""
    units = 0.0
    for char in str(text):
        if char == " ":
            units += 0.3
        elif unicodedata.east_asian_width(char) in ("W", "F"):
            units += 1.0
        elif char.isascii() and char.isalnum():
            units += 0.55
        else:
            units += 0.5
    return units


def _wrap_text_tokens(text):
    """切成不可拆的 token：連續英數字（含千分位逗號、小數點）與英文詞
    各為一個 token，中文逐字——換行絕不把「47,758」拆成「47,7／58」。"""
    return [token for token in _TOKEN_RE.findall(str(text or "")) if token]


def _wrap_text_balanced(draw, text, font, max_width, *, min_last_line_units=2):
    """按實測寬度換行；數字／英文詞不拆散；末行不留孤字。

    換行後若末行只剩不到 min_last_line_units 個內容 token（例如數字
    被拆剩「758」獨佔一行），從上一行拉 token 下來補滿。不丟字：
    各行接起來等於原文。
    """
    text = str(text or "")
    if not text:
        return []
    tokens = _wrap_text_tokens(text)
    max_width = max(1, int(max_width))
    lines, current, current_width = [], [], 0
    for token in tokens:
        try:
            width = draw.textbbox((0, 0), token, font=font)[2]
        except (AttributeError, TypeError, ValueError):
            return [text]
        if current and current_width + width > max_width:
            lines.append(current)
            current, current_width = [token], width
        else:
            current.append(token)
            current_width += width
    if current:
        lines.append(current)
    # 末行孤字回填：末行內容 token 不足時，從上一行尾端拉 token 下來。
    while len(lines) >= 2:
        last_content = [token for token in lines[-1] if token.strip()]
        if len(last_content) >= min_last_line_units:
            break
        prev = lines[-2]
        content_idx = [i for i, token in enumerate(prev) if token.strip()]
        if not content_idx:
            break
        take = content_idx[-1]
        moved = prev[take:]
        lines[-2] = prev[:take]
        lines[-1] = moved + lines[-1]
        if not [token for token in lines[-2] if token.strip()]:
            lines.pop(-2)
    return ["".join(line) for line in lines if line]


def _wrap_title_lines(draw, title, font, max_width):
    """把片頭主標按實測寬度換行；量不到字寬或只有一行時保持原樣。"""
    text = str(title or "").strip()
    if not text:
        return []
    try:
        if draw.textbbox((0, 0), text, font=font)[2] <= max_width:
            return [text]
    except (AttributeError, TypeError, ValueError):
        return [text]
    try:
        return _wrap_text_balanced(draw, text, font, max_width)
    except (AttributeError, TypeError, ValueError):
        return [text]


def _label_rsi_numbers(text):
    """裸小數若是 RSI 值，在數字前補「RSI」，避免被誤讀成價格。

    判定：數字帶小數、值在 0–100 內、前後 8 字內有超賣／超買／極端值
    等語境，且前面不是 RSI／$／價格詞；千分位數字（含逗號，如 47,758）
    不是 RSI 值，絕不標示。
    """
    pieces, cursor, changed = [], 0, False
    for match in _RSI_NUMBER_RE.finditer(text):
        start, end = match.span()
        try:
            value = float(match.group(1))
        except ValueError:
            continue
        before = text[max(0, start - 10):start]
        after = text[end:end + 8]
        already_labelled = (
            "rsi" in before.lower()
            or before.rstrip().endswith(("$", "美元", "價格", "現價"))
        )
        in_rsi_context = any(word in after for word in _RSI_CONTEXT_WORDS) or any(
            word in before for word in _RSI_CONTEXT_WORDS
        )
        if already_labelled or not in_rsi_context or not 0 < value < 100:
            continue
        pieces.append(text[cursor:start])
        pieces.append("RSI ")
        cursor = start
        changed = True
    if not changed:
        return text
    pieces.append(text[cursor:])
    return "".join(pieces)


def _strip_trailing_particles(text):
    """刪掉改寫後句尾懸空的助詞（之際／的／了…），保持短句完整。"""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    changed = True
    while changed and text:
        changed = False
        for particle in _HOOK_TITLE_TRAILING_PARTICLES:
            if text.endswith(particle):
                text = text[: -len(particle)].rstrip()
                changed = True
                break
    return text


def _shorten_hook_title(clause, max_chars=14):
    """超長標題改寫而非截斷：整詞刪減、保留主詞與關鍵數字。

    刪減順序：開頭填充詞 → 並於之後的次要子句 → 極端值／歷史等修飾詞 →
    方向動詞 → 主詞（最後手段）。每步只刪完整詞語，絕不句中切字；
    刪完仍超寬時由繪製端按實測寬度縮小字級（見 create_hook_card_frame）。
    """
    text = _label_rsi_numbers(str(clause or "").strip())
    budget = max(6.0, HOOK_TITLE_MAX_DISPLAY_UNITS * (float(max_chars) / 14.0))
    if _display_width_units(text) <= budget:
        return text
    changed = True
    while changed and _display_width_units(text) > budget:
        changed = False
        for filler in _HOOK_TITLE_LEADING_FILLERS:
            if text.startswith(filler):
                text = text[len(filler):].lstrip()
                changed = True
                break
    if _display_width_units(text) <= budget:
        return text
    cut = len(text)
    for boundary in _HOOK_TITLE_TAIL_BOUNDARIES:
        index = text.find(boundary)
        if 4 <= index < cut:
            cut = index
    if cut < len(text):
        text = _strip_trailing_particles(text[:cut])
        if _display_width_units(text) <= budget:
            return text
    for modifier in _HOOK_TITLE_DROPPABLE_MODIFIERS:
        if modifier in text:
            text = _strip_trailing_particles(text.replace(modifier, "", 1))
            if _display_width_units(text) <= budget:
                return text
    for verb in _HOOK_TITLE_DROPPABLE_VERBS:
        if verb in text:
            text = _strip_trailing_particles(text.replace(verb, "", 1))
            if _display_width_units(text) <= budget:
                return text
    for subject in _HOOK_TITLE_DROPPABLE_SUBJECTS:
        if text.startswith(subject):
            text = text[len(subject):].lstrip()
            if _display_width_units(text) <= budget:
                return text
    return _strip_trailing_particles(text)


def hook_card_title(topic, max_chars=14):
    """從本集主題取第一個完整子句做 Hook 卡標題；超長時整詞改寫、不句中截斷。

    舊行為是取前 14 字硬切（run 49131675876：「在比特幣下探 11.35 歷」），
    改寫規則見 _shorten_hook_title：優先縮短、保留主詞與關鍵數字；
    裸 RSI 值補「RSI」標示，避免被誤讀成價格。max_chars 為字元預算，
    換算為顯示寬度單位（見 HOOK_TITLE_MAX_DISPLAY_UNITS 說明）。
    """
    raw = re.sub(r"\s+", " ", str(topic or "")).strip()
    if not raw:
        return "今日加密貨幣市場深度解析"
    for clause in re.split(r"[，。！？、；：]", raw):
        clause = clause.strip()
        if len(clause) >= 4:
            return _shorten_hook_title(clause, max_chars=max_chars)
    return _shorten_hook_title(raw, max_chars=max_chars)


def create_intro_frame(
    width,
    height,
    get_system_font_path,
    *,
    title,
    subtitle,
    title_font_size=60,
    subtitle_font_size=42,
    # Keep intro typography inside a conservative bottom-safe area; the animated
    # zoom/pan must not push the subtitle below the 16:9 frame.
    title_y=690,
    subtitle_y=770,
    background="#090d16",
    border="#fbbf24",
    accent="#38bdf8",
    border_inset=30,
    border_width=6,
    inner_frame=None,
    accent_lines=(),
    reference_width=1920,
    reference_height=1080,
    output_path="intro_frame.png",
):
    """共用品牌片頭卡片繪製器；各節目只提供文案、色彩與版型設定。"""
    from PIL import Image, ImageDraw, ImageFont

    width, height = int(width), int(height)
    scale = min(width / float(reference_width), height / float(reference_height))
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    inset = max(1, int(border_inset * scale))
    draw.rectangle(
        (inset, inset, width - inset, height - inset),
        outline=border,
        width=max(1, int(border_width * scale)),
    )

    if inner_frame:
        rectangle = tuple(int(value * scale) for value in inner_frame["rectangle"])
        draw.rectangle(
            rectangle,
            outline=inner_frame.get("color", accent),
            width=max(1, int(inner_frame.get("width", 3) * scale)),
        )
    for line in accent_lines:
        coords = tuple(int(value * scale) for value in line["coordinates"])
        draw.line(
            coords,
            fill=line.get("color", accent),
            width=max(1, int(line.get("width", 3) * scale)),
        )

    title_font = ImageFont.truetype(
        get_system_font_path(), max(1, int(title_font_size * scale))
    )
    subtitle_font = ImageFont.truetype(
        get_system_font_path(), max(1, int(subtitle_font_size * scale))
    )
    title_lines = _wrap_title_lines(
        draw, str(title), title_font, max(1, width - 2 * inset)
    )
    title_gap = max(1, int(title_font_size * scale * 1.18))
    title_block_top = int(title_y * scale) - (len(title_lines) - 1) * title_gap // 2
    for line_index, line in enumerate(title_lines):
        draw.text(
            (width // 2, title_block_top + line_index * title_gap),
            line,
            fill="#f8fafc",
            font=title_font,
            anchor="mm",
        )
    draw.text(
        (width // 2, int(subtitle_y * scale)),
        str(subtitle),
        fill=border,
        font=subtitle_font,
        anchor="mm",
    )
    image.save(output_path)
    return output_path

def _topic_bridge_avatar_layout(width, height):
    """Return a right-aligned two-host group that stays inside the title-safe frame."""
    width, height = int(width), int(height)
    avatar_size = max(1, int(min(height * 0.34, width * 0.18)))
    avatar_gap = max(1, int(width * 0.018))
    avatar_margin = max(1, int(width * 0.055))
    group_width = avatar_size * 2 + avatar_gap
    start_x = width - avatar_margin - group_width
    avatar_y = int(height * 0.27)
    return avatar_size, avatar_y, (start_x, start_x + avatar_size + avatar_gap)


def create_topic_bridge_video(
    title,
    subtitle,
    get_system_font_path,
    *,
    output_path="topic_bridge.mp4",
    frame_path="topic_bridge.png",
    width=1920,
    height=1080,
    duration=4.5,
    fps=30,
    crf="19",
    ffmpeg="ffmpeg",
    cat_avatar_path="cat_single.png",
    dog_avatar_path="dog_single.png",
):
    """Render a cinematic topic hand-off with both channel hosts and a moving light sweep."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    width, height = int(width), int(height)
    duration, fps = float(duration), int(fps)
    if width <= 0 or height <= 0 or duration <= 0 or fps <= 0:
        raise ValueError("主題轉場的尺寸、長度與 FPS 必須大於 0。")

    image = Image.new("RGB", (width, height), "#071426")
    draw = ImageDraw.Draw(image)
    # Layered diagonal light fields create depth without using a static blue card.
    for offset in range(-height, width, 8):
        alpha = max(0, 18 - abs(offset - width * 0.5) / max(1, width) * 18)
        color = (8 + int(alpha * 0.2), 24 + int(alpha * 0.7), 43 + int(alpha))
        draw.line((offset, 0, offset + height, height), fill=color, width=3)
    inset = int(width * 0.055)
    draw.rounded_rectangle(
        (inset, inset, width - inset, height - inset),
        radius=30, outline="#294766", width=3,
    )
    draw.rectangle((inset, int(height * 0.235), inset + 12, int(height * 0.78)), fill="#fbbf24")
    font_path = get_system_font_path()
    label_font = ImageFont.truetype(font_path, max(22, int(height * 0.027)))
    title_font_size = int(height * 0.075)
    title_text = str(title or "本集深度解析").strip()
    title_font = ImageFont.truetype(font_path, title_font_size)
    max_width = int(width * 0.43)

    def wrap_text(text, font, limit):
        # 第六輪：數字／英文詞不拆散、末行不留孤字（見 _wrap_text_balanced）。
        return _wrap_text_balanced(draw, text, font, limit)

    title_lines = wrap_text(title_text, title_font, max_width)
    while (len(title_lines) > 5 or any(draw.textbbox((0, 0), line, font=title_font)[2] > max_width for line in title_lines)) and title_font_size > 32:
        title_font_size -= 2
        title_font = ImageFont.truetype(font_path, title_font_size)
        title_lines = wrap_text(title_text, title_font, max_width)

    draw.text((int(width * 0.105), int(height * 0.255)), "本集焦點  /  DEEP DIVE", font=label_font, fill="#7dd3fc")
    title_y = int(height * 0.33)
    title_gap = int(title_font_size * 1.16)
    for index, line in enumerate(title_lines):
        draw.text((int(width * 0.105), title_y + index * title_gap), line, font=title_font, fill="#f8fafc",
                  stroke_width=1, stroke_fill="#071426")

    subtitle_text = str(subtitle or "以太喵 × 比特汪，帶你拆解事件背後的關鍵").strip()
    subtitle_font_size = max(22, int(height * 0.028))
    subtitle_font = ImageFont.truetype(font_path, subtitle_font_size)
    subtitle_lines = wrap_text(subtitle_text, subtitle_font, max_width)
    while len(subtitle_lines) > 3 and subtitle_font_size > 22:
        subtitle_font_size -= 2
        subtitle_font = ImageFont.truetype(font_path, subtitle_font_size)
        subtitle_lines = wrap_text(subtitle_text, subtitle_font, max_width)
    for line_index, line in enumerate(subtitle_lines):
        draw.text(
            (int(width * 0.108), int(height * 0.70) + line_index * int(height * 0.036)),
            line, font=subtitle_font, fill="#c7d8eb",
        )
    # The two hosts are visible during the hand-off, not merely named in copy.
    avatar_size, avatar_y, avatar_xs = _topic_bridge_avatar_layout(width, height)
    for avatar_path, avatar_x, host_label in (
        (cat_avatar_path, avatar_xs[0], "以太喵"),
        (dog_avatar_path, avatar_xs[1], "比特汪"),
    ):
        if not os.path.isfile(avatar_path):
            continue
        try:
            with Image.open(avatar_path) as source:
                avatar = ImageOps.fit(source.convert("RGBA"), (avatar_size, avatar_size))
            mask = Image.new("L", (avatar_size, avatar_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)
            avatar.putalpha(mask)
            image.paste(avatar, (avatar_x, avatar_y), avatar)
            draw.ellipse(
                (avatar_x, avatar_y, avatar_x + avatar_size - 1, avatar_y + avatar_size - 1),
                outline="#fbbf24", width=max(3, int(height * 0.004)),
            )
            bounds = draw.textbbox((0, 0), host_label, font=label_font)
            draw.text(
                (avatar_x + (avatar_size - (bounds[2] - bounds[0])) / 2,
                 avatar_y + avatar_size + int(height * 0.025)),
                host_label, font=label_font, fill="#f8fafc",
            )
        except (OSError, ValueError):
            continue
    draw.line((int(width * 0.105), int(height * 0.86), int(width * 0.91), int(height * 0.86)),
              fill="#31516f", width=3)
    draw.rectangle((int(width * 0.105), int(height * 0.857), int(width * 0.30), int(height * 0.863)),
                   fill="#fbbf24")
    os.makedirs(os.path.dirname(frame_path) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    image.save(frame_path, format="PNG")

    zoom_filter = (
        f"zoompan=z='min(zoom+0.00035,1.015)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={width}x{height}:fps={fps},"
        f"drawbox=x='-iw*0.22+(iw*1.22)*t/{duration:.4f}':y=0:w='iw*0.22':h=ih:color=0x38bdf8@0.13:t=fill,"
        f"drawbox=x='-iw*0.30+(iw*1.30)*t/{duration:.4f}':y=ih*0.24:w='iw*0.035':h=ih*0.52:color=0xfbbf24@0.22:t=fill,"
        "fade=t=in:st=0:d=0.45,"
        f"fade=t=out:st={max(0.0, duration - 0.55):.3f}:d=0.55,"
        "format=yuv420p"
    )
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-framerate", str(fps), "-i", frame_path,
            "-t", f"{duration:.3f}", "-vf", zoom_filter, "-an",
            "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path,
        ],
        check=True,
    )
    return output_path



ENDING_CTA_TITLE = "感謝收聽《幣圈報報》｜別忘了按讚、訂閱、開啟小鈴鐺！"
ENDING_CTA_SUBTITLE = "留言告訴以太喵與比特汪，下一集你想看哪一顆幣？"

# 結尾語音訂閱 CTA（第七輪小修，驗收項目 8）：過去結尾口播只有
# 「感謝收看＋我們下次見」，訂閱 CTA 只出現在結尾卡文字。語音 CTA 約
# 15 字、口播約 3 秒，由 TTS 段落自然帶入字幕與時間軸（字幕事件由
# dialogues 生成，同步不需另外對齊）；貓狗輪流收尾的人設不變。
VOICE_SUBSCRIBE_CTA = "喜歡的話，記得按讚、訂閱，再開啟小鈴鐺喔！"
_SIGN_OFF_TOKENS = ("下次見", "下集見", "感謝收看", "感謝你的收看", "感謝收聽")
_CTA_TOKENS = ("訂閱", "小鈴鐺")


def ensure_voice_subscribe_cta(dialogues, *, laomo_follows=False):
    """確保結尾口播含語音訂閱 CTA；回傳新的 dialogues list（不改原 list）。

    - laomo_follows=True（劇本含 laomo_segment，老莫在主節目後、
      固定片尾前）：不插入 CTA 也不補告別句，交棒句後直接老莫，
      老莫「下次見」才是真結尾（Mo 2026-12-16 定版；晚間日報 v1
      老莫前出現訂閱 CTA 的硬傷根因）。本集不放訂閱 CTA。
    - 已有訂閱 CTA：原樣回傳。
    - 無收尾句：最後一句後補「感謝收看＋CTA」，另一位主持人說下次見。
    - 已有收尾但無 CTA：在最後一句的「我們下次見」前插入 CTA，
      或直接接在最後一句之後再補下次見。
    """
    result = [(role, str(text)) for role, text in (dialogues or [])]
    if not result or laomo_follows:
        return result
    tail_text = "".join(text for _, text in result[-3:])
    if any(token in tail_text for token in _CTA_TOKENS):
        return result
    final_role, final_text = result[-1]
    other_role = "男" if final_role in ("女", "F") else "女"
    if not any(token in final_text for token in _SIGN_OFF_TOKENS):
        closing = (
            "今天的《幣圈報報》就到這裡，感謝你的收看與陪伴！"
            + VOICE_SUBSCRIBE_CTA
        )
        result[-1] = (
            final_role,
            final_text.rstrip("。！？!? ") + "。" + closing,
        )
        result.append((other_role, "我們下次見！"))
        return result
    for farewell in ("我們下次見", "我們下集見", "下次見", "下集見"):
        if farewell in final_text:
            result[-1] = (
                final_role,
                final_text.replace(farewell, VOICE_SUBSCRIBE_CTA + farewell, 1),
            )
            return result
    result[-1] = (
        final_role,
        final_text.rstrip("。！？!? ") + "。" + VOICE_SUBSCRIBE_CTA,
    )
    result.append((other_role, "我們下次見！"))
    return result


def create_outro_frame(
    main_video_width,
    main_video_height,
    get_system_font_path,
    wrap_by_width,
    *,
    title=ENDING_CTA_TITLE,
    subtitle=ENDING_CTA_SUBTITLE,
    avatar_path="avatar.png",
    background="#090d16",
    border="#fbbf24",
    title_color="#f8fafc",
    subtitle_color="#fbbf24",
    avatar_size=None,
    avatar_position=None,
    title_font_size=None,
    subtitle_font_size=None,
    title_y=None,
    subtitle_y=None,
    title_line_gap=None,
    subtitle_line_gap=None,
    safe_width=None,
    panels=(),
    output_path="outro_frame.png",
):
    """依共用品牌規則繪製片尾；各節目可調整文案與版型，不必複製繪圖流程。"""
    from PIL import Image, ImageDraw, ImageFont

    width, height = int(main_video_width), int(main_video_height)
    fp = get_system_font_path()
    scale = min(width / 1920.0, height / 1080.0)
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    inset = max(12, int(30 * scale))
    draw.rectangle((inset, inset, width - inset, height - inset), outline=border, width=max(2, int(6 * scale)))

    avatar_size = avatar_size or int(440 * scale)
    # 2026-12-13：logo 預設 y 從 28 改為金框下方。舊值 28 與頂部金框
    # （inset=30、線寬 6，約 y=27–33）重疊，logo 的不透明黑底把頂部金框
    # 中央 440px（x=740–1179）壓出缺口。改為 inset 下方留 18px 空隙。
    if avatar_position is None:
        avatar_position = ((width - avatar_size) // 2, inset + max(8, int(18 * scale)))
    if avatar_path and os.path.exists(avatar_path):
        with Image.open(avatar_path) as avatar:
            image.paste(
                avatar.convert("RGB").resize((avatar_size, avatar_size), Image.Resampling.LANCZOS),
                avatar_position,
            )

    draw = ImageDraw.Draw(image)
    title_font = ImageFont.truetype(fp, int(title_font_size or 60 * scale))
    subtitle_font = ImageFont.truetype(fp, int(subtitle_font_size or 42 * scale))
    max_width = int(safe_width or 1740 * scale)
    title_lines = wrap_by_width(draw, title, title_font, max_width)
    title_y = int(title_y if title_y is not None else 520 * scale)
    title_gap = int(title_line_gap or 75 * scale)
    for index, line in enumerate(title_lines):
        bounds = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bounds[2] - bounds[0])) // 2, title_y + index * title_gap),
                  line, fill=title_color, font=title_font)

    subtitle_lines = wrap_by_width(draw, subtitle, subtitle_font, max_width)
    subtitle_y = int(subtitle_y if subtitle_y is not None else 675 * scale)
    subtitle_gap = int(subtitle_line_gap or 57 * scale)
    for index, line in enumerate(subtitle_lines):
        bounds = draw.textbbox((0, 0), line, font=subtitle_font)
        draw.text(((width - (bounds[2] - bounds[0])) // 2, subtitle_y + index * subtitle_gap),
                  line, fill=subtitle_color, font=subtitle_font)

    if panels:
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        for panel in panels:
            rectangle = tuple(int(value * scale) for value in panel["rectangle"])
            fill = tuple(panel.get("fill", (5, 8, 18, 185)))
            outline = tuple(panel.get("outline", (251, 191, 36, 210)))
            overlay_draw.rounded_rectangle(
                rectangle, radius=max(4, int(panel.get("radius", 18) * scale)),
                fill=fill, outline=outline, width=max(1, int(panel.get("width", 4) * scale)),
            )
        image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(image)
        for panel in panels:
            panel_text = str(panel.get("text") or "").strip()
            if not panel_text:
                continue
            left, top, right, bottom = tuple(int(value * scale) for value in panel["rectangle"])
            panel_font_size = max(1, int(panel.get("font_size", 36) * scale))
            panel_font = ImageFont.truetype(fp, panel_font_size)
            panel_lines = wrap_by_width(
                draw, panel_text, panel_font,
                max(1, right - left - int(48 * scale)),
            )
            line_gap = int(panel.get("line_gap", 44) * scale)
            total_height = max(0, len(panel_lines) - 1) * line_gap + panel_font_size
            text_y = top + max(0, (bottom - top - total_height) // 2)
            for line_index, line in enumerate(panel_lines):
                bounds = draw.textbbox((0, 0), line, font=panel_font)
                text_x = left + (right - left - (bounds[2] - bounds[0])) // 2
                draw.text(
                    (text_x, text_y + line_index * line_gap), line,
                    fill=panel.get("text_color", title_color), font=panel_font,
                )

    image.save(output_path)
    return output_path


def create_outro_video(outro_duration, main_video_width, main_video_height, video_fps, video_crf):
    """以統一編碼、淡入淡出與輸出規格產生片尾影片。"""
    duration = max(0.1, float(outro_duration))
    fade_in_duration = min(1.0, duration)
    fade_out_duration = min(2.0, duration)
    fade_out_start = max(0.0, duration - fade_out_duration)
    video_filter = (
        f"scale={int(main_video_width)}:{int(main_video_height)}:flags=lanczos,"
        f"scale={int(main_video_width)}:{int(main_video_height)}:flags=lanczos,setsar=1,"
        f"drawbox=x='-iw*0.2+(iw*1.2)*t/{duration:.4f}':y=0:w='iw*0.16':h=ih:color=0x38bdf8@0.08:t=fill,"
        f"fps={video_fps},"
        f"fade=t=in:st=0:d={fade_in_duration:g},"
        f"fade=t=out:st={fade_out_start:g}:d={fade_out_duration:g},"
        "format=yuv420p"
    )
    os.makedirs("assets/branding", exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loop", "1", "-framerate", str(video_fps),
            "-i", "outro_frame.png", "-t", f"{duration:g}",
            "-vf", video_filter,
            "-an", "-r", str(video_fps), "-c:v", "libx264",
            "-preset", "medium", "-crf", str(video_crf),
            "-pix_fmt", "yuv420p", "outro.mp4",
        ],
        check=True,
    )
    if os.path.isfile("outro.mp4"):
        import shutil
        shutil.copy2("outro.mp4", "assets/branding/main_outro.mp4")




def probe_media_duration(path, *, ffprobe="ffprobe"):
    """以 ffprobe 取得媒體實際秒數，禁止用設定值猜測時間軸。"""
    value = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ]
    ).decode().strip()
    duration = float(value)
    if duration <= 0:
        raise RuntimeError(f"媒體長度無效：{path}")
    return duration


def probe_video_frame_count(path, *, ffprobe="ffprobe"):
    """取得可解碼影片影格數，供循環動畫建立正確 loop 長度。"""
    value = subprocess.check_output(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-count_frames", "-show_entries", "stream=nb_read_frames",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ]
    ).decode().strip()
    count = int(value or 0)
    if count <= 0:
        raise RuntimeError(f"影片沒有可解碼影格：{path}")
    return count


def prepare_intro_audio(
    source_path="info.mp3",
    output_path="intro_cut.mp3",
    *,
    target_duration=15.0,
    fade_duration=1.5,
    sample_rate=24000,
    channels=1,
    bitrate="64k",
    loop_source=False,
    ffmpeg="ffmpeg",
):
    """統一裁切／補足片頭音訊、淡出及輸出格式，回傳實際輸出秒數。"""
    duration = float(target_duration)
    if duration <= 0:
        raise ValueError("片頭音訊目標長度必須大於 0。")
    source_duration = probe_media_duration(source_path)
    fade = min(max(0.0, float(fade_duration)), duration, duration if loop_source else source_duration)
    fade_start = max(0.0, duration - fade) if loop_source else max(
        0.0, min(duration - fade, source_duration - fade)
    )
    audio_filters = []
    if fade > 0:
        audio_filters.append(f"afade=t=out:st={fade_start:.3f}:d={fade:.3f}")
    audio_filters.append(f"apad=whole_dur={duration:g}")
    input_loop_args = ["-stream_loop", "-1"] if loop_source else []
    subprocess.run(
        [
            ffmpeg, "-y", *input_loop_args, "-i", source_path, "-t", f"{duration:g}",
            "-af", ",".join(audio_filters),
            "-ar", str(sample_rate), "-ac", str(channels),
            "-c:a", "libmp3lame", "-b:a", str(bitrate), output_path,
        ],
        check=True,
    )
    actual_duration = probe_media_duration(output_path)
    if output_path == "intro_cut.mp3" and os.path.isfile(output_path):
        os.makedirs("assets/branding", exist_ok=True)
        import shutil
        shutil.copy2(output_path, "assets/branding/main_intro_theme.mp3")
    return actual_duration



# 片頭長度（Mo 2026-12-16 定版）：19.5 秒（Hook 3＋品牌 12＋導讀 4.5）
# 太長、觀眾沒耐心；5 秒版小樣 Mo 又嫌太短，定版總片頭 10 秒：
# 0–4 秒 Hook 卡（主標衝突數字／事實大字＋副標疑問／評論）、
# 4–10 秒貓狗品牌動畫＋音樂、10 秒進正文，導讀不再佔卡。
# 日報與喵懂幣圈／好書深潛等長片統一 10 秒，保持品牌一致。
# 品牌辨識（同一貓狗、同一音樂）與片尾不變。
# 開頭順序（Mo 2026-12-16 10:43）：hook 卡 → 幾秒重點內容說明
# （第一段旁白完整句）→ 插入 10 秒品牌片頭 → 簡報接著繼續，
# 重點段不重複。DAILY_INTRO_SECONDS 即插入的品牌片頭秒數。
HOOK_CARD_SECONDS = 4.0
DAILY_INTRO_SECONDS = 10.0
LONGFORM_INTRO_SECONDS = 10.0
BRAND_INTRO_SECONDS = 10.0
KEY_POINT_MIN_SECONDS = 8.0
KEY_POINT_MAX_SECONDS = 15.0
OPENING_ORDER = ("hook", "key_point", "transition", "brand_intro",
                 "resume", "briefing")

# 重點段→品牌片頭轉折（Mo 2026-12-16 12:23）：重點講完直接硬切
# 片頭太突兀，中間加一句貓狗過場台詞＋畫面推鏡淡出銜接。
# 台詞依當集主題輪替（seed 決定性選擇，同集重跑不換句、跨集
# 不罐頭），說話者取重點段最後一句的另一位主持接話。
OPENING_TRANSITION_LINES = (
    ("男", "好，數字都攤開了，{topic}我們從頭拆。"),
    ("女", "那{topic}到底怎麼回事，我們正式開始整理。"),
    ("男", "先別急著下結論，{topic}的證據一項一項看。"),
    ("女", "好，懸念留著，{topic}我們慢慢查帳。"),
    ("男", "汪，重點抓到了，接下來把{topic}講清楚。"),
    ("女", "喵，問題丟出來了，{topic}的答案在後面。"),
    ("男", "好戲在後頭，{topic}我們一層一層剝。"),
    ("女", "那我們就開始，{topic}從資金流向查起。"),
)
OPENING_TRANSITION_FALLBACKS = (
    ("男", "好，數字都攤開了，我們正式開始。"),
    ("女", "那我們就開始今天的整理。"),
    ("男", "先別急著下結論，證據一項一項看。"),
    ("女", "好，懸念留著，我們慢慢查帳。"),
    ("男", "汪，重點抓到了，接下來講清楚。"),
    ("女", "喵，問題丟出來了，答案在後面。"),
)


def pick_opening_transition(seed_text="", topic="", last_role=""):
    """選重點段→片頭過場台詞，回傳 (role, text)。

    topic 為短主題詞（≤8 字）時嵌入台詞讓每集不同；太長或空
    則用無主題版。last_role 給定時優先選另一位主持接話。
    seed 決定性雜湊：同集重跑同句、不同集輪替。
    """
    import hashlib
    topic = str(topic or "").strip(" ：:，,。！？!?")
    pool = OPENING_TRANSITION_LINES if 0 < len(topic) <= 8 \
        else OPENING_TRANSITION_FALLBACKS
    if last_role:
        other = [line for line in pool if line[0] != last_role]
        if other:
            pool = tuple(other)
    digest = hashlib.sha256(
        f"{seed_text}|{topic}".encode("utf-8")).hexdigest()
    role, template = pool[int(digest[:8], 16) % len(pool)]
    return role, template.format(topic=topic)


def opening_plan(segment_durations, brand_seconds=BRAND_INTRO_SECONDS,
                 transition_seconds=0.0, resume_seconds=0.0):
    """開頭結構單一來源：hook → 重點段 → 品牌片頭 → 簡報。

    重點段取開頭完整旁白句（不切半句），累計落在 8–15 秒；
    第一句已超過上限就只取第一句，全部句子加總不足下限就全取。
    回傳各段秒數、重點段句數與絕對時間錨點，供音訊／畫面／
    字幕／章節共用同一份偏移，喵懂／好書可套用同一順序原則。
    """
    durations = [float(d) for d in (segment_durations or []) if float(d) > 0]
    if not durations:
        raise ValueError("opening_plan 需要至少一句旁白秒數。")
    # 完整句累計最接近 12 秒者勝；優先落在 8–15 秒，略超上限
    # （≤17 秒）且更接近目標時仍取完整句，不切半句。
    candidates, running = [], 0.0
    for i, dur in enumerate(durations, 1):
        running += dur
        if running > KEY_POINT_MAX_SECONDS + 2.0 and i > 1:
            break
        candidates.append((i, running))
    in_range = [c for c in candidates
                if KEY_POINT_MIN_SECONDS <= c[1] <= KEY_POINT_MAX_SECONDS]
    count, total = min(in_range or candidates,
                       key=lambda c: (abs(c[1] - 12.0), c[0]))
    brand = float(brand_seconds)
    transition = max(0.0, float(transition_seconds or 0.0))
    resume = max(0.0, float(resume_seconds or 0.0))
    return {
        "order": OPENING_ORDER,
        "hook_seconds": HOOK_CARD_SECONDS,
        "key_point_seconds": round(total, 3),
        "key_point_segments": count,
        "transition_seconds": round(transition, 3),
        "resume_seconds": round(resume, 3),
        "brand_seconds": brand,
        "speech_start_seconds": HOOK_CARD_SECONDS,
        "transition_start_seconds": round(HOOK_CARD_SECONDS + total, 3),
        "brand_start_seconds": round(
            HOOK_CARD_SECONDS + total + transition, 3),
        "resume_start_seconds": round(
            HOOK_CARD_SECONDS + total + transition + brand, 3),
        "briefing_start_seconds": round(
            HOOK_CARD_SECONDS + total + transition + brand + resume, 3),
        "pre_briefing_seconds": round(
            HOOK_CARD_SECONDS + total + transition + brand + resume, 3),
    }


# 依優先序排列：具體資產/事件詞優先於泛稱。泛稱（美元、利率）不入列，
# 嵌入「{topic}我們從頭拆」會變無意義句（2026-12-22 審計 A8：
# 「美元的證據一項一項看」）。
_TRANSITION_TOPIC_WORDS = (
    "以太幣", "比特幣", "以太坊", "老錢包", "冷錢包", "穩定幣",
    "ETF", "槓桿", "爆倉", "礦工", "交易所", "聯準會", "黃金",
    "美股", "債券", "巨鯨", "資金流", "恐懼指數",
)


def extract_transition_topic(text):
    """從重點段文字抽短主題詞供過場台詞嵌入；抽不到回空字串。"""
    body = str(text or "")
    for word in _TRANSITION_TOPIC_WORDS:
        if word in body:
            return word
    return ""


TRANSITION_FADE_SECONDS = 0.8  # Mo 2026-12-16：0.4 秒太快，延長 2 倍
# 片頭→簡報接話淡入前置（Mo 2026-12-16 16:13）：淡出/淡入未完成
# 就卡字幕不合格。接話段先用這段時間把畫面淡入完成（無聲、無
# 字幕），之後才出聲＋字幕；renderer 音訊/字幕/畫面共用此常數。
RESUME_FADE_LEAD_SECONDS = 0.8
TRANSITION_ZOOM_AMOUNT = 0.05


def _extract_frame_at(ffmpeg, source_clip, at_seconds, frame_path):
    """抽指定秒數幀；at 落在 clip 尾端/EOF 時 ffmpeg 回 0 卻不產檔
    （run 49777953545：key_dur 恰在幕邊界，resume 抽幀無檔案，
    下一步 loop 圖才爆 No such file）。往前退抽最近可用幀，
    全部失敗才大聲 raise，不讓缺檔流到下一步。"""
    at = max(0.0, float(at_seconds))
    candidates = []
    for cand in (at, at - 0.1, at - 0.5, at - 1.0, 0.0):
        cand = round(max(0.0, cand), 3)
        if cand not in candidates:
            candidates.append(cand)
    for cand in candidates:
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{cand:.3f}",
             "-i", source_clip, "-frames:v", "1", frame_path],
            check=True)
        if os.path.isfile(frame_path) and os.path.getsize(frame_path) > 0:
            return frame_path
    raise RuntimeError(
        f"抽幀失敗：source={source_clip} at={at:.3f}s，"
        f"候選 {candidates} 皆無輸出檔案")


def make_opening_transition_clip(source_clip, at_seconds, duration,
                                 output_path, *, width=1920, height=1080,
                                 fps=30, ffmpeg="ffmpeg"):
    """重點段→片頭畫面轉場：取重點段末幀緩推＋尾段淡出。

    過場台詞播放期間畫面不硬切：末幀慢速推近（zoompan，
    smoothstep 緩入緩出）保持連續感，最後 0.8 秒平滑淡出
    到黑（Mo 2026-12-16：原 0.4 秒太快，延長約 2 倍，仍在
    過場台詞期間完成、不拖沓），品牌片頭隨後銜接。
    回傳 output_path。
    """
    duration = max(0.8, float(duration))
    frames = max(1, int(round(duration * fps)))
    fade = min(TRANSITION_FADE_SECONDS, duration * 0.5)
    fade_start = max(0.0, duration - fade)
    # smoothstep 推鏡：起訖速度慢、中段平穩，避免線性推鏡的機械感
    _p = f"(on/{frames})"
    vf = (
        f"scale={width * 2}:{height * 2},"
        f"zoompan=z='1+{TRANSITION_ZOOM_AMOUNT}*{_p}*{_p}*(3-2*{_p})'"
        f":d={frames}"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":s={width}x{height}:fps={fps},"
        f"fade=t=out:st={fade_start:.3f}:d={fade:.3f},format=yuv420p")
    # 先抽末幀成圖再 loop 推鏡；直接對影片加 -frames:v 1 會讓
    # 輸出只剩一幀、轉場被吃掉（2026-12-16 test run 實測）。
    frame_path = str(output_path) + ".frame.png"
    _extract_frame_at(ffmpeg, source_clip, at_seconds, frame_path)
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-loop", "1", "-i", frame_path,
         "-vf", vf, "-t", f"{duration:.3f}", "-r", str(fps),
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
         "-an", output_path], check=True)
    return output_path


def make_resume_clip(source_clip, at_seconds, duration, output_path, *,
                     width=1920, height=1080, fps=30, ffmpeg="ffmpeg"):
    """片頭→簡報接話畫面：簡報首幀淡入＋緩推（Mo 2026-12-16 15:50）。

    片頭結束不再硬切簡報突然念字幕：duration 含淡入前置
    RESUME_FADE_LEAD_SECONDS，畫面先由黑平滑淡入簡報首幀並
    完成，之後接話聲音與字幕才進來（Mo 2026-12-16 16:13：
    淡入未完就卡字幕不合格），接著簡報同畫面續播。
    """
    duration = max(0.8, float(duration))
    frames = max(1, int(round(duration * fps)))
    fade = min(RESUME_FADE_LEAD_SECONDS, duration)
    _p = f"(on/{frames})"
    vf = (
        f"scale={width * 2}:{height * 2},"
        f"zoompan=z='1.03-{TRANSITION_ZOOM_AMOUNT}*{_p}*{_p}*(3-2*{_p})'"
        f":d={frames}"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":s={width}x{height}:fps={fps},"
        f"fade=t=in:st=0:d={fade:.3f},format=yuv420p")
    frame_path = str(output_path) + ".frame.png"
    _extract_frame_at(ffmpeg, source_clip, at_seconds, frame_path)
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-loop", "1", "-i", frame_path,
         "-vf", vf, "-t", f"{duration:.3f}", "-r", str(fps),
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
         "-an", output_path], check=True)
    return output_path


def insert_clip_at_offset(clips, durations, offset, insert_path, *,
                          work_prefix="opening_split", ffmpeg="ffmpeg"):
    """把 insert_path 插進 clips 串流的 offset 秒處（簡報時間軸）。

    邊界落在某支 clip 中間時用 ffmpeg 切成前後兩段（重編碼保
    規格一致），重點段畫面不重複、後段接著播。回傳新 clip 清單。
    """
    offset = float(offset)
    result, cursor, inserted = [], 0.0, False
    for i, (clip, dur) in enumerate(zip(clips, durations)):
        dur = float(dur)
        if not inserted and cursor + dur > offset + 0.05:
            cut = offset - cursor
            if cut > 0.05:
                head = f"{work_prefix}_{i}_head.mp4"
                subprocess.run([ffmpeg, "-y", "-v", "error", "-i", clip,
                                "-t", f"{cut:.3f}", "-c:v", "libx264",
                                "-preset", "ultrafast", "-crf", "18",
                                "-pix_fmt", "yuv420p", "-an", head], check=True)
                result.append(head)
            result.append(insert_path)
            inserted = True
            tail = f"{work_prefix}_{i}_tail.mp4"
            subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", f"{cut:.3f}",
                            "-i", clip, "-c:v", "libx264", "-preset",
                            "ultrafast", "-crf", "18", "-pix_fmt",
                            "yuv420p", "-an", tail], check=True)
            result.append(tail)
        else:
            result.append(clip)
            if not inserted and abs(cursor + dur - offset) <= 0.05:
                result.append(insert_path)
                inserted = True
        cursor += dur
    if not inserted:
        result.append(insert_path)
    return result


def intro_plan(total_seconds):
    """片頭分段單一來源：回傳 {hook, brand, bridge, total} 秒數。

    Hook 永遠在最前面（先給衝突數字／結論），品牌閃現接著，
    導讀卡 bridge 一律 0（導讀改由正文第一句旁白帶過）。
    """
    total = float(total_seconds)
    if total <= HOOK_CARD_SECONDS:
        raise ValueError("片頭總長必須大於 Hook 卡秒數。")
    return {
        "hook_seconds": HOOK_CARD_SECONDS,
        "brand_seconds": total - HOOK_CARD_SECONDS,
        "bridge_seconds": 0.0,
        "total_seconds": total,
    }

# 片頭 Hook 卡報導定位句（CHANNEL_STANCE）：只改範本文字，不改片頭片尾
# 影片本身（總長、Hook 卡秒數、品牌動畫皆不變）。
HOOK_CARD_REPORTING_LINE = "以太喵 × 比特汪｜報導與整理公開研究新聞，不構成投資建議"



def split_hook_title(text):
    """Hook 兩段拆分：主標（事實）＋副標（疑問／評論）。

    支援「事實——疑問」「事實｜疑問」與「事實，疑問？」寫法；
    拆不出副標時回傳 (原文, "")，不硬湊。
    """
    raw = str(text or "").strip()
    for sep in ("——", "—", "｜", "|"):
        if sep in raw:
            main, _, sub = raw.partition(sep)
            if main.strip() and sub.strip():
                return main.strip(), sub.strip()
    match = re.match(r"^(.+?[！!])\s*(.+[？?])$", raw)
    if match:
        return match.group(1).rstrip("！!").strip(), match.group(2).strip()
    return raw, ""


def create_hook_card_frame(
    width,
    height,
    get_system_font_path,
    *,
    title,
    subtitle="",
    stat_line="",
    reporting_line=HOOK_CARD_REPORTING_LINE,
    title_font_size=None,
    stat_font_size=None,
    cat_avatar_path="cat_single.png",
    dog_avatar_path="dog_single.png",
    background="#090d16",
    border="#fbbf24",
    output_path="hook_card.png",
):
    """P0：前 3 秒全幅主標題卡。標題字高至少佔畫面高 12%，兩位主持人合併寬度
    超過畫面寬度三分之一，數據行直接放本集最強數字；品牌名只留小字在底部。

    第六輪：標題按實測寬度縮字級（下限 96px）保住單行，仍超寬才換兩行並
    壓縮間距；免責／品牌兩行移到金框內側實測留白處（舊值 reporting 0.885／
    brand 0.93 讓品牌行下緣壓到金框底線，見 run 49131675876 hook_card.png）；
    回傳的 audit 含實測幾何，任一重疊／溢出即 geometry_ok=False
    （render_intro_with_hook_card 會大聲失敗，不再靜默產出切字的卡）。
    """
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    width, height = int(width), int(height)
    title_font_size = int(title_font_size or max(130, height * 0.12))
    stat_font_size = int(stat_font_size or max(44, height * 0.045))
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    inset = max(12, int(width * 0.03))
    border_width = max(2, int(height * 0.006))
    draw.rectangle(
        (inset, inset, width - inset, height - inset),
        outline=border, width=border_width,
    )
    # 金框底線內側：PIL 矩形描邊向內畫，底線佔據
    # [height - inset - border_width, height - inset]。
    frame_inner_bottom = height - inset - border_width
    font_path = get_system_font_path()
    title_max_width = max(1, width - 2 * inset - 40)
    title_text = str(title)
    # 標題先求單行：按實測寬度縮字級（下限 96px）；仍超寬才接受換行。
    title_font = ImageFont.truetype(font_path, title_font_size)
    title_lines = _wrap_title_lines(draw, title_text, title_font, title_max_width)
    title_font_shrunk = False
    while (
        len(title_lines) == 1
        and title_lines
        and draw.textbbox((0, 0), title_lines[0], font=title_font)[2] > title_max_width
        and title_font_size > 96
    ):
        title_font_size = max(96, title_font_size - 2)
        title_font = ImageFont.truetype(font_path, title_font_size)
        title_lines = _wrap_title_lines(draw, title_text, title_font, title_max_width)
        title_font_shrunk = True
    title_measured_width = max(
        (draw.textbbox((0, 0), line, font=title_font)[2] for line in title_lines),
        default=0,
    )
    # 副標（Mo 2026-12-16 hook 公式）：疑問／評論小一號字放主標下方，
    # 按實測寬度縮字級保單行、不切字。
    subtitle_text = str(subtitle or "").strip()
    subtitle_font_size = int(max(40, height * 0.055))
    subtitle_font = ImageFont.truetype(font_path, subtitle_font_size)
    while (
        subtitle_text
        and draw.textbbox((0, 0), subtitle_text, font=subtitle_font)[2] > title_max_width
        and subtitle_font_size > 36
    ):
        subtitle_font_size = max(36, subtitle_font_size - 2)
        subtitle_font = ImageFont.truetype(font_path, subtitle_font_size)
    subtitle_measured_width = (
        draw.textbbox((0, 0), subtitle_text, font=subtitle_font)[2]
        if subtitle_text else 0
    )
    title_gap = int(title_font_size * 1.18)
    title_y = int(height * 0.16)
    title_bboxes = []
    for line_index, line in enumerate(title_lines):
        draw.text(
            (width // 2, title_y + line_index * title_gap),
            line, fill="#f8fafc", font=title_font, anchor="mm",
        )
        title_bboxes.append(draw.textbbox(
            (width // 2, title_y + line_index * title_gap),
            line, font=title_font, anchor="mm",
        ))
    # 底部兩行固定在金框內側實測留白處（舊值 reporting 0.885／brand 0.93
    # 讓品牌行下緣壓到金框底線）：reporting 底 951、brand 底 994，
    # 金框內側底 1017，兩行間 13px、品牌行與金框間 23px。
    reporting_y = int(height * 0.865)
    brand_y = int(height * 0.905)
    reporting_font = ImageFont.truetype(font_path, max(18, int(height * 0.026)))
    brand_font = ImageFont.truetype(font_path, max(20, int(height * 0.028)))
    stat_font = ImageFont.truetype(font_path, stat_font_size)
    avatar_size = max(1, int(min(height * 0.34, width * 0.18)))
    avatar_gap = max(1, int(width * 0.02))
    # 主持人合併寬度下限：兩頭像＋間距仍超過畫面寬三分之一。
    min_avatar_size = max(1, int((width / 3.0 - avatar_gap) / 2) + 1)
    gap_title_avatar = int(height * 0.05)
    gap_avatar_stat = int(height * 0.06)

    subtitle_y = (
        title_y + len(title_lines) * title_gap + int(height * 0.02)
        if subtitle_text else None
    )

    def _layout_positions():
        content_bottom = (
            subtitle_y + int(height * 0.045)
            if subtitle_y is not None
            else title_y + len(title_lines) * title_gap
        )
        avatar_y = content_bottom + gap_title_avatar
        stat_y = avatar_y + avatar_size + gap_avatar_stat
        return avatar_y, stat_y

    def _measure_bottom_boxes(avatar_y, stat_y):
        boxes = {}
        if stat_line:
            boxes["stat"] = draw.textbbox(
                (width // 2, stat_y), str(stat_line), font=stat_font, anchor="mm",
            )
        if reporting_line:
            boxes["reporting"] = draw.textbbox(
                (width // 2, reporting_y), str(reporting_line),
                font=reporting_font, anchor="mm",
            )
        boxes["brand"] = draw.textbbox(
            (width // 2, brand_y), "《幣圈報報》｜以太喵 × 比特汪",
            font=brand_font, anchor="mm",
        )
        return boxes

    avatar_y, stat_y = _layout_positions()
    bottom_boxes = _measure_bottom_boxes(avatar_y, stat_y)
    # 多行標題把 stat 行往下推、撞上免責行時，依序壓間距、縮頭像
    # （頭像不低於三分之一寬下限）；壓到底仍撞就由 geometry 驗收擋下。
    while (
        "stat" in bottom_boxes
        and "reporting" in bottom_boxes
        and bottom_boxes["stat"][3] > bottom_boxes["reporting"][1] - 8
        and (
            gap_title_avatar > int(height * 0.02)
            or gap_avatar_stat > int(height * 0.03)
            or avatar_size > min_avatar_size
        )
    ):
        if gap_title_avatar > int(height * 0.02):
            gap_title_avatar = max(int(height * 0.02), gap_title_avatar - 4)
        elif gap_avatar_stat > int(height * 0.03):
            gap_avatar_stat = max(int(height * 0.03), gap_avatar_stat - 4)
        elif avatar_size > min_avatar_size:
            avatar_size = max(min_avatar_size, avatar_size - 4)
        avatar_y, stat_y = _layout_positions()
        bottom_boxes = _measure_bottom_boxes(avatar_y, stat_y)
    group_width = avatar_size * 2 + avatar_gap
    avatar_xs = (
        (width - group_width) // 2,
        (width - group_width) // 2 + avatar_size + avatar_gap,
    )
    for avatar_path, avatar_x in (
        (cat_avatar_path, avatar_xs[0]),
        (dog_avatar_path, avatar_xs[1]),
    ):
        if not os.path.isfile(avatar_path):
            continue
        with Image.open(avatar_path) as source:
            avatar = ImageOps.fit(source.convert("RGBA"), (avatar_size, avatar_size))
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)
        avatar.putalpha(mask)
        image.paste(avatar, (avatar_x, avatar_y), avatar)
        draw.ellipse(
            (avatar_x, avatar_y, avatar_x + avatar_size - 1, avatar_y + avatar_size - 1),
            outline=border, width=max(3, int(height * 0.004)),
        )
    subtitle_bbox = None
    if subtitle_text:
        draw.text(
            (width // 2, subtitle_y), subtitle_text,
            fill="#fbbf24", font=subtitle_font, anchor="mm",
        )
        subtitle_bbox = draw.textbbox(
            (width // 2, subtitle_y), subtitle_text,
            font=subtitle_font, anchor="mm",
        )
    if stat_line:
        draw.text(
            (width // 2, stat_y), str(stat_line),
            fill="#fbbf24", font=stat_font, anchor="mm",
        )
    if reporting_line:
        draw.text(
            (width // 2, reporting_y), str(reporting_line),
            fill="#cbd5e1", font=reporting_font, anchor="mm",
        )
    draw.text(
        (width // 2, brand_y), "《幣圈報報》｜以太喵 × 比特汪",
        fill="#94a3b8", font=brand_font, anchor="mm",
    )
    image.save(output_path)
    # 實測幾何驗收：任一文字行溢出畫框、重疊或被金框切到即不通過。
    issues = []
    if "".join(title_lines) != title_text:
        issues.append("title_truncated_by_wrap")
    if title_measured_width > title_max_width:
        issues.append("title_overflows_frame")
    if subtitle_text and subtitle_measured_width > title_max_width:
        issues.append("subtitle_overflows_frame")
    for name, box in bottom_boxes.items():
        if box[0] < inset or box[2] > width - inset:
            issues.append(f"{name}_line_overflows_frame")
    if "stat" in bottom_boxes and "reporting" in bottom_boxes:
        if bottom_boxes["stat"][3] > bottom_boxes["reporting"][1] - 8:
            issues.append("stat_line_overlaps_reporting_line")
    if "reporting" in bottom_boxes:
        if bottom_boxes["reporting"][3] > bottom_boxes["brand"][1] - 8:
            issues.append("reporting_line_overlaps_brand_line")
    if bottom_boxes["brand"][3] > frame_inner_bottom - 8:
        issues.append("brand_line_cut_by_frame")
    named_boxes = [("title", box) for box in title_bboxes] + (
        [("subtitle", subtitle_bbox)] if subtitle_bbox else []
    ) + [
        (name, box) for name, box in bottom_boxes.items()
    ]
    for first in range(len(named_boxes)):
        for second in range(first + 1, len(named_boxes)):
            first_box = named_boxes[first][1]
            second_box = named_boxes[second][1]
            if (
                first_box[0] < second_box[2] - 4
                and second_box[0] < first_box[2] - 4
                and first_box[1] < second_box[3] - 4
                and second_box[1] < first_box[3] - 4
            ):
                issues.append(
                    f"text_overlap:{named_boxes[first][0]}:{named_boxes[second][0]}"
                )
    return output_path, {
        "title": str(title),
        "title_lines": list(title_lines),
        "title_font_size": title_font_size,
        "title_font_shrunk": title_font_shrunk,
        "title_measured_width_px": int(title_measured_width),
        "title_max_width_px": int(title_max_width),
        "title_fits_one_line": len(title_lines) == 1,
        "title_height_ratio": round(title_font_size / float(height), 3),
        "avatar_group_width_ratio": round(group_width / float(width), 3),
        "avatar_size_px": int(avatar_size),
        "subtitle": subtitle_text,
        "subtitle_font_size": subtitle_font_size if subtitle_text else None,
        "subtitle_bbox": list(subtitle_bbox) if subtitle_bbox else None,
        "stat_line": str(stat_line),
        "stat_line_bbox": (
            [int(value) for value in bottom_boxes["stat"]]
            if "stat" in bottom_boxes else None
        ),
        "reporting_line": str(reporting_line or ""),
        "reporting_line_bbox": (
            [int(value) for value in bottom_boxes["reporting"]]
            if "reporting" in bottom_boxes else None
        ),
        "brand_line_bbox": [int(value) for value in bottom_boxes["brand"]],
        "frame_inner_bottom_y": int(frame_inner_bottom),
        "brand_line_clear_of_frame": bool(
            bottom_boxes["brand"][3] <= frame_inner_bottom - 8
        ),
        "no_text_overlap": not any(
            issue.startswith("text_overlap") for issue in issues
        ),
        "geometry_ok": not issues,
        "geometry_issues": issues,
        "duration_seconds": HOOK_CARD_SECONDS,
    }


def build_intro_animation_filter(width, height, duration, fps, frame_count, *,
                                 box_width_ratio=0.34, box_height_ratio=0.55):
    """Create a proportional, contain-only intro overlay; source frames are never cropped."""
    width, height = int(width), int(height)
    duration, fps, frame_count = float(duration), int(fps), int(frame_count)
    if min(width, height, duration, fps, frame_count) <= 0 or min(box_width_ratio, box_height_ratio) <= 0:
        raise ValueError("片頭合成尺寸、長度、FPS 與影格數都必須大於 0。")
    box = max(2, int(min(width * box_width_ratio, height * box_height_ratio)) // 2 * 2)
    x = max(0, ((width - box) // 2) // 2 * 2)
    y = max(0, int(height * 0.05) // 2 * 2)
    if x + box > width or y + box > height:
        raise ValueError("片頭動畫安全框超出影片畫布。")
    graph = (
        f"[1:v]setpts=PTS-STARTPTS,scale={box}:{box}:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad={box}:{box}:(ow-iw)/2:(oh-ih)/2:color=0x090d16,setsar=1,"
        "split=2[forward][backward];[backward]reverse,setpts=PTS-STARTPTS[reversed];"
        f"[forward][reversed]concat=n=2:v=1:a=0,loop=loop=-1:size={frame_count * 2}:start=0,"
        f"fps={fps},trim=duration={duration:.6f},setpts=PTS-STARTPTS[animation];"
        f"[0:v]scale={width}:{height}:flags=lanczos,setsar=1[base];"
        f"[base][animation]overlay={x}:{y}:shortest=1,"
        f"fade=t=out:st={max(0.0, duration - min(1.0, duration / 2)):.6f}:d={min(1.0, duration / 2):.6f},format=yuv420p[output]"
    )
    return graph, {"box": box, "x": x, "y": y}


def render_intro_video(
    input_args,
    filter_complex,
    output_label,
    output_path="intro.mp4",
    *,
    duration=15.0,
    fps=30,
    crf="18",
    preset="medium",
    ffmpeg="ffmpeg",
):
    """共用片頭 FFmpeg 輸出器；節目只提供視覺 filter graph 與輸入素材。"""
    duration = float(duration)
    if duration <= 0:
        raise ValueError("片頭影片長度必須大於 0。")
    command = [
        ffmpeg, "-y", *list(input_args),
        "-filter_complex", filter_complex,
        "-map", f"[{output_label}]",
        "-an", "-t", f"{duration:g}", "-r", str(fps),
        "-c:v", "libx264", "-preset", str(preset), "-crf", str(crf),
        "-pix_fmt", "yuv420p", output_path,
    ]
    subprocess.run(command, check=True)
    if output_path == "intro.mp4" and os.path.isfile(output_path):
        os.makedirs("assets/branding", exist_ok=True)
        import shutil
        shutil.copy2(output_path, "assets/branding/main_intro.mp4")
    return output_path


def render_intro_with_hook_card(
    *,
    width,
    height,
    get_system_font_path,
    hook_title,
    stat_line,
    hook_subtitle="",
    intro_input_args,
    intro_filter,
    duration=15.0,
    fps=30,
    crf="18",
    preset="medium",
    ffmpeg="ffmpeg",
    output_path="intro.mp4",
    reporting_line=HOOK_CARD_REPORTING_LINE,
):
    """片頭前 HOOK_CARD_SECONDS 秒是全幅 Hook 卡，之後接品牌閃現。

    duration 是片頭總長（日報與長片統一 10 秒）：Hook 卡 4 秒
    （主標事實大字＋副標 hook_subtitle 疑問／評論）+ 品牌動畫
    (duration - 4) 秒，兩段同規格再接合；導讀卡已取消。
    下游音訊／字幕／章節一律以同一個總長為錨點。
    """
    plan = intro_plan(duration)
    duration = plan["total_seconds"]
    if not hook_subtitle:
        hook_title, hook_subtitle = split_hook_title(hook_title)
    _, hook_audit = create_hook_card_frame(
        width, height, get_system_font_path,
        title=hook_title, subtitle=hook_subtitle, stat_line=stat_line,
        reporting_line=reporting_line,
        output_path="hook_card.png",
    )
    # Hook 卡版型驗收關卡（第六輪）：標題截斷／文字重疊／被金框切到時
    # 大聲失敗，不再靜默產出切字的卡；audit 寫進例外訊息供除錯。
    if not hook_audit.get("geometry_ok"):
        raise RuntimeError(
            "Hook 卡版型驗收失敗，拒絕渲染："
            + json.dumps(hook_audit, ensure_ascii=False)
        )
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-framerate", str(fps),
            "-i", "hook_card.png", "-t", f"{HOOK_CARD_SECONDS:.3f}",
            "-r", str(fps), "-c:v", "libx264", "-preset", str(preset),
            "-crf", str(crf), "-pix_fmt", "yuv420p", "hook_card.mp4",
        ],
        check=True,
    )
    render_intro_video(
        intro_input_args, intro_filter, "output", "intro_body.mp4",
        duration=duration - HOOK_CARD_SECONDS, fps=fps, crf=crf, preset=preset,
        ffmpeg=ffmpeg,
    )
    with open("intro_concat.txt", "w", encoding="utf-8") as concat_file:
        concat_file.write("file 'hook_card.mp4'\nfile 'intro_body.mp4'\n")
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", "intro_concat.txt",
            "-c", "copy", output_path,
        ],
        check=True,
    )
    if output_path == "intro.mp4" and os.path.isfile(output_path):
        os.makedirs("assets/branding", exist_ok=True)
        import shutil
        shutil.copy2(output_path, "assets/branding/main_intro.mp4")
    return output_path, dict(hook_audit, intro_duration_seconds=duration, **plan)


def _bed_leading_silence_seconds(bed_audio_path, *, ffmpeg="ffmpeg",
                                 noise_db=-40.0, max_offset=5.0):
    """量床音樂開頭淡入靜音長度（秒）。

    custom_bgm.mp3 前約 0.75 秒近靜音（0–0.5s 約 −61 dBFS），片尾若從
    0 秒取音，開頭 0.75 秒就是近靜音空隙（run 49131675876：Shorts
    7.87–8.6s 達 −66.5 dBFS，空隙 baked 在 short_outro.mp4 本身）。
    回傳第一段非靜音起點；量不到、無前導靜音或檔案缺失時回 0.0（舊行為）。
    """
    if not bed_audio_path or not os.path.isfile(bed_audio_path):
        return 0.0
    try:
        result = subprocess.run(
            [ffmpeg, "-nostdin", "-i", str(bed_audio_path),
             "-af", f"silencedetect=noise={float(noise_db):.1f}dB:d=0.05",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return 0.0
    output = (result.stderr or "") + (result.stdout or "")
    first_start = None
    first_end = None
    for line in output.splitlines():
        if "silence_start:" in line:
            try:
                first_start = float(line.rsplit("silence_start:", 1)[1].strip())
            except ValueError:
                first_start = None
        elif "silence_end:" in line and first_start is not None:
            try:
                first_end = float(
                    line.split("silence_end:", 1)[1].split("|")[0].strip()
                )
            except ValueError:
                first_end = None
            break
    if first_start is None or first_end is None:
        return 0.0
    if first_start > 0.05:
        return 0.0
    return max(0.0, min(float(first_end), float(max_offset)))


def create_short_outro_video(
    *,
    output_path="assets/branding/short_outro.mp4",
    frame_path="assets/branding/short_outro_frame.png",
    cat_avatar_path="cat_single.png",
    dog_avatar_path="dog_single.png",
    get_system_font_path=None,
    width=1080,
    height=1920,
    duration=3.0,
    fps=30,
    crf="22",
    ffmpeg="ffmpeg",
    bed_audio_path=None,
    bed_volume=0.25,
):
    """Build the reusable vertical Shorts end card from tracked mascot art.

    預設仍是靜音片尾（其他管線的舊行為不變）。傳 bed_audio_path 時，
    片尾改帶該音樂（截到 duration 秒、音量 bed_volume，預設 0.25 與
    主片墊音一致），不再是數位靜音——Daily Shorts run 49093969374 的
    11 秒靜音有一半來自這 3 秒靜音品牌片尾（2026-12-13 修復）。
    """
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(frame_path) or ".", exist_ok=True)
    image = Image.new("RGB", (int(width), int(height)), "#07101f")
    draw = ImageDraw.Draw(image)
    for y in range(int(height)):
        ratio = y / max(1, int(height))
        draw.line((0, y, int(width), y), fill=(7, int(16 + 12 * ratio), int(31 + 18 * ratio)))
    inset = int(width * 0.055)
    draw.rounded_rectangle(
        (inset, inset, int(width) - inset, int(height) - inset),
        radius=34, outline="#fbbf24", width=6,
    )

    avatar_size = int(width * 0.31)
    avatar_y = int(height * 0.19)
    gap = int(width * 0.045)
    positions = [
        (int(width / 2 - gap / 2 - avatar_size), avatar_y),
        (int(width / 2 + gap / 2), avatar_y),
    ]
    for path, position in ((cat_avatar_path, positions[0]), (dog_avatar_path, positions[1])):
        if not os.path.isfile(path):
            continue
        with Image.open(path) as source:
            avatar = ImageOps.fit(source.convert("RGBA"), (avatar_size, avatar_size))
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)
        avatar.putalpha(mask)
        image.paste(avatar, position, avatar)

    font_path = None
    if callable(get_system_font_path):
        try:
            font_path = get_system_font_path()
        except (RuntimeError, OSError):
            font_path = None
    if font_path and os.path.isfile(font_path):
        title_font = ImageFont.truetype(font_path, int(width * 0.075))
        body_font = ImageFont.truetype(font_path, int(width * 0.048))
    else:
        # The production image includes Noto Sans CJK. Keep the helper testable
        # in the lightweight CI profile, where only Latin fallback fonts exist.
        title = "WATCH THE FULL EPISODE"
        subtitle = "FOLLOW / SUBSCRIBE / DEEP DIVE"
        title_font = ImageFont.load_default()
        body_font = ImageFont.load_default()
    draw = ImageDraw.Draw(image)
    title = "完整分析看主片"
    subtitle = "追蹤訂閱《幣圈報報》"
    for text, font, y, fill in (
        (title, title_font, int(height * 0.55), "#f8fafc"),
        (subtitle, body_font, int(height * 0.64), "#fbbf24"),
    ):
        bounds = draw.textbbox((0, 0), text, font=font)
        draw.text(((int(width) - (bounds[2] - bounds[0])) // 2, y), text, fill=fill, font=font)

    image.save(frame_path)
    if bed_audio_path and os.path.isfile(bed_audio_path):
        # 床音樂開頭若有淡入靜音，片尾改從第一個可聞點取音（run
        # 49131675876：custom_bgm 前 0.75s 近靜音，結尾音樂須緊接口播，
        # 不得留近靜音空隙）。量不到時維持從 0 秒取音（舊行為）。
        bed_offset = _bed_leading_silence_seconds(bed_audio_path, ffmpeg=ffmpeg)
        if bed_offset > 0:
            print(
                f"[Shorts Outro] 床音樂開頭 {bed_offset:.2f}s 近靜音，"
                "片尾改從該處取音，避免結尾空隙。"
            )
        # 循環讀取再截到片尾長：即使傳入的音樂比片尾短也不會把片尾截短。
        # -ss 放在 -i 之前：每個循環都從可聞點起播，不是只跳過第一輪。
        audio_inputs = [
            "-stream_loop", "-1", "-ss", f"{bed_offset:.3f}",
            "-i", str(bed_audio_path),
        ]
        audio_filters = [
            f"[1:a]volume={float(bed_volume):.4f},atrim=0:{float(duration):.3f},"
            "aformat=sample_rates=48000:channel_layouts=stereo[a]"
        ]
        audio_map = ["-map", "[a]"]
    else:
        audio_inputs = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        audio_filters = []
        audio_map = ["-map", "1:a"]
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-framerate", str(fps), "-i", frame_path,
            *audio_inputs,
            "-t", f"{float(duration):.3f}",
            "-filter_complex",
            ";".join([
                f"[0:v]scale={int(width)}:{int(height)}:flags=lanczos,zoompan=z='min(zoom+0.0005,1.02)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={int(width)}x{int(height)}:fps={fps},drawbox=x='-iw*0.2+(iw*1.2)*t/{float(duration):.4f}':y=0:w='iw*0.16':h=ih:color=0x38bdf8@0.09:t=fill,fps={fps},format=yuv420p[v]",
                *audio_filters,
            ]),
            "-map", "[v]", *audio_map,
            "-r", str(fps), "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
            output_path,
        ],
        check=True,
    )
    return output_path


def normalize_short_audio_for_concat(
    input_path,
    output_path,
    *,
    sample_rate=48000,
    channels=2,
    bitrate="128k",
    ffmpeg="ffmpeg",
):
    """Normalize Shorts audio streams so silent outro MP4s concatenate reliably."""
    subprocess.run(
        [
            ffmpeg, "-y", "-i", input_path,
            "-map", "0:v:0", "-map", "0:a:0",
            "-c:v", "copy",
            "-af", f"aresample={int(sample_rate)}:async=1",
            "-ar", str(int(sample_rate)), "-ac", str(int(channels)),
            "-c:a", "aac", "-b:a", str(bitrate),
            "-movflags", "+faststart", output_path,
        ],
        check=True,
    )
    return output_path
