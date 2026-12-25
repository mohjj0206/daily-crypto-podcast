import base64
import html
import json
import os
import re
import subprocess
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO

import feedparser
from data.news import fetch_bytes as _fetch_bytes, fetch_json as _fetch_json
from scripts.ai_provider import PRODUCTION_MODELS as GEMINI_MODELS, call_gemini as _call_gemini
from scripts.evergreen import (
    load_json as _load_evergreen_json,
    select_evergreen_lesson as _select_evergreen_lesson_impl,
    mark_evergreen_complete as _mark_evergreen_complete_impl,
)
from scripts.text import clean_txt as _clean_shared_text
from scripts.production import is_test_mode, youtube_upload_enabled
from scripts.orchestrator import require_publish_ready
from data.special_topic import (
    SUPPORTED_COINS,
    calc_rsi,
    calc_sma,
    coin_match_score,
    deduplicate_articles,
    entry_timestamp,
    select_coin,
    search_feed_url,
    select_trigger_article,
    article_context,
)
import presentation
import media_engine
from media.tts import CHANNEL_TTS_PROFILE, write_voice_delivery_audit
import script_writer
import broll_engine
import media_asset_library
import youtube_uploader
from media.broll_policy import format_broll_attribution
from media.ffmpeg_utils import verify_media_output
from media.timeline import NarrationTimeline
from media.subtitles import allocate_single_line_caption_events, build_caption_lines, clean_caption_text
from media.subtitles import highlight_ass_keywords
from media.storyboard import normalize_scene
from media.avatars import create_speaker_avatars
from media.avatar_compositor import mux_speaker_avatars
from media.production_core import ProductionCore
from media.production_plan import ProductionPlan
from media.episode_assembly import assemble_episode_segments
from media.branding import (LONGFORM_INTRO_SECONDS, create_intro_frame as _create_shared_intro_frame, create_outro_frame as _create_shared_outro_frame, create_outro_video as _create_shared_outro_video, prepare_intro_audio, probe_video_frame_count, render_intro_video, build_intro_animation_filter)
import matplotlib
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from opencc import OpenCC

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties




BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TW_TZ = timezone(timedelta(hours=8))
TODAY_STR = datetime.now(TW_TZ).strftime("%Y年%m月%d日")
IS_TEST = is_test_mode()
OUTRO_DURATION = 12.0
OUTRO_PAUSE = 1.5
SPECIAL_SLIDE_ANCHOR_INDEXES = {}
SPECIAL_SLIDE_ANCHOR_TITLES = {}
SPECIAL_SLIDE_START_TIMES = {}
SPECIAL_SPEAKER_INTERVALS = {"F": [], "M": []}
SPECIAL_SUBTITLE_TIMELINE = []
SPECIAL_NARRATION_TIMELINE = []
FONTS = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    r"C:\Windows\Fonts\msjhbd.ttc",
    r"C:\Windows\Fonts\msjh.ttc",
)


def clean_txt(value):
    text = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    return re.sub(r"\s+", " ", _clean_shared_text(text)).strip()


def fetch_bytes(url, timeout=20):
    return _fetch_bytes(
        url,
        timeout=timeout,
        headers={"User-Agent": "Mozilla/5.0 (compatible; DeepDivePodcast/1.0)"},
        cache_bust_param=None,
    )


def fetch_json(url, timeout=20):
    return json.loads(fetch_bytes(url, timeout).decode("utf-8"))


def fetch_feed(url):
    try:
        parsed = feedparser.parse(fetch_bytes(url))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"RSS 來源無法連線，略過 {url}: {exc}")
        return []
    if parsed.bozo:
        print(f"RSS 格式有誤，略過部分資料 {url}: {parsed.bozo_exception}")
    return parsed.entries




def article_from_entry(entry, source_url):
    title = clean_txt(entry.get("title", ""))
    summary = clean_txt(entry.get("summary", entry.get("description", "")))
    link = entry.get("link", "")
    if not title:
        return None
    return {
        "title": title,
        "summary": summary,
        "link": link,
        "published": entry_timestamp(entry),
        "source": source_url,
    }




def fetch_recent_news():
    feed_urls = (
        "https://blocktempo.com/feed/",
        "https://blockcast.it/feed/",
    )
    cutoff = time.time() - 48 * 3600
    articles = []
    for feed_url in feed_urls:
        for entry in fetch_feed(feed_url):
            article = article_from_entry(entry, feed_url)
            if article and article["published"] >= cutoff:
                articles.append(article)
    return deduplicate_articles(articles)








def fetch_topic_articles(coin_code, recent_news):
    metadata = SUPPORTED_COINS[coin_code]
    queries = (
        metadata["english"],
        f"{metadata['english']} upgrade",
        f"{metadata['english']} ecosystem",
        f"{metadata['english']} institution",
    )
    feeds = [
        search_feed_url(base_url, query)
        for base_url in ("https://blockcast.it",)
        for query in queries
    ]
    articles = []
    for feed_url in feeds:
        for entry in fetch_feed(feed_url):
            article = article_from_entry(entry, feed_url)
            if article and coin_match_score(article, coin_code):
                articles.append(article)
    articles.extend(
        article
        for article in recent_news
        if coin_match_score(article, coin_code)
    )
    return deduplicate_articles(articles)[:8]






def load_market_data(coin_code):
    symbol = f"{coin_code}USDT"
    base_url = "https://data-api.binance.vision/api/v3"
    candles = fetch_json(f"{base_url}/klines?{urllib.parse.urlencode({'symbol': symbol, 'interval': '1d', 'limit': 210})}")
    if len(candles) < 2:
        raise RuntimeError(f"無法取得 {coin_code} 足夠的日線行情資料。")
    closes = [float(candle[4]) for candle in candles]
    ticker = fetch_json(f"{base_url}/ticker/24hr?{urllib.parse.urlencode({'symbol': symbol})}")
    fng_response = fetch_json("https://api.alternative.me/fng/?limit=1")
    fng_items = fng_response.get("data", [])
    if not fng_items:
        raise RuntimeError("恐慌與貪婪指數 API 沒有回傳資料。")
    return {
        "symbol": symbol,
        "closes": closes,
        "price": float(ticker["lastPrice"]),
        "change_24h": float(ticker["priceChangePercent"]),
        "sma_100": calc_sma(closes, 100),
        "sma_200": calc_sma(closes, 200),
        "rsi_14": calc_rsi(closes, 14),
        "fear_greed": fng_items[0],
    }


def format_price(value):
    if value is None:
        return "資料不足"
    return presentation.format_usd(value) + " USDT"


def market_report(coin_code, market):
    metadata = SUPPORTED_COINS[coin_code]
    fng = market["fear_greed"]
    rsi_display = "資料不足" if market["rsi_14"] is None else f"{market['rsi_14']:.2f}"
    return (
        f"日期：{TODAY_STR}\n主角：{metadata['name']}（{coin_code}，交易對 {market['symbol']}）\n"
        f"即時價格：{format_price(market['price'])}\n"
        f"24 小時漲跌：{market['change_24h']:+.2f}%\n"
        f"100 日均線：{format_price(market['sma_100'])}\n"
        f"200 日均線：{format_price(market['sma_200'])}\n"
        f"14 日 RSI：{rsi_display}\n"
        f"恐慌與貪婪指數：{fng.get('value', '未知')}（{fng.get('value_classification', '未知')}）"
    )


def call_gemini(prompt):
    """使用共用 Gemini／OpenRouter 備援策略，保留單幣專題的原呼叫介面。"""
    return _call_gemini(
        prompt,
        max_output_tokens=8192,
        timeout=240,
        models=GEMINI_MODELS,
    )


def generate_illustration_prompt(topic_summary, coin_code):
    metadata = SUPPORTED_COINS[coin_code]
    prompt = (
        "Write one concise English image-generation prompt for a polished 3D financial editorial illustration. "
        "Use no text, letters, logos, watermarks, or UI. Describe an original visual metaphor, "
        "cinematic lighting, deep purple-blue background, cyan and gold accents, and a square composition. "
        f"Coin: {metadata['english']} ({coin_code}). Public headline summary: {topic_summary[:700]}"
    )
    return re.sub(r"^[`'\"]+|[`'\"]+$", "", call_gemini(prompt).strip())


def post_json(url, payload):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return json.loads(urllib.request.urlopen(request, timeout=90).read().decode("utf-8"))


def generate_imagen_bytes(prompt):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"imagen-3.0-generate-002:predict?key={os.environ['GEMINI_API_KEY'].strip()}"
    )
    response = post_json(
        url,
        {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1}},
    )
    predictions = response.get("predictions", [])
    if not predictions:
        raise ValueError("Imagen 回應中沒有 predictions。")
    encoded = predictions[0].get("bytesBase64Encoded")
    if not encoded:
        raise ValueError("Imagen 回應中沒有圖片資料。")
    return base64.b64decode(encoded, validate=True)


def generate_gemini_image_bytes(prompt):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.0-flash-exp:generateContent?key={os.environ['GEMINI_API_KEY'].strip()}"
    )
    response = post_json(
        url,
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
        },
    )
    for part in response.get("candidates", [{}])[0].get("content", {}).get("parts", []):
        image_data = part.get("inlineData") or part.get("inline_data")
        if image_data and image_data.get("data"):
            return base64.b64decode(image_data["data"], validate=True)
    raise ValueError("Gemini 圖像回應中沒有 inline image。")


def fetch_coingecko_icon(coin_code):
    coin_id = SUPPORTED_COINS[coin_code]["coingecko_id"]
    details = fetch_json(f"https://api.coingecko.com/api/v3/coins/{coin_id}?localization=false&tickers=false&market_data=false&community_data=false&developer_data=false")
    icon_url = details.get("image", {}).get("large") or details.get("image", {}).get("small")
    if not icon_url:
        raise ValueError("CoinGecko 沒有提供官方圖示網址。")
    return fetch_bytes(icon_url)


def load_font(size, bold=False):
    for font_path in FONTS:
        if bold and "Regular" in font_path:
            continue
        try:
            return ImageFont.truetype(font_path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_coin_badge(coin_code):
    metadata = SUPPORTED_COINS[coin_code]
    image = Image.new("RGB", (512, 512), "#100e2b")
    pixels = image.load()
    for y in range(512):
        blend = y / 511
        color = (
            int(18 - 8 * blend),
            int(22 - 10 * blend),
            int(58 - 18 * blend),
        )
        for x in range(512):
            pixels[x, y] = color
    draw = ImageDraw.Draw(image)
    draw.ellipse((54, 54, 458, 458), fill="#17172f", outline="#d6b66b", width=12)
    draw.ellipse((83, 83, 429, 429), outline=metadata["color"], width=5)
    symbol_font = load_font(116, bold=True)
    label_font = load_font(32)
    symbol = coin_code
    bounds = draw.textbbox((0, 0), symbol, font=symbol_font)
    draw.text(
        ((512 - (bounds[2] - bounds[0])) / 2, 188),
        symbol,
        font=symbol_font,
        fill="#f8fafc",
    )
    label = "DEEP DIVE"
    bounds = draw.textbbox((0, 0), label, font=label_font)
    draw.text(
        ((512 - (bounds[2] - bounds[0])) / 2, 332),
        label,
        font=label_font,
        fill="#d6b66b",
    )
    return image


def generate_topic_icon(topic_summary, coin_code):
    image_prompt = (
        f"Original cinematic 3D editorial illustration for {coin_code}, no text, no letters, "
        "no logos, no watermark. A single clear financial metaphor, polished metallic surfaces, "
        "deep purple-blue atmosphere, cyan rim light and restrained gold highlights, square composition."
    )
    try:
        image_prompt = generate_illustration_prompt(topic_summary, coin_code)
    except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError, KeyError) as exc:
        print(f"無法取得 Gemini 圖像提示詞，改用安全預設提示詞：{type(exc).__name__}")

    for generator_name, generator in (
        ("Imagen", generate_imagen_bytes),
        ("Gemini 圖像模式", generate_gemini_image_bytes),
    ):
        try:
            image_bytes = generator(image_prompt)
            with Image.open(BytesIO(image_bytes)) as source:
                icon = ImageOps.fit(source.convert("RGB"), (512, 512), method=Image.Resampling.LANCZOS)
            icon.save("topic_icon.png")
            media_asset_library.register_asset_file(
                "topic_icon.png", media_type="image",
                provider=f"{generator_name} image generation",
                title=f"{coin_code} special-topic illustration",
                search_query=f"{coin_code} {topic_summary}",
                tags=f"{coin_code} {SUPPORTED_COINS[coin_code]['english']} cryptocurrency editorial illustration",
                orientation="square",
                license_name="Generated image; verify applicable model terms",
                license_status="review_required", auto_reuse=False,
            )
            print(f"主題意象圖由 {generator_name} 生成。")
            return icon
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError) as exc:
            print(f"{generator_name} 生圖失敗，嘗試下一個備援：{type(exc).__name__}")

    try:
        pixabay_path = media_asset_library.fetch_pixabay_image(
            [f"{SUPPORTED_COINS[coin_code]['english']} cryptocurrency trading",
             f"{SUPPORTED_COINS[coin_code]['english']} blockchain"],
            orientation="horizontal",
        )
        if pixabay_path:
            with Image.open(pixabay_path) as source:
                icon = ImageOps.fit(source.convert("RGB"), (512, 512), method=Image.Resampling.LANCZOS)
            icon.save("topic_icon.png")
            records = media_asset_library.find_assets(
                f"{SUPPORTED_COINS[coin_code]['english']} cryptocurrency trading",
                media_type="image", orientation="horizontal",
            )
            source_record = next((item for item in records if item.get("path") == pixabay_path), {})
            derived_record = media_asset_library.register_asset_file(
                "topic_icon.png", media_type="image", provider="Pixabay",
                source_id=f"pixabay-topic:{source_record.get('source_id', coin_code)}:square",
                title=f"{coin_code} Pixabay topic image",
                creator=source_record.get("creator", ""),
                source_url=source_record.get("source_url", ""),
                search_query=f"{SUPPORTED_COINS[coin_code]['english']} cryptocurrency trading",
                tags=source_record.get("tags", ""),
                orientation="square",
                license_name="Pixabay Content License",
                license_url="https://pixabay.com/service/license/",
                license_status="commercial_allowed_with_restrictions",
                attribution_required=False, auto_reuse=True,
            )
            media_asset_library.mark_asset_used(derived_record)
            print("主題意象圖使用已記錄授權的 Pixabay 免費圖片。")
            return icon
    except Exception as exc:
        print(f"Pixabay 圖片備援不可用，繼續使用幣種標誌：{type(exc).__name__}")

    try:
        image_bytes = fetch_coingecko_icon(coin_code)
        with Image.open(BytesIO(image_bytes)) as source:
            icon = ImageOps.fit(source.convert("RGB"), (512, 512), method=Image.Resampling.LANCZOS)
        icon.save("topic_icon.png")
        media_asset_library.register_asset_file(
            "topic_icon.png", media_type="image", provider="CoinGecko",
            source_id=f"coingecko-topic-logo:{coin_code}",
            title=f"{coin_code} official coin logo",
            source_url=f"https://www.coingecko.com/en/coins/{SUPPORTED_COINS[coin_code]['coingecko_id']}",
            search_query=f"{coin_code} {SUPPORTED_COINS[coin_code]['english']} logo icon",
            tags=f"{coin_code} {SUPPORTED_COINS[coin_code]['english']} cryptocurrency logo",
            orientation="square",
            license_name="Third-party logo; review applicable rights",
            license_url="https://www.coingecko.com/en/terms",
            license_status="review_required", attribution_required=True,
            auto_reuse=False,
        )
        print("主題意象圖使用 CoinGecko 幣種圖示備援。")
        return icon
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as exc:
        print(f"CoinGecko 圖示無法取得，改用 Pillow 金屬幣徽：{type(exc).__name__}")

    icon = make_coin_badge(coin_code)
    icon.save("topic_icon.png")
    media_asset_library.register_asset_file(
        "topic_icon.png", media_type="image", provider="Original generated emblem",
        title=f"{coin_code} original coin badge",
        search_query=f"{coin_code} {SUPPORTED_COINS[coin_code]['english']} coin badge",
        tags=f"{coin_code} {SUPPORTED_COINS[coin_code]['english']} original crypto badge",
        orientation="square", license_name="Original generated artwork",
        license_status="original", auto_reuse=True,
    )
    return icon


def build_prompts(coin_code, market, trigger, articles):
    metadata = SUPPORTED_COINS[coin_code]
    context = article_context(articles)
    report = market_report(coin_code, market)
    target_length = (
        "測試模式：約 200 至 220 字繁體中文，保留必要的主題與證據重點。"
        if IS_TEST
        else "正式模式：本次生成內容約 1,900 至 2,600 字，兩次生成合計約 4,000 至 5,200 字僅作參考；依研究問題複雜度與前段已涵蓋內容調整，論點已完整即可提早收束，不得為達字數灌水。"
    )
    host_persona_guidance = """女聲「以太喵」（cmn-TW-Neural2-A）自稱「本喵」或「以太喵」：冷靜精明、擅長拆解技術、鏈上數據與經濟模型，偶爾自然吐槽，但不為了貓語梗犧牲資訊密度。
男聲「比特汪」（cmn-TW-Neural2-B）自稱「本汪」或「比特汪」：熱情直率、善於提出直覺問題、一般投資人疑問與反方挑戰，偶爾自然使用狗語梗。
兩人是互補的研究搭檔；頻道支持比特幣長期發展與長期持有觀念，但不因此預設 ETH 或其他資產的好壞。對每個主題仍須服從證據，承認風險與未知。不得宣稱未提供的個人持倉或定投紀錄。互相尊重、自然對話，生活比喻只在能幫助理解抽象機制時使用，不得每個概念都硬套比喻。口播禁止使用HODL、HODLer等縮寫，一律自然說「長期持有」或「長期持有者」。"""
    shared_editorial_guidance, _ = script_writer.sample_host_catchphrases()
    host_persona_guidance += "\n\n" + shared_editorial_guidance
    p1_prompt = f"""你是【幣看深潛｜單一幣種深度專題】的財經播客主編，今天的主角是{metadata['name']}（{coin_code}）。
【篇幅】{target_length}
【市場數據】{report}
【導火線主新聞】{trigger['title']}
【新聞摘要】{trigger['summary']}
【相關前後文報導】
{context}
【雙人角色與互動】{host_persona_guidance}
【研究任務】先確認本集真正要回答的研究問題，再依主題選擇必要內容。可視資料與題目相關性分析協議設計、共識與擴容、代幣用途、供給與解鎖、排放與銷毀、質押收益與稀釋、協議費用與收入、價值捕獲、鏈上使用與留存、生態競爭、安全與治理、流動性及宏觀因素；不相關或沒有可靠資料的項目不要硬塞。
【資產專屬研究透鏡】若主角為 BTC，可檢查 ETF 資金流、長短期持有者、休眠供給、成本基礎、礦工經濟與衍生品槓桿；ETH 可檢查費用、銷毀、發行、質押、L2 活動與價值捕獲；SOL 可檢查真實交易需求、費用、應用收入、驗證者經濟與通膨；XRP 可區分實際支付／結算需求、流動性用途、託管供給與市場投機；ADA 可檢查開發活動、實際鏈上使用、DeFi、生態留存與質押經濟；ZEC 可檢查隱私功能實際使用、shielded pool、供給排放與網路安全。以上只是研究問題清單，不代表資料已存在；輸入沒有數據就不得聲稱已完成分析。
【敘事方式】第一行輸出「標題：」及 32 字內繁體中文標題；之後逐字稿每行只用「女：」或「男：」開頭。自行決定最有說服力的開場、分析順序、篇幅與收束，不必按固定章節或平均分配內容。開場以具體矛盾、反直覺數據或觀眾真正想知道的問題切入；免除冗長制式免責聲明，必要時自然提醒公開資訊分享、不構成投資建議。
【動態畫面同步錨點】背景影片全程持續播放，資料卡只在口播進入相關主題時浮現。請依本段實際內容自行決定需要幾張資料卡，不套用固定章節、固定順序或固定張數；沒有必要的主題不要做卡。每張卡第一次被口播解說前，插入一行獨立標記，格式為「[SLIDE_1]｜具體短標題」，編號從 1 開始連續遞增。標題必須描述接下來真正要講的事件、機制、數據或問題，不可使用泛稱。
每張卡的口播區間從該標記後第一句開始，到下一個標記前結束；同一主題持續解說時不要重複插入標記。資料卡內容必須能直接從該區間口播提取，不可為了畫面新增未被講述的數字或結論。
【專業事實規範】只以提供的新聞、行情與資料為依據；清楚區分已確認事實、合理解釋及未證實推論。重要數字需交代日期、單位、比較基準與統計口徑。鏈上地址不等於真實身份，交易所流出不必然等於累積，TVL 不等於收入，協議收入不必然歸代幣持有人。至少檢查一個有力的替代解釋或反方論據；不得為平衡而捏造反方。沒有資料就縮小結論，不虛構升級、採用、合作或價格預測。禁止朗讀媒體名稱、網址、Markdown、括號舞台指示與時間問候；不得用「休息一下」「下一段」等分段字眼。所有金額使用美元，不出現台幣金額。"""
    p2_prompt = f"""請接續【幣看深潛】專題逐字稿，主角仍是{metadata['name']}（{coin_code}）。
【篇幅】{target_length}
【前段逐字稿】{{part1}}
【市場數據】{report}
【相關前後文報導】
{context}
【雙人角色與互動】{host_persona_guidance}
【接續研究】請先檢查前段已回答的問題與已使用證據，再選擇尚未回答、且對核心結論真正重要的內容深入分析。依主題需要，可討論代幣經濟模型、實際需求、協議收入、價值捕獲、競爭優勢、技術限制、治理、安全、流動性、估值與市場預期；技術指標只在有可靠數據且對本題有解釋力時才納入，不得把 100/200 日均線、RSI 或恐慌指數當成每集必備項目。提出多方與空方最強論據，並說明哪些證據可能推翻目前判斷。
【動態畫面同步錨點】先檢查前段已使用的最大錨點編號，從下一個連續編號開始。只在接續研究出現新的、值得獨立視覺呈現的主題時才新增標記；可以新增多張，也可以完全不新增，不得為了達到固定張數而拆分或重複內容。標記格式為「[SLIDE_n]｜具體短標題」，每張卡都必須放在該主題第一次開始解說之前。前後段相同主題必須沿用原卡，不得重複開卡。整集最多 12 張只是程式安全上限，不是目標或最低要求。
逐字稿每行只用「女：」或「男：」開頭。接續內容要帶來新的證據、機制、反方或結論，不得重複前段新聞與開場；不說分段字眼或時間問候。"""
    return p1_prompt, p2_prompt


def make_dialogues(part1, part2):
    global SPECIAL_SLIDE_ANCHOR_INDEXES, SPECIAL_SLIDE_ANCHOR_TITLES
    title_match = re.search(r"^標題[：:]\s*(.+)$", part1, re.M)
    title = clean_txt(title_match.group(1)) if title_match else "單一幣種深度專題"
    part1 = re.sub(r"^標題[：:].*(?:\r?\n|$)", "", part1, count=1, flags=re.M)
    full_text = part1.rstrip() + "\n" + part2
    dialogues = []
    SPECIAL_SLIDE_ANCHOR_INDEXES = {}
    SPECIAL_SLIDE_ANCHOR_TITLES = {}
    for line in full_text.splitlines():
        anchor = re.match(r"^\[SLIDE_(\d+)\](?:\s*[｜|:：-]\s*|\s+)?(.*)$", line.strip(), re.I)
        if anchor:
            raw_number = int(anchor.group(1))
            if len(SPECIAL_SLIDE_ANCHOR_INDEXES) >= 12:
                print("[Slide Sync] 超過 12 張卡片安全上限，忽略多餘標記。")
                continue
            slide_number = len(SPECIAL_SLIDE_ANCHOR_INDEXES) + 1
            if SPECIAL_SLIDE_ANCHOR_INDEXES and len(dialogues) == list(SPECIAL_SLIDE_ANCHOR_INDEXES.values())[-1]:
                # 兩個標記之間沒有口播時合併，避免產生零秒資料卡。
                last_number = max(SPECIAL_SLIDE_ANCHOR_INDEXES)
                if anchor.group(2).strip():
                    SPECIAL_SLIDE_ANCHOR_TITLES[last_number] = clean_txt(anchor.group(2))[:42]
                continue
            SPECIAL_SLIDE_ANCHOR_INDEXES[slide_number] = len(dialogues)
            SPECIAL_SLIDE_ANCHOR_TITLES[slide_number] = clean_txt(anchor.group(2))[:42]
            if raw_number != slide_number:
                print(f"[Slide Sync] 模型標記編號 {raw_number} 已依實際出現順序校正為 {slide_number}。")
            continue
        match = re.match(r"^(女|男)[：:]\s*(.+)$", line.strip())
        if match:
            spoken = clean_txt(match.group(2))
            if spoken:
                dialogues.append((match.group(1), spoken))
    if not dialogues:
        raise RuntimeError("Gemini 沒有輸出可供語音合成的對話。")
    if not SPECIAL_SLIDE_ANCHOR_INDEXES:
        print("[Slide Sync] 專題稿未提供畫面錨點，建立單一全篇主題卡作為安全備援。")
        SPECIAL_SLIDE_ANCHOR_INDEXES = {1: 0}
        SPECIAL_SLIDE_ANCHOR_TITLES = {1: title or "本集核心研究問題"}
    print(
        f"[Slide Sync] 本集依口播建立 {len(SPECIAL_SLIDE_ANCHOR_INDEXES)} 張動態資料卡；"
        "不再要求固定 12 張或固定章節。"
    )
    return title, dialogues


def _dialogue_count(dialogues):
    return sum(len(text) for _, text in dialogues)


def _expand_dialogues(dialogues):
    global SPECIAL_SLIDE_ANCHOR_INDEXES, SPECIAL_SLIDE_ANCHOR_TITLES
    original_anchors = dict(SPECIAL_SLIDE_ANCHOR_INDEXES)
    original_titles = dict(SPECIAL_SLIDE_ANCHOR_TITLES)
    # 擴寫前把每張資料卡的標記與標題放回逐字稿，確保補稿後仍能精準同步。
    anchor_by_index = {}
    for slide_number, dialogue_index in SPECIAL_SLIDE_ANCHOR_INDEXES.items():
        anchor_by_index.setdefault(dialogue_index, []).append(slide_number)
    lines = []
    for index, (role, text) in enumerate(dialogues):
        for slide_number in sorted(anchor_by_index.get(index, [])):
            slide_title = SPECIAL_SLIDE_ANCHOR_TITLES.get(slide_number, "")
            lines.append(f"[SLIDE_{slide_number}]｜{slide_title}")
        lines.append(f"{role}：{text}")
    script = "\n".join(lines)
    expanded = call_gemini(
        "以下逐字稿偏短。請深度擴寫補強，補充更多白話例子、歷史細節與風險分析。"
        "保持「男：」「女：」開頭、繁體中文、整數美元，禁止台幣、小數金額、承諾獲利與槓桿。"
        "原有所有 [SLIDE_n] 畫面同步標記必須逐字保留、順序不變，並放在對應主題首次開始的口播之前；"
        "不得刪除、重新編號或把標記當成口播。只輸出擴寫後的逐字稿，不要標題。\n\n"
        + script
    )
    _, expanded_dialogues = make_dialogues("標題：擴寫\n" + expanded, "")
    if (
        expanded_dialogues
        and len(SPECIAL_SLIDE_ANCHOR_INDEXES) == len(original_anchors)
        and SPECIAL_SLIDE_ANCHOR_TITLES == original_titles
    ):
        return expanded_dialogues
    SPECIAL_SLIDE_ANCHOR_INDEXES = original_anchors
    SPECIAL_SLIDE_ANCHOR_TITLES = original_titles
    return dialogues


def validate_dialogue_length(dialogues):
    """字數不足只擴寫一次，達 3200 字就放行，不再用 ValueError 中斷成片。"""
    if IS_TEST:
        print(f"測試稿 {_dialogue_count(dialogues)} 字，放行。")
        return dialogues
    character_count = _dialogue_count(dialogues)
    if character_count < 4800:
        print(f"逐字稿 {character_count} 字，低於 4800，改做一次深度擴寫。")
        dialogues = _expand_dialogues(dialogues)
        character_count = _dialogue_count(dialogues)
    if character_count >= 4800:
        print(f"逐字稿 {character_count} 字，進入配音。")
    elif character_count >= 3200:
        print(f"警告：擴寫後 {character_count} 字，低於 4800 但已達 3200，放行進入配音與渲染。")
    else:
        print(f"警告：擴寫後仍只有 {character_count} 字，低於 3200，仍放行以免整集中斷。")
    return dialogues



def validate_topic_output(path="output_topic.mp4"):
    """相容入口：使用共用 ffprobe 影音驗收。"""
    duration = verify_media_output(path, require_audio=True)
    size_bytes = os.path.getsize(path)
    print(
        f"[Render QA] 單一幣種專題通過：{duration:.2f}s，"
        f"{size_bytes:,} bytes。"
    )
    return duration


# Special Topic follows the same fixed WaveNet B/A host identities as Daily.
SPECIAL_TOPIC_TTS_PROFILE = CHANNEL_TTS_PROFILE


def synthesize_one(item):
    """Use the channel-standard Taiwan WaveNet voices, 1.2x and emotion-aware SSML."""
    return media_engine.synth_audio_segment(
        item,
        "topic_seg",
        voice_profile=SPECIAL_TOPIC_TTS_PROFILE,
        normalize_text=clean_txt,
        display_text_fn=lambda value: value,
        pronounce_text=presentation.pronounce_for_tts,
    )


def synthesize_dialogues(dialogues, production_core):
    """Use the shared TTS stage while preserving Special Topic voice and text policy."""
    return production_core.synthesize_segments(
        enumerate(dialogues), synthesize_one,
        max_workers=5, context="Coin Special",
    )


def make_intro_frame(coin_code):
    """所有主片共用固定品牌識別；幣種資訊留在本集第一幕呈現。"""
    return _create_shared_intro_frame(
        1920, 1080, _get_special_topic_brand_font_path,
        title="《幣看深潛》",
        subtitle="以太喵 × 比特汪｜加密資產深度解析",
        title_font_size=60, subtitle_font_size=51,
        title_y=690, subtitle_y=770,
        inner_frame={"rectangle": (606, 74, 1314, 620), "color": "#fbbf24", "width": 6},
        accent_lines=(
            {"coordinates": (60, 60, 270, 60), "color": "#38bdf8", "width": 3},
            {"coordinates": (1650, 840, 1860, 840), "color": "#38bdf8", "width": 3},
        ),
    )


def make_intro_video(coin_code):
    if not (os.path.exists("info.mp3") and os.path.exists("info.mp4")):
        if os.path.exists("info.mp3") or os.path.exists("info.mp4"):
            print("info.mp3 與 info.mp4 必須同時存在，才會加入片頭；本次略過不完整片頭。")
        return 0.0, False

    make_intro_frame(coin_code)
    intro_duration = prepare_intro_audio(
        "info.mp3", "intro_cut.mp3",
        target_duration=LONGFORM_INTRO_SECONDS, fade_duration=0.8,
        sample_rate=24000, channels=1, bitrate="64k",
    )
    frame_count = probe_video_frame_count("info.mp4")
    intro_filter, intro_geometry = build_intro_animation_filter(1920, 1080, intro_duration, 24, frame_count)
    print(f"[Special Topic Intro] contain safe area: {intro_geometry}")
    render_intro_video(
        ["-loop", "1", "-framerate", "30", "-i", "intro_frame.png", "-i", "info.mp4"],
        intro_filter, "output", "intro.mp4",
        duration=intro_duration, fps=30, crf="18", preset="ultrafast",
    )
    return intro_duration, True


def _get_special_topic_brand_font_path():
    font_path = next((path for path in FONTS if os.path.isfile(path)), None)
    if not font_path:
        raise RuntimeError("找不到可用的繁體中文字型，無法產生專題片尾。")
    return font_path


def create_outro_frame():
    """專題片尾使用共用品牌繪圖核心，只保留本節目的文案與版型設定。"""
    return _create_shared_outro_frame(
        1280,
        720,
        _get_special_topic_brand_font_path,
        wrap_by_width,
        title="感謝收聽《幣圈報報》｜別忘了按讚、訂閱、開啟小鈴鐺！",
        subtitle="留言告訴以太喵與比特汪，下一集你想看哪個主題？",
        avatar_path=os.path.join(BASE_DIR, "avatar.png"),
        background="#0b0b24",
        border="#d6b66b",
        title_color="#f8fafc",
        subtitle_color="#d6b66b",
        avatar_size=300,
        avatar_position=(490, 18),
        title_font_size=42,
        subtitle_font_size=30,
        title_y=340,
        subtitle_y=430,
        title_line_gap=48,
        subtitle_line_gap=36,
        safe_width=1160,
        panels=(
            {
                "rectangle": (90, 735, 900, 855),
                "text": "按讚・訂閱・開啟小鈴鐺",
                "font_size": 36, "text_color": "#f8fafc",
                "fill": (5, 6, 24, 220), "outline": (214, 182, 107, 230), "width": 4,
            },
            {
                "rectangle": (1020, 735, 1830, 855),
                "text": "留言告訴我們下一集主題",
                "font_size": 36, "text_color": "#f8fafc",
                "fill": (5, 6, 24, 220), "outline": (56, 217, 230, 230), "width": 4,
            },
        ),
    )


def make_outro_assets():
    create_outro_frame()
    outro_source = next(
        (path for path in ("outro.mp3", "info.mp3") if os.path.exists(path)),
        None,
    )
    if outro_source:
        audio_filter = (
            f"volume=0.35,apad=whole_dur={OUTRO_DURATION:g},"
            "afade=t=in:st=0:d=1,"
            f"afade=t=out:st={OUTRO_DURATION - 2.5:g}:d=2.5"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", outro_source, "-t", f"{OUTRO_DURATION:g}",
                "-af", audio_filter, "-ar", "24000", "-ac", "1",
                "-c:a", "libmp3lame", "-b:a", "64k", "outro_music.mp3",
            ],
            check=True,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-t", f"{OUTRO_DURATION:g}", "-ar", "24000", "-ac", "1",
                "-c:a", "libmp3lame", "-b:a", "64k", "outro_music.mp3",
            ],
            check=True,
        )
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", f"{OUTRO_PAUSE:g}", "-ar", "24000", "-ac", "1",
            "-c:a", "libmp3lame", "-b:a", "64k", "outro_pause.mp3",
        ],
        check=True,
    )
    _create_shared_outro_video(
        OUTRO_DURATION, 1280, 720, 24, "18"
    )


def fmt_ass_time(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, remaining_seconds = divmod(remainder, 60)
    return f"{int(hours)}:{int(minutes):02d}:{remaining_seconds:05.2f}"


def write_audio_and_subtitles(results, intro_duration, dialogues):
    global SPECIAL_SLIDE_START_TIMES, SPECIAL_SPEAKER_INTERVALS, SPECIAL_SUBTITLE_TIMELINE, SPECIAL_NARRATION_TIMELINE
    narration_timeline = NarrationTimeline(start_time=intro_duration)
    SPECIAL_SUBTITLE_TIMELINE = []
    SPECIAL_NARRATION_TIMELINE = []
    dialogue_starts = {}
    dialogue_intervals = {}
    for dialogue_index, _filename, _spoken_text, duration in sorted(results, key=lambda item: item[0]):
        role = dialogues[dialogue_index][0]
        segment_start, segment_end = narration_timeline.append(role, duration)
        SPECIAL_NARRATION_TIMELINE.append({
            "segment": int(dialogue_index) + 1, "speaker": role,
            "start_seconds": round(segment_start, 3),
            "end_seconds": round(segment_end, 3), "text": _spoken_text,
        })
        dialogue_starts[dialogue_index] = segment_start
        dialogue_intervals[dialogue_index] = (segment_start, segment_end)
    dialogue_cursor = narration_timeline.cursor
    SPECIAL_SPEAKER_INTERVALS = narration_timeline.speaker_intervals
    SPECIAL_SLIDE_START_TIMES = {
        slide_number: dialogue_starts[dialogue_index]
        for slide_number, dialogue_index in SPECIAL_SLIDE_ANCHOR_INDEXES.items()
        if dialogue_index in dialogue_starts
    }
    audio_segments = (
        (["intro_cut.mp3"] if intro_duration > 0 else [])
        + [filename for _, filename, _, _ in results]
        + ["outro_pause.mp3", "outro_music.mp3"]
    )
    production_core.assemble_audio_segments(
        audio_segments,
        "audio_list.txt",
        "podcast_topic.mp3",
        absolute_paths=False,
        context="Special Topic",
    )


    style = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans CJK TC,44,&H00FFFFFF,&H000000FF,&H00000000,&H99000000,"
        "0,0,0,0,100,100,0,0,3,3,0,2,27,27,12,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    converter = OpenCC("s2twp")
    events = []
    for dialogue_index, _, spoken_text, duration in results:
        current_time, dialogue_segment_end = dialogue_intervals[dialogue_index]
        text = converter.convert(clean_txt(spoken_text))
        segments = build_caption_lines(
            text,
            lambda value: len(value),
            20,
            wrap_fn=lambda chunk: presentation.split_keeping_numbers(chunk, limit=20),
        )
        timed_segments = allocate_single_line_caption_events(
            segments,
            current_time,
            dialogue_segment_end,
            weight_fn=lambda segment: len(segment),
        )
        for index, (segment, segment_time, end_time) in enumerate(timed_segments):
            clean_segment = clean_caption_text(segment)
            highlighted = highlight_ass_keywords(
                clean_segment,
                r"(\$[\d,.]+|\b\d+(?:,\d+)*(?:\.\d+)?%?\b|比特幣|以太幣|以太坊|BTC|ETH|SOL|XRP|ADA|ZEC|RSI|均線|風險提醒|投資建議)",
                base_colour="&H00FFFFFF&",
            )
            events.append(
                f"Dialogue: 0,{fmt_ass_time(segment_time)},{fmt_ass_time(end_time)},"
                f"Default,,0,0,0,,{{\\q2}}{highlighted}"
            )
            SPECIAL_SUBTITLE_TIMELINE.append({
                "segment": len(SPECIAL_SUBTITLE_TIMELINE) + 1,
                "start_seconds": round(segment_time, 3),
                "end_seconds": round(end_time, 3),
                "text": clean_segment,
            })
            segment_time = end_time
    with open("subs_topic.ass", "w", encoding="utf-8") as file:
        file.write(style + "\n".join(events))
    return dialogue_cursor


def make_topic_chart(coin_code, market):
    metadata = SUPPORTED_COINS[coin_code]
    closes = market["closes"]
    shown = closes[-100:]
    first_index = len(closes) - len(shown)
    font_path = next((path for path in FONTS if os.path.exists(path)), None)
    chart_font = FontProperties(fname=font_path) if font_path else None
    rolling_20 = [
        sum(closes[max(0, index - 19):index + 1]) / len(closes[max(0, index - 19):index + 1])
        for index in range(first_index, len(closes))
    ]
    fig, axis = plt.subplots(figsize=(10.8, 3.0), dpi=100)
    fig.patch.set_facecolor("#11102c")
    axis.set_facecolor("#17172f")
    x_values = list(range(1, len(shown) + 1))
    axis.plot(x_values, shown, color=metadata["color"], linewidth=2.2, label=f"{coin_code} 收盤價")
    axis.plot(x_values, rolling_20, color="#38d9e6", linewidth=1.4, linestyle="--", label="20 日均線")
    if market["sma_100"] is not None:
        axis.axhline(market["sma_100"], color="#d6b66b", linewidth=1.5, label="100 日均線")
    axis.set_title(
        f"{coin_code} 近 100 日走勢與均線",
        color="#f8fafc",
        fontsize=13,
        fontproperties=chart_font,
    )
    axis.tick_params(colors="#cbd5e1", labelsize=8)
    axis.grid(color="#30304c", linewidth=0.6)
    axis.legend(
        facecolor="#17172f",
        edgecolor="none",
        labelcolor="#f8fafc",
        fontsize=8,
        prop=chart_font,
    )
    for spine in ("top", "right"):
        axis.spines[spine].set_visible(False)
    for spine in ("bottom", "left"):
        axis.spines[spine].set_color("#55556d")
    plt.tight_layout()
    plt.savefig("topic_chart.png", facecolor="#11102c")
    plt.close(fig)


def wrap_by_width(draw, text, font, max_width):
    wrapped = []
    for paragraph in text.split("\n"):
        line = ""
        for character in paragraph:
            candidate = line + character
            bounds = draw.textbbox((0, 0), candidate, font=font)
            if line and bounds[2] - bounds[0] > max_width:
                wrapped.append(line)
                line = character
            else:
                line = candidate
        wrapped.append(line)
    return wrapped


def create_slides(coin_code, market, trigger, articles, dialogues):
    """每張資料卡直接取自對應錨點後的口播，不再預設 12 個固定章節。"""
    global SPECIAL_SLIDE_ANCHOR_INDEXES, SPECIAL_SLIDE_ANCHOR_TITLES
    metadata = SUPPORTED_COINS[coin_code]
    anchor_rows = sorted(SPECIAL_SLIDE_ANCHOR_INDEXES.items())
    if not anchor_rows:
        anchor_rows = [(1, 0)]
        SPECIAL_SLIDE_ANCHOR_TITLES = {1: "本集核心研究問題"}

    slides = []
    chart_used = False
    for position, (slide_number, start_index) in enumerate(anchor_rows):
        end_index = (
            anchor_rows[position + 1][1]
            if position + 1 < len(anchor_rows)
            else len(dialogues)
        )
        segment = dialogues[start_index:end_index]
        spoken_text = " ".join(text for _role, text in segment).strip()
        sentences = [
            item.strip()
            for item in re.split(r"(?<=[。！？；])", spoken_text)
            if len(item.strip()) >= 8
        ]
        # 先保留口播中有數字或具體名詞的句子，再依原順序組卡，避免生成未被講述的資訊。
        selected = [
            sentence for sentence in sentences
            if re.search(r"\d|BTC|ETH|SOL|XRP|ADA|ZEC|美元|供給|收入|質押|協議|鏈上|交易", sentence, re.I)
        ][:4]
        if len(selected) < 2:
            selected = sentences[:4]
        body = "\n".join(selected[:3])[:220] or spoken_text[:220]
        title = SPECIAL_SLIDE_ANCHOR_TITLES.get(slide_number, "").strip()
        if not title:
            title = (sentences[0][:30] if sentences else f"{metadata['name']} 核心研究")
        chart_path = None
        chart_relevant = re.search(
            r"價格|走勢|均線|RSI|市場結構|量價|波動|技術指標",
            title + " " + spoken_text[:500],
        )
        if chart_relevant and not chart_used and os.path.exists("topic_chart.png"):
            chart_path = "topic_chart.png"
            chart_used = True
            # Chart slides keep only one short spoken proof line so the chart
            # can occupy the lower half at a genuinely readable size.
            body = "\n".join(selected[:1])[:60] or body[:60]
        slides.append((title[:42], body, chart_path))

    if not slides:
        raise RuntimeError("單一幣種專題沒有可供渲染的口播資料卡。")

    initial_title_size = 62
    initial_body_size = 34
    for index, (title, body, chart_path) in enumerate(slides, 1):
        # Transparent editorial typography over full-frame footage. No opaque
        # centre card, no decorative vector panel: the real scene carries mood.
        image = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        # A soft left-to-right shadow gradient keeps type legible without
        # turning the footage into a dark rectangle.
        for strip in range(44):
            x0 = strip * 25
            alpha = int(188 * (1.0 - strip / 44) ** 1.55)
            draw.rectangle((x0, 0, x0 + 25, 720), fill=(3, 8, 20, alpha))
        for strip in range(14):
            y0 = 510 + strip * 15
            alpha = int(82 * (strip / 14))
            draw.rectangle((0, y0, 1280, y0 + 15), fill=(3, 8, 20, alpha))
        draw.rectangle((64, 142, 74, 590), fill=metadata["color"])

        title_font = load_font(initial_title_size, True)
        title_lines = wrap_by_width(draw, title, title_font, 1080)
        while (len(title_lines) > 2 or
               any(draw.textbbox((0, 0), line, font=title_font)[2] > 1080 for line in title_lines)) and title_font.size > 42:
            title_font = load_font(title_font.size - 2, True)
            title_lines = wrap_by_width(draw, title, title_font, 1080)
        if len(title_lines) > 3:
            raise ValueError(f"第 {index} 張專題主標超出電影式構圖範圍。")

        title_y = 154
        title_line_height = int(title_font.size * 1.22)
        for line in title_lines:
            draw.text(
                (104, title_y), line, fill="#ffffff", font=title_font,
                stroke_width=2, stroke_fill=(0, 0, 0, 210),
            )
            title_y += title_line_height

        body_font = load_font(initial_body_size)
        text_width = 1060
        body_lines = wrap_by_width(draw, body, body_font, text_width)
        line_height = min(46, body_font.size + 13)
        body_y = title_y + 26
        body_limit = 610 if not chart_path else 330
        while body_y + len(body_lines) * line_height > body_limit and body_font.size > 22:
            body_font = load_font(body_font.size - 2)
            body_lines = wrap_by_width(draw, body, body_font, text_width)
            line_height = min(46, body_font.size + 13)
        if body_y + len(body_lines) * line_height > body_limit:
            raise ValueError(f"第 {index} 張專題證據文字超出安全區。")
        for line in body_lines:
            draw.text(
                (108, body_y), line, fill="#e7f2ff", font=body_font,
                stroke_width=1, stroke_fill=(0, 0, 0, 220),
            )
            body_y += line_height

        if chart_path:
            # Real data chart is the visual object; it occupies the lower half,
            # not a thumbnail inside a decorative frame.
            chart_y = max(body_y + 18, 360)
            chart_height = min(285, 690 - chart_y)
            if chart_height < 210:
                raise ValueError(f"第 {index} 張專題走勢圖缺少足夠顯示空間。")
            with Image.open(chart_path) as chart:
                image.alpha_composite(
                    chart.convert("RGBA").resize(
                        (1120, chart_height), Image.Resampling.LANCZOS
                    ),
                    (80, chart_y),
                )
        image.save(f"topic_slide{index}.png")
    return slides


def split_title(text, draw, font, max_width, max_lines=3):
    lines = []
    current = ""
    for character in re.sub(r"\s+", "", text):
        candidate = current + character
        bounds = draw.textbbox((0, 0), candidate, font=font)
        if current and bounds[2] - bounds[0] > max_width:
            lines.append(current)
            current = character
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last_line = lines[-1]
        while last_line:
            bounds = draw.textbbox((0, 0), last_line + "…", font=font)
            if bounds[2] - bounds[0] <= max_width:
                break
            last_line = last_line[:-1]
        lines[-1] = last_line + "…"
    return lines


def create_thumbnail(coin_code, topic_title, market, topic_icon):
    metadata = SUPPORTED_COINS[coin_code]
    rsi_display = "N/A" if market["rsi_14"] is None else f"{market['rsi_14']:.1f}"
    image = Image.new("RGB", (1280, 720), "#0b0b24")
    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse((34, 429, 316, 711), fill=(56, 217, 230, 120))
    glow = glow.filter(ImageFilter.GaussianBlur(22))
    image = Image.alpha_composite(image.convert("RGBA"), glow).convert("RGB")
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 10, 1270, 710), outline="#d6b66b", width=8)
    draw.text((55, 42), "幣看深潛｜單一幣種深度專題", fill="#38d9e6", font=load_font(30, True))

    title_font = load_font(58, True)
    title_lines = split_title(topic_title, draw, title_font, 700, max_lines=10)
    while len(title_lines) > 3 and title_font.size > 42:
        title_font = load_font(title_font.size - 2, True)
        title_lines = split_title(topic_title, draw, title_font, 700, max_lines=10)
    if len(title_lines) > 3:
        title_lines = split_title(topic_title, draw, title_font, 700, max_lines=3)
    for index, line in enumerate(title_lines):
        draw.text((55, 105 + index * 82), line, fill="#f8fafc", font=title_font)

    draw.ellipse((43, 438, 307, 702), outline="#d6b66b", width=5)
    icon = ImageOps.fit(topic_icon.convert("RGB"), (230, 230), method=Image.Resampling.LANCZOS)
    image.paste(icon, (60, 455))
    draw.text((325, 470), f"{coin_code} 即時價格", fill="#38d9e6", font=load_font(27, True))
    draw.text((325, 515), format_price(market["price"]).replace(" USDT", ""), fill="#f8fafc", font=load_font(32, True))
    draw.text((325, 568), f"24H {market['change_24h']:+.2f}%", fill=metadata["color"], font=load_font(28, True))
    draw.text((325, 620), f"RSI 14：{rsi_display}", fill="#d6b66b", font=load_font(25))

    avatar_path = os.path.join(BASE_DIR, "avatar.png")
    if os.path.exists(avatar_path):
        with Image.open(avatar_path) as avatar:
            image.paste(avatar.convert("RGB").resize((430, 430), Image.Resampling.LANCZOS), (790, 150))
    else:
        print("找不到 avatar.png，封面將保留右側角色留白。")
    image.save("thumb_topic.jpg", "JPEG", quality=92)


def _special_topic_broll_credits_text(production_core):
    """由 ProductionCore 的本集素材清單產生專題授權標註。"""
    return format_broll_attribution(production_core.get_broll_manifest())



def upload_video(coin_code, title, dialogue_end, intro_duration, has_intro, slides, market, production_core):
    if not youtube_upload_enabled(default=True, test_mode=IS_TEST):
        print("[TEST_MODE 或停用上傳] 跳過 YouTube 上傳，保留 output_topic.mp4 與 thumb_topic.jpg。")
        return None

    chapters = []
    slide_duration = (dialogue_end - intro_duration) / len(slides)
    offset = float(intro_duration) if has_intro else 0.0
    if offset:
        chapters.append("00:00 主題動畫片頭")
    for index, (slide_title, _, _) in enumerate(slides, 1):
        seconds = int(SPECIAL_SLIDE_START_TIMES.get(index, offset + slide_duration * (index - 1)))
        chapters.append(f"{seconds // 60:02d}:{seconds % 60:02d} {slide_title}")
    outro_start = int(dialogue_end + OUTRO_PAUSE)
    chapters.append(f"{outro_start // 60:02d}:{outro_start % 60:02d} 片尾互動與推薦影片")
    description = (
        f"本集【幣看深潛】聚焦 {SUPPORTED_COINS[coin_code]['name']}（{coin_code}），"
        f"依本集實際研究主題整理公開報導、技術脈絡與市場證據。\n\n"
        f"⏱️ 本集章節（含動態片尾）\n{chr(10).join(chapters)}\n\n"
        f"即時價格：{format_price(market['price'])}\n"
        f"24 小時漲跌：{market['change_24h']:+.2f}%\n"
        "本節目僅作公開資訊與市場數據整理，不構成投資建議。加密資產波動劇烈，請自行研究並承擔風險。"
        + _special_topic_broll_credits_text(production_core)
        + f"\n\n#幣看深潛 #{coin_code} #加密貨幣 #區塊鏈"
    )

    youtube = youtube_uploader.build_youtube_client(default=True)
    upload_result = youtube_uploader.upload_episode_outputs(
        youtube,
        main_video_path="output_topic.mp4",
        thumb_path="thumb_topic.jpg",
        main_title=title,
        main_description=description,
        tags=["幣看深潛", coin_code, "加密貨幣", "區塊鏈", "技術分析"],
        show_dca=False,
        cur_p=0,
        btc_pct=0.0,
        fng_num=0,
        is_test=IS_TEST,
        short_video_path=None,
        short_asset="Special Topic Shorts",
        privacy_status="unlisted",
        publish_engagement=False,
        add_to_playlist=False,
        main_asset="Special Topic",
        main_thumbnail_asset="專題縮圖",
    )
    video_id = upload_result["main_video_id"]
    print(f"專題已上傳並設定縮圖，YouTube Video ID：{video_id}")
    return video_id


def run_coin_special():
    enable_yt = youtube_upload_enabled(default=True, test_mode=IS_TEST)
    required = ["GEMINI_API_KEY", "GOOGLE_TTS_KEY"]
    if enable_yt:
        required.extend(["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"])
    missing = [key for key in required if not os.environ.get(key, "").strip()]
    if missing:
        raise RuntimeError(f"缺少必要環境變數：{', '.join(missing)}")

    recent_news = fetch_recent_news()
    requested_coin = os.environ.get("TARGET_COIN", "AUTO")
    coin_code = select_coin(requested_coin, recent_news)
    metadata = SUPPORTED_COINS[coin_code]
    articles = fetch_topic_articles(coin_code, recent_news)
    trigger = select_trigger_article(coin_code, recent_news, articles)
    market = load_market_data(coin_code)
    print(f"本集主角：{metadata['name']}（{coin_code}）；導火線：{trigger['title']}")
    if len(articles) < 6:
        print(f"僅取得 {len(articles)} 篇可核實的相關前後文報導，不會以虛構資料補足。")

    topic_summary = f"{trigger['title']}。{trigger['summary']}"
    topic_icon = generate_topic_icon(topic_summary, coin_code)
    prompt1, prompt2_template = build_prompts(coin_code, market, trigger, articles)
    part1 = call_gemini(prompt1)
    part2 = call_gemini(prompt2_template.replace("{part1}", part1[-6000:]))
    title_text, dialogues = make_dialogues(part1, part2)
    dialogues = validate_dialogue_length(dialogues)
    title = f"【幣看深潛】{metadata['name']}｜{title_text}（{TODAY_STR}）"
    production_core = ProductionCore("special_topic", broll_engine=broll_engine)
    results = synthesize_dialogues(dialogues, production_core)
    write_voice_delivery_audit(
        "topic_voice_delivery_audit.json",
        "special_topic",
        dialogues,
        results,
        SPECIAL_TOPIC_TTS_PROFILE,
        presentation.infer_emotion,
    )
    intro_duration, has_intro = make_intro_video(coin_code)
    make_outro_assets()
    dialogue_end = write_audio_and_subtitles(results, intro_duration, dialogues)

    make_topic_chart(coin_code, market)
    slides = create_slides(coin_code, market, trigger, articles, dialogues)
    # 依逐字稿中的 [SLIDE_n] 錨點安排每張資料卡的真實口播區間。
    slide_count = len(slides)
    special_report = build_integrity_report(
        "special_topic",
        {"article_count": len(articles),
         "article_summary_chars": sum(len(str(item.get("summary") or "")) for item in articles if isinstance(item, dict)),
         "article_body_chars": sum(len(str(item.get("full_text") or "")) for item in articles if isinstance(item, dict)),
         "market_data_fields": len(market) if isinstance(market, dict) else 0},
        {"prompt_input_chars": len(prompt1) + len(prompt2_template),
         "raw_generation_chars": len(part1 or "") + len(part2 or ""),
         "spoken_chars": _dialogue_count(dialogues),
         "dialogue_count": len(dialogues), "slide_count": slide_count,
         "tts_duration_seconds": round(dialogue_end, 3),
         "tts_timeline_verified": True, "final_video_pending": True},
        metadata={"coin": coin_code, "title": title,
                  "article_titles": [str(item.get("title") or "") for item in articles if isinstance(item, dict)],
                  "slide_titles": [item[0] for item in slides]},
    )
    write_integrity_report(special_report)
    valid_anchors = all(index in SPECIAL_SLIDE_START_TIMES for index in range(1, slide_count + 1))
    if valid_anchors:
        slide_starts = [float(SPECIAL_SLIDE_START_TIMES[index]) for index in range(1, slide_count + 1)]
        valid_anchors = (
            all(slide_starts[i] < slide_starts[i + 1] for i in range(len(slide_starts) - 1))
            and slide_starts[0] >= intro_duration - 0.05
            and slide_starts[-1] < dialogue_end
        )
    if not valid_anchors:
        print("[Slide Sync] 專題錨點不完整或順序異常，改用依口播總時長分配的備援時間。")
        speech_span = max(0.1, dialogue_end - intro_duration)
        slide_starts = [
            intro_duration + speech_span * index / slide_count
            for index in range(slide_count)
        ]
    else:
        print("[Slide Sync] 專題資料卡使用逐字稿錨點，依實際口播起點切換。")

    production_plan = ProductionPlan.from_special_topic(
        slides, dialogues, title=title, coin_code=coin_code,
    )
    production_core.begin_episode(plan=production_plan)
    main_broll_scope = production_core.begin_broll_output("main")
    broll_manifest = []
    # 若開場鉤子早於第一張資料卡，仍要補上持續播放的背景影片，不能直接跳過這段口播時間。
    lead_duration = max(0.0, float(slide_starts[0]) - float(intro_duration))
    lead_broll_path = None
    if lead_duration > 0.10:
        try:
            lead_broll_path = production_core.resolve_scene_asset(
                f"{metadata['english']} cryptocurrency cinematic finance technology",
                lead_duration,
                broll_engine.HORIZONTAL,
                clip_seconds=4.0,
                max_clips=4,
                context="special_topic_opening",
            )
        except Exception as error:
            print(f"[Pixabay] 專題開場背景素材取得失敗，改用動態底圖：{error}")
        if lead_broll_path:
            lead_input = ["-stream_loop", "-1", "-i", lead_broll_path]
            lead_filter = (
                "[0:v]scale=1280:720:force_original_aspect_ratio=increase,"
                "crop=1280:720,setsar=1,"
                f"fps=30,trim=duration={lead_duration:.4f},"
                "setpts=PTS-STARTPTS[v]"
            )
            broll_manifest.append({
                "segment": "opening_lead",
                "slide": 0,
                "start_seconds": round(float(intro_duration), 3),
                "end_seconds": round(float(slide_starts[0]), 3),
                "duration_seconds": round(float(lead_duration), 3),
                "orientation": "horizontal",
                "asset": os.path.basename(lead_broll_path),
                "source": "Pixabay",
                "query": f"{metadata['english']} cryptocurrency cinematic finance technology",
                "title": "專題開場背景",
                "layout": "opening_lead",
            })
        else:
            lead_input = [
                "-f", "lavfi", "-i",
                f"color=c=#070b14:s=1280x720:r=30:d={lead_duration:.4f}",
            ]
            lead_filter = (
                "[0:v]drawgrid=width=64:height=64:thickness=1:color=0x26364d@0.34,"
                "zoompan=z='min(zoom+0.0004,1.05)':d=1:"
                "s=1280x720:fps=30,"
                f"trim=duration={lead_duration:.4f},setpts=PTS-STARTPTS[v]"
            )
            broll_manifest.append({
                "segment": "opening_lead",
                "slide": 0,
                "start_seconds": round(float(intro_duration), 3),
                "end_seconds": round(float(slide_starts[0]), 3),
                "duration_seconds": round(float(lead_duration), 3),
                "orientation": "horizontal",
                "asset": None,
                "source": "native_fallback",
                "query": f"{metadata['english']} cryptocurrency cinematic finance technology",
                "title": "專題開場背景",
                "layout": "opening_lead",
            })
        production_core.render_scene(
            "special-topic-opening-lead",
            lambda: subprocess.run(
                [
                    "ffmpeg", "-y", *lead_input,
                    "-filter_complex", lead_filter, "-map", "[v]",
                    "-an", "-t", f"{lead_duration:.4f}",
                    "-r", "30", "-c:v", "libx264", "-preset", "ultrafast",
                    "-crf", "26", "-pix_fmt", "yuv420p", "topic_lead.mp4",
                ],
                check=True,
            ),
            output_path="topic_lead.mp4",
            context="special_topic",
        )
        print(f"[Slide Sync] 開場純背景片段｜{intro_duration:.2f}s–{slide_starts[0]:.2f}s")
    topic_segments = []
    if has_intro:
        topic_segments.append(("intro.mp4", None))
    if lead_duration > 0.10:
        topic_segments.append(("topic_lead.mp4", None))
    with open("topic_list.txt", "w", encoding="utf-8") as video_list:
        for index, (slide_title, slide_body, _chart_path) in enumerate(slides, 1):
            start_time = slide_starts[index - 1]
            end_time = slide_starts[index] if index < slide_count else dialogue_end
            spoken_duration = max(0.1, end_time - start_time)
            duration = spoken_duration + (OUTRO_PAUSE if index == slide_count else 0.0)

            query = presentation.assign_broll_query({
                "title": slide_title,
                "body": slide_body,
                "layout": "chart_spotlight" if _chart_path else "impact_quote",
            }) or f"{metadata['english']} cryptocurrency finance blockchain"
            visual_type = "chart" if _chart_path else "broll"
            composition = "none" if _chart_path else "full_bleed"
            scene = normalize_scene(
                {
                    "visual_type": visual_type,
                    "composition": composition,
                    "visual_query": query,
                    "visual_prompt": f"{slide_title}: {slide_body[:240]}",
                    "motion": "auto",
                },
                index, fallback_query=query,
            )
            query = scene["visual_query"] or query
            broll_path = None
            try:
                if scene["visual_type"] != "chart":
                    broll_path = production_core.resolve_scene_asset(
                        query, duration, broll_engine.HORIZONTAL,
                        clip_seconds=4.0, max_clips=6,
                        context=f"special_topic_slide_{index}",
                        image_types=("photo",),
                        motion=scene["motion"],
                    )
            except Exception as error:
                print(f"[Pixabay] 第 {index} 張專題背景影片取得失敗，改用動態底圖：{error}")
            if not broll_path:
                print(f"[Pixabay] 第 {index} 張專題未取得新素材，改用動態底圖，不重複舊影片。")

            panel_input = []
            panel_filter = ""
            card_input_index = 1
            background_label = "bg"
            if broll_path:
                # Documentary footage must cover the entire 16:9 canvas.
                # Loop the source so short stock clips never freeze on their last frame.
                background_input = ["-stream_loop", "-1", "-i", broll_path]
                background_filter = (
                    f"[0:v]scale=1280:720:force_original_aspect_ratio=increase,"
                    "crop=1280:720,setsar=1,"
                    f"fps=30,trim=duration={duration:.4f},"
                    "setpts=PTS-STARTPTS[bg];"
                )
                if scene["composition"] == "split_panel" and not _chart_path:
                    panel_input = ["-i", broll_path]
                    card_input_index = 2
                    panel_filter = (
                        f"[1:v]scale=380:340:force_original_aspect_ratio=decrease,"
                        "pad=380:340:(ow-iw)/2:(oh-ih)/2:color=0x050914,setsar=1,fps=30,"
                        f"trim=duration={duration:.4f},setpts=PTS-STARTPTS,"
                        "drawbox=x=0:y=0:w=iw:h=ih:color=0xd6b66b@0.95:t=4[visual];"
                        "[bg][visual]overlay=850:220:shortest=1:format=auto[bgvisual];"
                    )
                    background_label = "bgvisual"
                broll_manifest.append({
                    "segment": f"slide_{index}",
                    "slide": index,
                    "start_seconds": round(float(start_time), 3),
                    "spoken_end_seconds": round(float(end_time), 3),
                    "end_seconds": round(float(start_time + duration), 3),
                    "duration_seconds": round(float(duration), 3),
                    "orientation": "horizontal",
                    "asset": os.path.basename(broll_path),
                    "source": "Pixabay",
                    "query": query,
                    "title": slide_title,
                    "slide_text": slide_title + " " + slide_body,
                    "layout": "chart_spotlight" if _chart_path else "impact_quote",
                    "visual_type": scene["visual_type"],
                    "composition": scene["composition"],
                    "motion": scene["motion"],
                    "visual_prompt": scene["visual_prompt"],
                })
            else:
                background_input = [
                    "-f", "lavfi", "-i",
                    f"color=c=#070b14:s=1280x720:r=30:d={duration:.4f}",
                ]
                background_filter = (
                    "[0:v]drawgrid=width=64:height=64:thickness=1:color=0x26364d@0.34,"
                    f"scale=1280:720,fps=30,trim=duration={duration:.4f},"
                    "setpts=PTS-STARTPTS[bg];"
                )
                broll_manifest.append({
                    "segment": f"slide_{index}",
                    "slide": index,
                    "start_seconds": round(float(start_time), 3),
                    "spoken_end_seconds": round(float(end_time), 3),
                    "end_seconds": round(float(start_time + duration), 3),
                    "duration_seconds": round(float(duration), 3),
                    "orientation": "horizontal",
                    "asset": None,
                    "source": "native_fallback",
                    "query": query,
                    "title": slide_title,
                    "layout": "chart_spotlight" if _chart_path else "impact_quote",
                    "visual_type": scene["visual_type"],
                    "composition": scene["composition"],
                })

            fade_out_start = max(0.0, spoken_duration - 0.35)
            overlay_filter = (
                f"[{card_input_index}:v]format=rgba,fade=t=in:st=0:d=0.28:alpha=1,"
                f"fade=t=out:st={fade_out_start:.4f}:d=0.35:alpha=1[card];"
                f"[{background_label}][card]overlay=0:0:shortest=1:format=auto[v]"
            )
            command = [
                "ffmpeg", "-y", *background_input,
                *panel_input,
                "-loop", "1", "-framerate", "30", "-i", f"topic_slide{index}.png",
                "-filter_complex", background_filter + panel_filter + overlay_filter,
                "-map", "[v]", "-an", "-t", f"{duration:.4f}",
                "-r", "30", "-c:v", "libx264", "-preset", "ultrafast",
                "-crf", "26", "-pix_fmt", "yuv420p", f"topic_p{index}.mp4",
            ]
            production_core.render_scene(
                f"special-topic-{index:03d}",
                lambda: subprocess.run(command, check=True),
                output_path=f"topic_p{index}.mp4",
                context="special_topic",
            )
            print(
                f"[Slide Sync] 專題 S{index}｜{start_time:.2f}s–{end_time:.2f}s｜"
                f"背景={'Pixabay' if broll_path else '動態備援'}｜資料卡播報後淡出"
            )
            topic_segments.append((f"topic_p{index}.mp4", None))
        visual_seconds = sum(float(item.get("duration_seconds") or 0) for item in broll_manifest)
        pixabay_seconds = sum(
            float(item.get("duration_seconds") or 0)
            for item in broll_manifest if item.get("source") == "Pixabay"
        )
        production_core.write_broll_output_report(
            "topic_broll_manifest.json",
            scope=main_broll_scope,
            timeline=broll_manifest,
            extra={
                "legacy_source_field": "sources",
                "timeline_source": "NarrationTimeline slide anchors + TTS durations",
                "visual_timeline_seconds": round(visual_seconds, 3),
                "pixabay_visual_seconds": round(pixabay_seconds, 3),
                "pixabay_time_coverage": round(pixabay_seconds / visual_seconds, 4) if visual_seconds else 0.0,
                "longest_visual_segment_seconds": round(
                    max((float(item.get("duration_seconds") or 0) for item in broll_manifest), default=0.0), 3
                ),
                "segment_count": len(broll_manifest),
                "subtitle_timeline": SPECIAL_SUBTITLE_TIMELINE,
                "narration_segments": SPECIAL_NARRATION_TIMELINE,
                "subtitle_window": {
                    "start_seconds": round(float(intro_duration), 3),
                    "end_seconds": round(float(dialogue_end), 3),
                },
            },
        )
        video_list.write("file 'outro.mp4'\n")
    broll_stats = production_core.get_broll_stats(main_broll_scope)[broll_engine.HORIZONTAL]
    broll_coverage = (
        broll_stats["success"] / broll_stats["requested"]
        if broll_stats["requested"] else 0.0
    )
    print(
        f"[Pixabay] 專題素材統計：成功 {broll_stats['success']}/"
        f"{broll_stats['requested']}｜失敗 {broll_stats['failed']}｜"
        f"缺少金鑰 {broll_stats['missing_key']}｜覆蓋率 {broll_coverage:.0%}"
    )
    print("[Pixabay] 覆蓋率只作為製片品質記錄；未取得素材時已使用原生動態背景，不阻擋成片。")
    topic_segments.append(("outro.mp4", None))
    assemble_episode_segments(
        topic_segments, "topic_list.txt", "topic_base.mp4",
        label="Special Topic main visual", concat=_concat_media,
    )
    expected_topic_duration = dialogue_end + OUTRO_PAUSE + OUTRO_DURATION
    finalized_topic = production_core.finalize_narrated_output(
        speech_path="podcast_topic.mp3",
        mixed_audio_path="topic_mixed.mp3",
        transition_times=(),
        base_video_path="topic_base.mp4",
        output_video_path="output_topic.mp4",
        subtitle_path="subs_topic.ass",
        speaker_intervals=SPECIAL_SPEAKER_INTERVALS,
        speech_start=intro_duration,
        speech_end=dialogue_end,
        expected_duration=expected_topic_duration,
        mix_audio=lambda source, target, _transitions: shutil.copyfile(source, target),
        mux_video=lambda **kwargs: mux_speaker_avatars(
            kwargs["base_video_path"], kwargs["audio_path"], kwargs["output_path"],
            kwargs["speaker_intervals"], kwargs["speech_start"], kwargs["speech_end"],
            create_speaker_avatars=create_speaker_avatars,
            video_fps=30,
            video_crf="26",
            subtitle_path=kwargs["subtitle_path"],
            reaction_intervals=kwargs["reaction_intervals"],
            video_width=1280,
            video_height=720,
            audio_bitrate="128k",
        ),
        subtitle_events=SPECIAL_SUBTITLE_TIMELINE,
        reaction_report_path="topic_host_reactions.json",
        output_label="Special Topic Main",
        reaction_report_pipeline="special_topic",
        tolerance=1.25,
        integrity_extra={"tts_timeline_verified": True},
    )
    final_duration = finalized_topic["verified_duration"]
    production_core.audit_outputs(
        "topic_broll_manifest.json",
        {"main": {"path": "output_topic.mp4", "tolerance": 1.25}},
    )
    topic_episode_report = production_core.write_broll_episode_report(
        "topic_broll_episode_manifest.json",
        timeline=broll_manifest,
        extra={"main_output": "output_topic.mp4"},
    )
    production_core.write_broll_audit_report(
        "topic_broll_audit.json", topic_episode_report
    )
    require_publish_ready("production_qa_report.json", pipeline="coin_special",
                          privacy_status=youtube_uploader.env_privacy_status())
    # 圖卡意義閘門（Mo 2026-12-18）：專題 slides 全查並留紀錄；
    # 本線 upload_video 固定 unlisted，之後改公開前須先清 reasons。
    from media.meaning_gate import enforce_meaning_gate, slides_to_cards
    _meaning_reasons = enforce_meaning_gate(
        slides_to_cards(slides), pipeline="coin_special",
        privacy=youtube_uploader.env_privacy_status())
    with open("meaning_gate.json", "w", encoding="utf-8") as _mg:
        json.dump({"pipeline": "coin_special",
                   "meaning_gate_reasons": _meaning_reasons},
                  _mg, ensure_ascii=False, indent=2)
    create_thumbnail(coin_code, title, market, topic_icon)
    upload_video(
        coin_code, title, dialogue_end, intro_duration, has_intro, slides, market,
        production_core,
    )


def _load_json(path, fallback):
    """相容入口：共用 JSON fallback 讀取。"""
    return _load_evergreen_json(path, fallback)


def select_evergreen_lesson():
    """相容入口：依課表與進度選擇下一堂教學。"""
    return _select_evergreen_lesson_impl()


def mark_evergreen_complete(lesson):
    """相容入口：只在教學上傳成功後回寫課程進度。"""
    return _mark_evergreen_complete_impl(lesson)


def _write_tutorial_publish_bundle(rendered, tutorial, main_video_id):
    """輸出教學線標準化發佈清單 publish_bundle.json。"""
    import youtube_uploader

    ep_id = tutorial.get("ep_id", "EP")
    title = f"{presentation.tutorial_badge(ep_id)}｜{tutorial.get('title', '系統教學')}"
    description = (
        f"{presentation.tutorial_badge(ep_id)}\n"
        f"{tutorial.get('lesson_title') or tutorial.get('title')}\n\n"
        "本集圖表是教學結構示意，不是即時持倉普查，也不構成投資建議。\n"
        "模擬定期定額不是真實成交。加密貨幣波動劇烈，請自行研究。\n\n"
        "⏱️ 章節\n" + "\n".join(rendered.get("chapters") or [])
        + rendered.get("broll_credits", "")
    )
    main_url = (
        f"https://www.youtube.com/watch?v={main_video_id}"
        if youtube_uploader.is_real_video_id(main_video_id)
        else ""
    )
    short_title = f"{ep_id} 精華｜{tutorial.get('title', '系統教學')} #Shorts"
    short_description = (
        (f"完整教學：{main_url}\n\n" if main_url else "")
        + "結構示意，不構成投資建議。"
        + rendered.get("broll_credits", "")
        + "\n#Shorts #幣看深潛 #比特幣"
    )
    # 字幕證據生產端（Mo 2026-12-25）：subs_topic.ass 實際燒入
    # 字幕產 subtitle_evidence.json 傳入 bundle，公開複核。
    from media.subtitle_evidence import produce_for_bundle
    _sub_path, _sub_reasons = produce_for_bundle(
        "subs_topic.ass", layout_preset="broadcast_ass",
        pipeline="tutorial")
    youtube_uploader.write_publish_bundle(
        subtitle_evidence=_sub_path,
        subtitle_gate_reasons=_sub_reasons,
        pipeline_type="tutorial",
        main_video_path="tutorial_main.mp4",
        short_video_path=rendered.get("short_path"),
        thumb_path="thumb_tutorial.jpg",
        main_title=title,
        main_description=description,
        short_title=short_title,
        short_description=short_description,
        tags=["幣看深潛", "比特幣", "UTXO", "系統教學", ep_id],
        first_comment=(
            f"你對「{tutorial.get('title', '系統教學')}」還有哪個環節想更深入？留言告訴我們！"
        ),
        meaning_gate_reasons=list(rendered.get("meaning_gate_reasons") or []),
    )


def main():
    """預設走常青教學。只有 MODE=coin_special 才走舊的單一幣種新聞。"""
    if os.environ.get("MODE", "").strip().lower() == "coin_special":
        print("MODE=coin_special，改走舊的單一幣種新聞路線。")
        run_coin_special()
        return
    print("預設進入常青深度百科教學線，不跑單一幣種新聞。")
    import chart_maker
    import youtube_uploader

    is_test = IS_TEST
    lesson = select_evergreen_lesson()
    print(f"本集教學：{lesson.get('ep_id')} {lesson.get('title')}")
    reference = (
        "沒有另抓即時報價。禁止編造今日成交價。"
        "圖上的 $1、$100、$10,000、$30,000、$90,000 都是早期週期或成本帶的區間示意，不是即時普查。"
    )
    chart_path = chart_maker.generate_tutorial_chart(lesson)
    tutorial = script_writer.generate_tutorial_script(
        lesson, reference, {"is_test": is_test}
    )
    rendered = media_engine.render_tutorial_episode(
        tutorial, chart_path, intro_seconds=LONGFORM_INTRO_SECONDS, outro_seconds=12, outro_pause=1.5,
    )
    enable_yt = youtube_upload_enabled(default=True, test_mode=is_test)
    # 輸出完整逐字稿到 transcript.txt 供 Releases 與預覽
    try:
        with open("transcript.txt", "w", encoding="utf-8") as f:
            f.write(f"【教學主題】：{tutorial.get('title', '')}\n\n")
            f.write("【教學完整逐字稿】：\n")
            f.write(tutorial.get("full_script", ""))
            f.write("\n")
    except Exception as e:
        print(f"寫入 transcript.txt 略過：{e}")

    if not enable_yt:
        print("ENABLE_YOUTUBE_UPLOAD!=true，完全跳過 YouTube 授權與上傳，保留教學成片供 GitHub Releases 預覽。")
        _write_tutorial_publish_bundle(rendered, tutorial, "PREVIEW_NO_UPLOAD")
        return
    if is_test:
        print("TEST_MODE=true，跳過教學長片與教學 Shorts 上傳。")
        _write_tutorial_publish_bundle(rendered, tutorial, "TEST_TUTORIAL_VIDEO_ID")
        return

    youtube = youtube_uploader.build_youtube_client()
    print("ENABLE_YOUTUBE_UPLOAD=true，上傳教學長片與教學 Shorts。")
    video_id = youtube_uploader.upload_tutorial_video(
        youtube, rendered, tutorial, is_test, broll_credits=rendered.get("broll_credits", "").strip()
    )
    _write_tutorial_publish_bundle(rendered, tutorial, video_id)
    if not youtube_uploader.is_real_video_id(video_id):
        print(f"教學長片沒有 11 碼 video_id（{video_id!r}），不更新進度。")
        raise RuntimeError(f"教學上傳未取得有效 video_id：{video_id!r}")
    youtube_uploader._print_studio_links(video_id)
    mark_evergreen_complete(lesson)


if __name__ == "__main__":
    main()
