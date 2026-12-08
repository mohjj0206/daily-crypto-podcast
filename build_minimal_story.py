"""深度故事圖解線：保留獨立編輯敘事，媒體執行交由共用 ProductionCore。

設計目標：
- 深色專業財經數據分析版型：主標題、核心 KPI 卡、數據圖表與口播同步重點。
- 僅呈現素材中有來源依據的數據；缺少可靠數值時不虛構圖表，改顯示分析重點。
- 主片採 16:9 資訊圖解，Shorts 維持直式精華版型。
- 雙人 TTS、旁白時鐘、B-Roll、影音合成與驗收使用共用製片核心。

輸出：story_main.mp4、story_short.mp4、story_thumb.jpg、story_metadata.txt。
"""

import html
import json
import os
import re
import subprocess
import tempfile
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import presentation
import script_writer
import market_data
import broll_engine
import media_engine
from media.tts import CHANNEL_TTS_PROFILE, write_voice_delivery_audit
from scripts.editorial import sample_host_catchphrases
from scripts.production import is_test_mode, youtube_upload_enabled
from scripts.production_rules import mini_story_rules, rule_int
from scripts.story_preflight import audit_story_preflight, write_story_preflight_report
from scripts.orchestrator import require_publish_ready
from scripts.story_schema import (
    MAX_LINE_CHARS,
    MAX_LINES_PER_SLIDE,
    _clean_text,
    _fallback_story,
    _len_lines,
    _normalize_chart,
    _normalize_metrics,
    _normalize_story,
)

from media.story_slides import (
    _broll_background_html, _slide_html, dedupe_slide_lines,
    resolve_story_layout_variant, resolve_story_visual_asset, assign_story_layouts,
)
from media.branding import (
    build_intro_animation_filter,
    create_intro_frame as create_brand_intro_frame,
    create_topic_bridge_video,
    prepare_intro_audio,
    probe_video_frame_count,
    render_intro_video,
    create_short_outro_video,
    normalize_short_audio_for_concat,
)
from media.slide_motion import resolve_slide_motion
from media.storyboard import normalize_scene
from media.crypto_visuals import build_coin_badges_html, coin_icon_credit
from media.story_capture import render_slide_video, _story_frame_count, _story_frame_counts, concat_story_segments
from media.revideo_renderer import REVIDEO_RENDERER_VERSION
from media.avatar_compositor import (mux_speaker_avatars as _mux_speaker_avatars, mux_vertical_speaker_avatars as _mux_vertical_speaker_avatars)

from scripts.content_integrity import build_integrity_report, write_integrity_report, update_integrity_report

from scripts.prebuilt_story import load_prebuilt_story, _mascot_banter_metrics, validate_channel_stance
from scripts.production_research import run_mini_story_research_assist
from scripts.notebooklm_studio import write_visual_usage_report
from scripts.visual_director import apply_visual_direction, write_visual_direction_report
from scripts.mini_story_checkpoint import StoryCheckpoint

from scripts.story_research import (
    _custom_target_range,
    _extract_source_section_blocks,
    _extract_source_sections,
    _extract_transcript_act_sections,
    _parse_story_json,
    _section_coverage_keywords,
    _section_covered_by_content,
    _section_covered_by_tagged_slides,
    build_transcript_story_data,
)

from media.timeline import (NarrationTimeline, append_speaker_interval, rebase_speaker_intervals, distribute_reveal_timestamps as _distribute_reveal_impl)
from media.production_core import ProductionCore
from media.production_plan import ProductionPlan
from media.short_output import finalize_short_output
from media.browser_capture import BrowserVideoCapture
from media.episode_assembly import assemble_episode_segments
from media.broll_policy import format_broll_attribution
from media.shorts_layout import SHORTS_SUBTITLE_BASELINE_RATIO, shorts_subtitle_baseline_y
from media.story_subtitles import (
    build_ass as _build_story_ass_impl,
    clean_subtitle_text as _clean_story_subtitle_impl,
    fmt_ass as _fmt_story_ass_impl,
    split_ass_subtitle as _split_story_subtitle_impl,
    latest_complete_subtitle_end,
)
from media.ffmpeg_utils import (
    escape_filter_path as _escape_filter_path,
    ensure_nonempty_file as _ensure_nonempty_file_impl,
    verify_media_output,
    mux_video_audio,
)
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright


# ── 常數 ──────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TW_TZ = timezone(timedelta(hours=8))
TODAY_STR = datetime.now(TW_TZ).strftime("%Y年%m月%d日")
IS_TEST = is_test_mode()

OUTRO_DURATION = 12.0
OUTRO_PAUSE = 1.5
OUTRO_TOTAL_DURATION = OUTRO_DURATION
SHORT_OUTRO_DURATION = 3.0
MAIN_W, MAIN_H = media_engine.MAIN_VIDEO_WIDTH, media_engine.MAIN_VIDEO_HEIGHT
FPS = media_engine.VIDEO_FPS

# 單一主題總口播字數目標（含開場；頁數不設硬性限制）。
TARGET_MIN_CHARS = 2600
TARGET_MAX_CHARS = 3400

# Mini Story 唯一腳本來源：專案根目錄 CHATGPT.TXT。
# 保留舊檔名大小寫相容，但正式檔名優先使用 CHATGPT.TXT。
CHATGPT_FILENAMES = ("CHATGPT.TXT", "CHATGPT.txt")
# 低於此字數視為腳本未完整，不得退回新聞或其他自動生成來源。
CHATGPT_MIN_CHARS = 100
# 男主播唯一名稱為「比特汪」。
STORY_CATCHPHRASE_CANDIDATES = []


def _story_catchphrase_prompt():
    guidance, picked = sample_host_catchphrases()
    STORY_CATCHPHRASE_CANDIDATES[:] = picked
    print("[Minimal] 本集雙主播口頭禪候選：" + json.dumps(picked, ensure_ascii=False))
    return guidance


# ── 頭像路徑解析（含檔案存在檢查與圓形裁切備援） ──────────────
def fetch_opening_prices():
    """沿用 market_data 的報價驗證與備援來源，避免 Mini Story 自行維護一套行情 API。"""
    prices = {"BTC": None, "ETH": None}
    try:
        primary_quotes = market_data.fetch_coingecko_quotes()
    except Exception as error:
        print(f"[Minimal] CoinGecko 批次報價不可用，改走行情備援：{error}")
        primary_quotes = {}

    for name, symbol in (("BTC", "BTCUSDT"), ("ETH", "ETHUSDT")):
        try:
            price, change_pct = market_data.fetch_market_quote(symbol, primary_quotes)
            prices[name] = {"usd": price, "change": change_pct}
        except Exception as error:
            print(f"[Minimal] {name} 開場報價不可用，略過報價：{error}")
    return prices


# ── 抓取今日完整新聞正文 ─────────────────────────────────
def gather_news():
    entries = market_data.fetch_rss_news(TW_TZ)
    enriched = market_data.enrich_top_news_with_full_text(entries, max_articles=6)
    items = []
    for published_at, entry in enriched:
        title = _clean_text(entry.get("title", ""))
        full_text = entry.get("full_text") or script_writer.clean_txt(
            entry.get("summary", "")
        )
        full_text = _clean_text(full_text)
        items.append(
            {
                "title": title,
                "published": published_at.strftime("%Y-%m-%d %H:%M"),
                "text": full_text,
            }
        )
    return items


# ── 根目錄 CHATGPT.txt 自訂深度素材接入 ────────────────────
def _chatgpt_path():
    """回傳實際存在的 CHATGPT 素材檔路徑；找不到時回傳預設檔名（供寫入用）。"""
    for name in CHATGPT_FILENAMES:
        candidate = os.path.join(BASE_DIR, name)
        if os.path.exists(candidate):
            return candidate
    return os.path.join(BASE_DIR, CHATGPT_FILENAMES[0])


def read_chatgpt_material():
    """讀取根目錄 CHATGPT.TXT，完整保留研究稿章節、空行與 Markdown 格式。

    Mini Story 僅允許使用這份檔案作為原始腳本；缺檔、讀取失敗或內容過短
    一律明確中止，不得靜默改用 RSS 新聞或其他生成腳本。
    回傳 (material_text, used_path)。
    """
    path = _chatgpt_path()
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"Mini Story 必須使用專案根目錄 CHATGPT.TXT，但找不到檔案：{path}"
        )
    try:
        with open(path, encoding="utf-8-sig") as handle:
            raw = handle.read()
    except Exception as err:
        raise RuntimeError(f"Mini Story 無法讀取 CHATGPT.TXT：{err}") from err

    material = raw.strip()
    min_source_chars = rule_int("MINI_STORY_SOURCE_MIN_CHARS", CHATGPT_MIN_CHARS, 1, 10000)
    if len(material) < min_source_chars:
        raise ValueError(
            f"CHATGPT.TXT 內容不足（{len(material)} 字，至少需要 "
            f"{min_source_chars} 字）；為避免改用其他腳本，本次停止製片。"
        )
    return material, path


def _validate_story_video(path, label, production_core=None):
    """相容入口：使用共用 ffprobe 影音驗收並保留 Minimal QA 訊息。"""
    duration = (
        production_core.get_output_validation(path)["duration_seconds"]
        if production_core is not None else verify_media_output(path, require_audio=True)
    )
    size_bytes = os.path.getsize(path)
    print(
        f"[Minimal Render QA] {label} 通過：{duration:.2f}s，"
        f"{size_bytes:,} bytes。"
    )
    return {"duration_seconds": round(duration, 3), "size_bytes": size_bytes}


# ── 單一主題 × 生活比喻 寫稿引擎 ──────────────────────────
STORY_SYSTEM_PROMPT = (
    "你是資深加密資產研究員、區塊鏈協議分析師與台灣財經 YouTube 節目主筆。"
    "你熟悉 Bitcoin、Ethereum、Layer 1/Layer 2、DeFi、穩定幣、Tokenomics、鏈上數據、"
    "市場微結構、衍生品、宏觀流動性與風險管理。先建立證據與因果分析，再把研究轉成"
    "清楚、自然、有節奏的雙人對話。生活比喻只在有助理解時使用，不得取代數據或機制。"
    "你只回傳合法 JSON，絕不輸出多餘文字。"
)


def _build_story_prompt(news_items, prices):
    news_block = []
    for idx, item in enumerate(news_items, 1):
        news_block.append(
            f"【新聞 {idx}】標題：{item['title']}\n"
            f"時間：{item['published']}\n正文：{item['text'][:2400]}"
        )
    news_joined = "\n\n".join(news_block)
    catchphrase_guidance = _story_catchphrase_prompt()

    btc = prices.get("BTC") or {}
    eth = prices.get("ETH") or {}
    opening = (
        "開場直接切入本集核心事件或研究問題。只有當 BTC／ETH 報價與本集主題有實質關聯，"
        "且提供的價格資料能支持分析時，才自然帶入報價；不得為了每日例行報價打斷專題。"
    )

    return f"""今日日期：{TODAY_STR}

【任務】只從以下今日新聞中，挑選「最震撼、最值得深挖的 1 個單一核心事件或機構研報」作為整集唯一主軸，做一檔 9～11 分鐘、約 {TARGET_MIN_CHARS}～{TARGET_MAX_CHARS} 字的精品長談。

{opening}

【雙主播角色梗素材】
{catchphrase_guidance}
每集請自然選用 1～2 句最符合當下對話的貓狗冷笑梗或互相吐槽，優先安排在質疑、轉折或接話處；不可硬塞、不可連續堆疊，也不可犧牲研究資訊。至少讓觀眾感受到以太喵與比特汪有鮮明個性。雙人接梗的 dialogue 物件請額外標註 mascot_cue（女主持人用 cat、男主持人用 dog）及 interaction_id；同一組相鄰互動使用相同 interaction_id。中性技術說明不必標註，不能為通過驗收而硬塞口頭禪。

【專業研究與寫稿規則】
1. 單一主軸：整集深挖一個核心事件或研究問題，不做逐條新聞流水帳；可使用多則新聞或背景資料作為交叉證據。
2. 研究先於敘事：釐清事件時間線、涉及主體、協議或市場機制、可驗證數據、受影響對象及尚未確定事項。不要只重述新聞結論。
3. 事實分級：區分已確認事實、資料支持的解釋與未證實推論。新聞標題或摘要不能代替原始證據；來源沒有提供的數字、日期、機構立場、採用進度不得自行補上。
4. 因果與替代解釋：每個核心結論都要說明「為何這些證據支持該結論」，並檢查至少一個合理替代解釋。相關性不等於因果，鏈上地址不等於真實身份，交易所流出不必然等於累積，TVL 不等於收入，協議收入不必然歸代幣持有人。
5. 依題目選擇研究維度：視相關性分析技術機制、Tokenomics、供給與解鎖、排放與銷毀、質押收益與稀釋、協議費用與收入、代幣價值捕獲、鏈上活躍與留存、競爭格局、安全、治理、流動性及宏觀因素；不相關或沒有可靠資料的維度不要硬塞。
6. 生活比喻是選配：只在能讓抽象機制更易懂時使用，之後仍須說清楚真實技術機制與數據；禁止每個概念都先套比喻。
7. 雙人對話：由「男」（比特汪）與「女」（以太喵）自然交替。頻道支持比特幣長期發展與長期持有觀念，但不把這份立場講成短期必然上漲或價格保證；對其他資產及每個技術、風險判斷仍須服從證據。至少有一位主持人提出有力質疑，另一位以證據回應。
8. 所有重要數字都要寫進口播，但需交代時間、單位、比較基準及數據限制；若數字只是背景且不影響論點，可不必硬塞。
9. 內容必須基於提供的新聞正文與數據；如資料彼此矛盾，指出矛盾，不得自行挑選有利數字或捏造未經證實的事件。
10. 結論需說明目前證據支持什麼、仍有哪些未知，以及什麼新證據會改變判斷；不得給出沒有依據的價格預言或保證獲利。
11. closing 必須是 1～2 段自然雙人收尾口播，約 8～12 秒；回扣本集問題、說清楚證據支持範圍與仍待驗證處，最後自然邀請觀眾追蹤《幣看深潛》，不可只靠片尾音樂收尾。

【輸出 JSON 結構】只輸出 JSON，不要 markdown 或註解：
{{
  "topic_title": "整集核心主題標題（20 字內、有懸念）",
  "topic_summary": "一句話說明本集深挖的單一事件",
  "broll_keywords": "英文 Pixabay 實景底片關鍵字，逗號分隔，3～5 個",
  "yt_title": "24～42 字元、精準反映本集內容的標題",
  "opening": [{{"role": "男", "text": "開場 20～30 秒切入主題；只有報價與主題直接相關時才提 BTC／ETH"}}],
  "closing_title": "能準確表達本集最後判斷的完整標題",
  "closing": [{{"role": "女", "text": "先用證據收束本集核心判斷，指出仍未知的地方"}}, {{"role": "男", "text": "補充下一個值得觀察的證據，最後自然邀請觀眾追蹤幣看深潛"}}],
  "slides": [
    {{
      "big": "完整呈現本頁主旨的標題，不可截斷專有名詞",
      "lines": ["分析重點1", "分析重點2", "分析重點3"],
      "layout": "process_flow|data|metrics|evidence|quote",
      "flow_steps": ["第一步：具體動作或狀態", "第二步：造成的變化", "第三步：結果或影響", "第四步：後續影響"],
      "metrics": [{{"label": "指標名稱", "value": "素材中的數值", "detail": "數值意義"}}],
      "chart": {{"title": "比較圖表", "unit": "%", "labels": ["項目A", "項目B"], "values": [12.5, 8.2]}},
      "visual_type": "broll|photo|chart|infographic|native",
      "composition": "full_bleed|split_panel|chart_support|none",
      "visual_query": "bitcoin mining difficulty adjustment industrial mining facility photo",
      "visual_prompt": "realistic documentary photograph of industrial bitcoin mining rigs inside a mining facility",
      "motion": "auto|slow_zoom_in|slow_zoom_out|pan_left|pan_right|pan_up|pan_down|parallax|static",
      "overlay_text": "挖礦難度會自動調整",
      "emphasis_words": ["難度", "算力"],
      "dialogue": [{{"role": "女", "mascot_cue": "cat", "interaction_id": "exchange_01", "text": "這一頁的口播段落"}}]
    }}
  ]
}}

【slides 規則】
- 建議依素材內容安排約 6～10 頁，但不是硬性頁數；可少於或多於此範圍。以完整論點、合理段落節奏與口播總長為優先，禁止為湊頁數拆散或重複內容。全部口播加總約 {TARGET_MIN_CHARS}～{TARGET_MAX_CHARS} 字（約 9～11 分鐘）。
- 每頁 dialogue 依論點複雜度自然安排長度，通常應有 500～1,000 字，複雜章節可更長；優先把事件、機制、數據與限制講清楚，不要用短句摘要取代完整解釋。生活比喻只在能真正降低理解門檻時使用，不要求每頁都有比喻，也不要求每頁相同字數。
- metrics 只在本頁口播確實解釋且素材有明確證據時才提供，可為 0～4 個；沒有數值依據時不輸出 KPI，不為填滿版面拆分或重複數字。
- 至少有 2 組可比較的真實數值時才提供 chart；labels 與 values 必須一一對應，不能自行估算。
- chapter_title 必須逐字對應 source_sections 的唯一章節；big 是本頁主標，不能用「續」字代替新內容。
- slide_type 必須依內容選擇：comparison 用於真正雙方論點；process_flow 用於有先後步驟；timeline_steps 用於事件演進；data／metrics 用於有真實數據；evidence 用於主張與證據；quote 僅用於單一核心觀點。
- 整集視覺編排必須有變化：依各頁場景與論點，在 evidence、comparison、process_flow、timeline_steps、data、metrics、quote 間選擇；素材足夠時至少使用 3 種不同版型，避免連續 3 頁使用相同版型。
- 不得為了版型多樣而捏造 KPI、數據或流程；沒有真實數據就不要使用 data／metrics，沒有先後順序就不要使用 process_flow／timeline_steps。雙方差異要分開呈現，事件演進要按時間順序呈現。
- lines 以 2～3 個畫面要點為預設，每行 ≤{MAX_LINE_CHARS} 字；保留完整意思，不要把長旁白整段貼到畫面。
- flow_steps 僅在流程或時間演進版型提供，按實際發生順序排列 2～4 步；不可把普通條列偽裝成流程。
- visual_query 必須是 2～5 個英文詞組成的「單一畫面」搜尋詞，明確包含本頁唯一主要主體＋正在發生的動作／狀態＋必要場景；禁止把整段旁白摘要、數個不同主題、泛用類別或不會出現在畫面中的抽象概念塞進搜尋詞。
- 視覺構圖採電影式全畫面優先：真實事件影片／攝影照片預設 composition=full_bleed，素材必須成為畫面主角並持續播放，不可縮成右側小視窗或只當裝飾背景；只有兩組證據必須同時對照時才使用 split_panel。數據頁使用原生圖表作主視覺，避免再疊一層卡片。每頁只放一個主標與最多三個短證據標註，不得把 500～1,000 字口播搬到投影片上。
- visual_prompt 必須描述可實際拍攝的主體、動作、環境與鏡頭構圖，且必須與 visual_query、big、lines、dialogue 講述的是同一件事；不得用相鄰頁或旁白順帶提及的概念替代本頁主題。若本頁重點是抽象數學／密碼學原理，請選擇最接近的真實實驗室、晶片、設備或研究人員畫面，不要假裝 Pixabay 有該原理的直接影像；若沒有可信的實景對應，visual_query 與 visual_prompt 可留空，交由原生視覺呈現。
- composition 與 slide_type 必須相互配合；相鄰頁盡量避免連續相同版型，但不得為了多樣性錯配內容。
- 若本頁內容本質上是多階段操作、資金流向、技術機制、因果傳導或事件先後關係，請設定 layout="process_flow"，並提供 3～4 個 flow_steps；每一步必須是有先後關係的具體動作／狀態／結果，不可把一般並列清單硬做成流程。若不是流程內容，選擇 data、metrics、evidence 或 quote，不要為了動畫強行使用流程版型。
- **畫面與口播順序必須一致**：lines 必須依照 dialogue 實際講述的先後順序排列；每個 line 都要在 dialogue 中有明確對應的解釋，不得先顯示尚未講到的結論。
- 每頁另指定 visual_type、visual_query、visual_prompt、motion、overlay_text、emphasis_words；visual_query 必須是對應本頁事件／機制／設備／數據的具體英文搜尋詞，不可只用 bitcoin、crypto、finance 等泛詞。
- 僅使用真實事件影片或真實攝影照片；禁止 vector、illustration、卡通與抽象圖示。先找影片，影片不足時以同主題照片製作慢速推鏡；有真實數據圖表時優先 chart，避免素材背景搶走數據主視覺。
- metrics 依照 dialogue 中數值被提及的順序排列；只有講到該數值及其意義時才讓對應 KPI 卡出現。chart 亦須在口播開始解釋其比較內容時才出現。
- dialogue 為該頁要唸的 1～3 段對話，必須解釋畫面 KPI、圖表及其限制。
- big 必須是 8～18 個中文字的完整編輯主標，使用「明確主體＋事件／衝突／影響」結構，直接說明本頁最重要的重點；禁止取 dialogue 第一個句子的前半段、禁止只截取前 6～10 字、禁止泛稱或開場口頭禪。專有名詞、年份、協議名稱與英文詞不得切掉。
- lines 每頁建議 2～4 點，但每點必須是完整意思；不可以為符合字數而刪除句尾。畫面會依實際寬度換行。
- big、lines、metrics.label、metrics.detail 都必須是本集實際播報的內容或數據，不是版面分類名稱；禁止輸出「本頁解讀」「數據分析」「重點整理」「核心洞察」「市場觀察」等固定模板字眼，除非主持人真的在口播中說出且有必要呈現。畫面只呈現正在講述的資訊，不替內容加上簡報標籤。

【今日新聞正文】
{news_joined}
"""


def build_story(news_items, prices):
    """呼叫 Gemini 產製單一主題、生活比喻、逐頁短句的極簡故事腳本。

    100% 回傳非空 dict：模型呼叫或解析失敗時退回內建保底結構，絕不回傳 None。
    """
    prompt = _build_story_prompt(news_items, prices)
    try:
        raw = script_writer.call_gemini(
            STORY_SYSTEM_PROMPT + "\n\n" + prompt,
            max_output_tokens=16384,
            timeout=300,
            json_mode=True,
        )
        story = _normalize_story(raw, news_items, prices)
    except Exception as err:  # 模型 429／解析失敗時改用內建保底故事
        print(f"[Minimal] 寫稿失敗，改用內建保底故事：{err}")
        story = _fallback_story(news_items, prices)
    total = sum(len(d[1]) for d in story["opening"])
    for slide in story["slides"]:
        total += sum(len(d[1]) for d in slide["dialogue"])
    total += sum(len(d[1]) for d in story.get("closing") or [])
    print(f"[Minimal] 主題：{story['topic_title']}｜頁數 {len(story['slides'])}｜口播約 {total} 字")
    section_rows = []
    for section in required_sections:
        matching = [slide for slide in story.get("slides", [])
                    if section in (slide.get("source_sections") or [])]
        covered, matched_terms = _section_covered_by_content(section, story.get("slides") or [])
        section_rows.append({
            "title": section,
            "tagged_slide_count": len(matching),
            "spoken_chars": (
                sum(len(text) for slide in matching
                    for _, text in (slide.get("dialogue") or []))
                if matching else None
            ),
            "coverage_method": "source_sections" if matching else "content_match",
            "matched_terms": matched_terms,
            "covered": bool(covered),
        })
    source_chars = len(material or "")
    spoken_chars = (sum(len(text) for _, text in (story.get("opening") or []))
                    + sum(len(text) for slide in (story.get("slides") or [])
                          for _, text in (slide.get("dialogue") or []))
                    + sum(len(text) for _, text in (story.get("closing") or [])))
    report = build_integrity_report(
        "mini_story",
        {"source_chars": source_chars, "source_sections": len(required_sections),
         "section_titles": required_sections},
        {"prompt_input_chars": len(prompt),
         "normalized_spoken_chars": spoken_chars,
         "source_to_spoken_ratio": round(spoken_chars / max(1, source_chars), 4),
         "target_min_chars": target_min_chars, "target_max_chars": target_max_chars,
         "section_coverage_count": sum(1 for item in section_rows if item["covered"]),
         "section_coverage_ratio": round(sum(1 for item in section_rows if item["covered"])
                                         / max(1, len(section_rows)), 4),
         "tts_chars_pending": True, "tts_duration_pending": True},
        slides=story.get("slides") or [],
        metadata={"sections": section_rows, "topic_title": story.get("topic_title", "")},
    )
    story["content_integrity"] = report
    write_integrity_report(report)
    return story


# ── CHATGPT.txt 自訂深度素材 × 生活比喻 寫稿引擎 ─────────────
def _build_custom_prompt(material, prices, target_min_chars=None, target_max_chars=None):
    target_min_chars = target_min_chars or _custom_target_range(material)[0]
    target_max_chars = target_max_chars or _custom_target_range(material)[1]
    btc = prices.get("BTC") or {}
    eth = prices.get("ETH") or {}
    opening = (
        "開場直接切入這份自訂深度素材的核心問題。只有當 BTC／ETH 報價與原始素材的論點"
        "有實質關聯，且價格資料能支持分析時，才自然帶入；不得為了例行報價偏離研究主題。"
    )

    required_sections = _extract_source_sections(material)
    section_checklist = "\n".join(f"- {section}" for section in required_sections)
    catchphrase_guidance = _story_catchphrase_prompt()
    return f"""今日日期：{TODAY_STR}

【任務】以下是一份使用者提供的「ChatGPT 深度研究原稿」。你的工作不是把它改寫成一般新聞摘要，而是把原稿的核心命題、獨特觀點、論證脈絡、關鍵證據與敘事張力，轉化成觀眾聽得懂、願意聽完的雙人深度節目。依原稿篇幅，本集口播目標約 {target_min_chars}～{target_max_chars} 個中文字元；頁數依論點自然安排，不預設固定頁數。不得提及、引用或模仿任何外部創作者、頻道或品牌名稱。這個字數是最低品質目標，不是可任意忽略的參考值。

{opening}

【雙主播角色梗素材】
{catchphrase_guidance}
每集請自然選用 1～2 句最符合當下對話的貓狗冷笑梗或互相吐槽，優先安排在質疑、轉折或接話處；不可硬塞、不可連續堆疊，也不可犧牲研究資訊。至少讓觀眾感受到以太喵與比特汪有鮮明個性。雙人接梗的 dialogue 物件請額外標註 mascot_cue（女主持人用 cat、男主持人用 dog）及 interaction_id；同一組相鄰互動使用相同 interaction_id。中性技術說明不必標註，不能為通過驗收而硬塞口頭禪。

【專業研究與寫稿規則】
1. 原稿保真優先：保留原稿真正想回答的問題、最重要的結論、作者獨特的觀察角度、推理順序與最後留下的判斷。不可把有鮮明論點的研究稿磨平成四平八穩、沒有立場重心的百科摘要。
2. 論證鏈完整：每個核心論點盡量依「主張 → 原始證據／數據 → 為何能支持主張 → 對市場或投資人的意義 → 證據限制」呈現。不可只保留結論，卻刪掉讓結論成立的關鍵推理。
3. 章節覆蓋：下列原文主要篇章必須在口播中有實質內容；每個篇章至少有一張專屬投影片，source_sections 只能標記該一個原文篇章標題，並在該頁 dialogue 中真正解釋。不可讓同一張投影片同時標記多個不同篇章，也不可只列標題、只放投影片或在片尾一筆帶過。
4. 保留敘事靈魂：保留原稿最有辨識度的切入問題、重要對比、關鍵反例、代表性案例、作者提出的獨特比喻與結論張力。可以改寫語句讓口語更自然，但不可用泛用開場、制式轉折或空泛勵志句取代原稿特色。
5. 壓縮順序：篇幅不足時，優先刪除重複背景、同義反覆、次要例子與不影響結論的枝節；不得優先刪除核心數據、因果解釋、反方證據、風險限制、關鍵案例或結論成立的必要前提。
6. 事實分級：區分可驗證事實、原稿作者的解讀與本節目的情境推演；重要數字保留日期、單位、比較基準、資料來源與口徑。不得把相關性寫成因果，也不得把模型假設或長期目標改寫成短期預測。
7. 研究深度：依素材實際涵蓋範圍，釐清技術機制、經濟誘因、利益關係人、資金流向、價值捕獲與風險傳導；不得為了顯得專業而添加無關指標。
8. 反方審查：保留原稿提出的反方論點與限制；若原稿沒有反方，才補充有證據基礎的合理替代解釋，不為戲劇效果捏造衝突。
9. 生活比喻是選配：只在能幫助理解時使用，並在比喻後說清楚真實機制；不可用比喻替代技術解釋或數據。
10. 雙人對話：由「男」（比特汪）與「女」（以太喵）自然交流。主持人不是輪流念稿；一方提出問題、質疑或指出矛盾，另一方用原稿證據回答，必要時再追問。頻道支持比特幣長期發展，但不得把長期信念說成價格方向保證；其他資產與具體結論仍須服從證據。
11. 數字不是裝飾：所有會改變結論的重要數字需納入口播並解釋意義；次要數字可省略，避免流水帳。不得更改數字、日期、百分比、價格區間或機構歸屬。
12. 結論忠於原稿：明確交代原稿最終判斷、證據支持範圍、尚未解決的問題，以及什麼新證據會改變判斷；不可自行換成更聳動或更保守的結論。
13. 口語品質：避免「接下來我們來看」「值得注意的是」等制式句連續堆疊；每段都要帶來新資訊、新推理、新例子或有效追問，禁止灌水與重複總結。
14. 來源不足時誠實處理：原稿若有數字或說法缺乏可追溯來源、內部矛盾或資料時間不一致，保留其問題並明確說明，不可擅自補齊或包裝成已驗證事實。
15. closing 必須是 1～2 段自然雙人收尾口播，約 8～12 秒；回扣原稿最終判斷、指出仍待驗證處，最後自然邀請觀眾追蹤《幣看深潛》，不可只靠片尾音樂收尾。
16. 語音情緒標記：在 dialogue.text 自然段落開頭少量使用 [serious]、[analytical]、[debate]、[excited]。嚴肅事實與風險用 [serious]，數據機制解釋用 [analytical]，質疑反問用 [debate]，真正重大且有證據支持的驚喜才用 [excited]。不可每句都標記、不可放在句子中間；這些標記會控制 Google TTS 語速、音高與停頓。
17. 每頁不可只用一段短文帶過；依原文資訊密度安排多輪追問、數據解釋、反方與限制，不得把整章濃縮成一段百科摘要。

1A. 主要篇章清單：
{section_checklist}

【輸出 JSON 結構】只輸出 JSON，不要 markdown 或註解：
{{
  "topic_title": "整集核心主題標題（20 字內、有懸念）",
  "topic_summary": "一句話說明本集深挖的單一主題",
  "broll_keywords": "英文 Pixabay 實景底片關鍵字，逗號分隔，3～5 個",
  "yt_title": "24～42 字元、精準反映本集內容的標題",
  "opening": [{{"role": "男", "text": "開場 20～30 秒切入主題；只有報價與主題直接相關時才提 BTC／ETH"}}],
  "closing_title": "能準確表達本集最後判斷的完整標題",
  "closing": [{{"role": "女", "text": "先用證據收束本集核心判斷，指出仍未知的地方"}}, {{"role": "男", "text": "補充下一個值得觀察的證據，最後自然邀請觀眾追蹤幣看深潛"}}],
  "slides": [
    {{
      "chapter_title": "逐字引用原文一級章節標題",
      "big": "完整呈現本頁主旨的標題，不可截斷專有名詞",
      "slide_type": "comparison|process_flow|timeline_steps|data|metrics|evidence|quote",
      "lines": ["依口播順序排列的畫面要點1", "畫面要點2", "畫面要點3"],
      "flow_steps": [],
      "visual_type": "broll|photo|infographic|native|chart",
      "composition": "full_bleed|split_panel|chart_support|none",
      "visual_query": "精確英文實景搜尋詞",
      "visual_prompt": "具體主體、場景與構圖描述",
      "motion": "auto|slow_zoom_in|slow_zoom_out|pan_left|pan_right|pan_up|pan_down|parallax|static",
      "overlay_text": "可選的短補充重點",
      "emphasis_words": ["關鍵詞"],
      "metrics": [],
      "chart": null,
      "source_sections": ["只能放一個、且必須逐字引用上方清單中的原文一級章節標題"],
      "dialogue": [{{"role": "女", "mascot_cue": "cat", "interaction_id": "exchange_01", "text": "這一頁的完整口播段落"}}]
    }}
  ]
}}

【slides 規則】
- 建議依素材內容安排約 6～12 頁，但不是硬性頁數；可少於或多於此範圍。以完整論點與合理節奏為優先，禁止為湊頁數拆散或重複內容。全部口播加總約 {target_min_chars}～{target_max_chars} 字；這是依原稿長度調整的篇幅參考，不得為了壓進固定片長而犧牲核心論證。
- 每頁 dialogue 依論點複雜度自然安排長度，優先把事件、機制、數據與限制講清楚；生活比喻只在能真正降低理解門檻時使用，不要求每頁都有比喻，也不要求每頁相同字數。
- metrics 只在本頁口播確實解釋且素材有明確證據時才提供，可為 0～4 個；每張 KPI 卡都必須附上 source 原文短句，沒有證據就不輸出，不為填滿版面拆分或重複數字。
- chart 必須附 source 原文短句，且 labels／values 必須能由該證據支持；沒有證據就不要輸出 chart。
- 至少有 2 組可比較的真實數值時才提供 chart；labels 與 values 必須一一對應，不能自行估算。
- lines 保留 2～4 個短分析結論，每行 ≤{MAX_LINE_CHARS} 字，作為 KPI／圖表旁的解讀。
- **畫面與口播順序必須一致**：lines 按照 dialogue 實際講述順序排列，每個 line 都必須在 dialogue 中有明確對應解釋；不可提前顯示尚未講到的結論。
- metrics 按照 dialogue 提及數值的先後排列；口播講到該數值時才顯示相應 KPI。chart 必須在口播開始解釋該比較時才出現。
- dialogue 為該頁要唸的 1～3 段對話，必須解釋畫面 KPI、圖表及其限制。
- big 必須是 8～18 個中文字的完整編輯主標，使用「明確主體＋事件／衝突／影響」結構，直接說明本頁最重要的重點；禁止取 dialogue 第一個句子的前半段、禁止只截取前 6～10 字、禁止泛稱或開場口頭禪。專有名詞、年份、協議名稱與英文詞不得切掉。
- lines 每頁建議 2～4 點，但每點必須是完整意思；不可以為符合字數而刪除句尾。畫面會依實際寬度換行。

【自訂深度素材正文】
{material}
"""


def _transcript_section_has_dedicated_narration(title, slides):
    """Require an exact, single-act slide tag and real narration for verbatim transcripts."""
    for slide in slides or []:
        tags = [
            str(section).strip()
            for section in (slide.get("source_sections") or [])
            if str(section).strip()
        ]
        if tags == [str(title).strip()]:
            dialogue = slide.get("dialogue") or []
            def has_text(item):
                if isinstance(item, dict):
                    return bool(str(item.get("text") or "").strip())
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    return bool(str(item[1] or "").strip())
                return False
            if any(has_text(item) for item in dialogue):
                return True
    return False


def _allocate_transcript_budgets(act_blocks, total_budget):
    """依原稿各幕篇幅分配總口播預算；不使用固定每幕最低字數造成總額膨脹。"""
    titles = list(act_blocks)
    if not titles:
        return {}
    budget = max(len(titles), int(total_budget))
    weights = {title: max(1, len(str(act_blocks[title] or ""))) for title in titles}
    weight_total = sum(weights.values())
    exact = {title: budget * weights[title] / weight_total for title in titles}
    allocated = {title: max(1, int(exact[title])) for title in titles}
    difference = budget - sum(allocated.values())
    if difference > 0:
        order = sorted(titles, key=lambda title: exact[title] - int(exact[title]), reverse=True)
        for title in order[:difference]:
            allocated[title] += 1
    elif difference < 0:
        order = sorted(titles, key=lambda title: exact[title] - int(exact[title]))
        for title in order:
            while difference < 0 and allocated[title] > 1:
                allocated[title] -= 1
                difference += 1
    return allocated


def _condense_transcript_story(material, prices, source_acts, target_min_chars, target_max_chars):
    """逐幕濃縮超長逐字稿；每幕獨立生成、驗證與重試，絕不重寫已通過章節。"""
    rules = mini_story_rules()
    source_acts = [str(title).strip() for title in source_acts if str(title).strip()]
    if not source_acts:
        raise ValueError("逐字稿沒有可濃縮的原始幕次")

    # 「第X幕」逐字稿不一定使用 Markdown H1，必須依實際幕標題切割原文。
    act_blocks = {}
    current_title = None
    current_lines = []
    def flush_act_block():
        if current_title and current_lines:
            act_blocks[current_title] = "\n".join(current_lines).strip()
    for line in (material or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("第") and ("幕：" in stripped or "幕:" in stripped):
            flush_act_block()
            current_title = stripped
            current_lines = [line]
        elif current_title:
            current_lines.append(line)
    flush_act_block()

    missing_source = [title for title in source_acts if not act_blocks.get(title)]
    if missing_source:
        raise ValueError("無法從原稿精確擷取幕次原文：" + "；".join(missing_source[:8]))

    # 濃縮階段與 TTS 前檢查必須使用同一個硬上限，避免前面放行、後面才失敗。
    hard_spoken_limit = min(
        int(target_max_chars * (1 + rules["maximum_overrun_percent"] / 100.0)),
        rules["pre_tts_max_chars"],
    )
    minimum_spoken_chars = int(target_min_chars * rules["minimum_ratio"])
    safe_spoken_budget = max(minimum_spoken_chars, int(hard_spoken_limit * 0.90))
    safe_spoken_budget = min(hard_spoken_limit, safe_spoken_budget)
    # 預留 opening / closing 空間；各幕依原稿長度分配，禁止 45 幕各自套用 220 字下限。
    act_targets = _allocate_transcript_budgets(
        {title: act_blocks[title] for title in source_acts},
        max(len(source_acts), safe_spoken_budget - 180),
    )
    print(
        f"[Minimal] 逐幕總字數預算：安全目標 {safe_spoken_budget:,} 字，"
        f"TTS 前硬上限 {hard_spoken_limit:,} 字；"
        f"各幕依原稿比例分配（不再套用固定單幕最低字數）。"
    )
    print(
        f"[Minimal] 逐幕濃縮啟動：{len(source_acts)} 幕、"
        f"{len(source_acts)} 個獨立驗證單位；不再要求模型一次重寫整份故事。"
    )

    accepted_slides = {}
    accepted_chars = {}
    act_attempts = {title: 0 for title in source_acts}
    batch_size = 3

    def dialogue_chars(slides):
        total = 0
        for slide in slides or []:
            for item in (slide.get("dialogue") or []):
                if isinstance(item, dict):
                    total += len(str(item.get("text") or "").strip())
                elif isinstance(item, (list, tuple)) and len(item) >= 2:
                    total += len(str(item[1] or "").strip())
        return total

    def valid_act_slides(title, slides):
        valid = []
        for slide in slides or []:
            if not isinstance(slide, dict):
                continue
            tags = [str(value).strip() for value in (slide.get("source_sections") or [])]
            if tags == [title] and dialogue_chars([slide]) > 0:
                valid.append(slide)
        return valid

    def make_prompt(titles, repair=False, compact=False):
        source_payload = "\n\n".join(
            f"【原始篇章：{title}】\n{act_blocks[title]}" for title in titles
        )
        target_payload = {
            title: {
                "target_spoken_chars": act_targets[title],
                "already_written_chars": accepted_chars.get(title, 0),
            }
            for title in titles
        }
        existing_payload = {
            title: accepted_slides.get(title, []) for title in titles if title in accepted_slides
        }
        return f"""你是《幣看深潛》的財經研究主筆。請只處理指定的原始幕次，產出可直接播出的精簡深度口播。

【本次任務】
- 只處理以下 {len(titles)} 幕，不可輸出清單以外章節。
- 每幕必須有一張以上專屬投影片；每張 source_sections 只能放該幕完整原標題，逐字相同。
- 每幕口播預算（字元上限）：{json.dumps(target_payload, ensure_ascii=False)}。
- 這是每幕的上限，不是最低字數；不得為了湊字數擴寫，也不得超出分配預算。
- 必須將內容寫在 dialogue.text，不能用 big、lines、visual_prompt 或圖表欄位灌字數。
- 逐幕保留原始命題、關鍵數據與日期、單位、比較基準、技術機制、因果、案例、反方解釋、風險與不確定性。
- 可以刪除重複背景、同義句與冗長轉場；不可捏造原稿沒有的事實，不可改變數字或結論。
- 角色由比特汪（男）與以太喵（女）自然交替；每幕至少 2 段實質對話。雙人接梗的 dialogue 物件請加 mascot_cue（男 dog、女 cat）與 interaction_id；同一組相鄰互動使用相同 interaction_id。
- 不可合併不同幕次，不可把多幕掛在同一張投影片。
- {("這是超標修整任務：以目前已接受版本為基礎，優先刪除重複背景、同義反覆與冗長轉場，將本幕縮短至預算內；必須保留原稿中的核心命題、重要數字與日期、因果、反方解釋、案例、風險及不確定性。不得只刪句尾或截斷段落。" if compact else ("這是補強任務：保留已接受的內容，只補足本幕，不可刪除或縮短已接受口播。" if repair else "這是首次濃縮任務。"))}
- 只輸出合法 JSON：{{"slides":[{{"big":"完整主標","lines":[],"layout":"evidence","flow_steps":[],"metrics":[],"chart":null,"visual_type":"broll","composition":"full_bleed","visual_query":"specific English documentary footage search terms","visual_prompt":"realistic documentary photography","motion":"auto","overlay_text":"","emphasis_words":[],"source_sections":["原始幕標題"],"dialogue":[{{"role":"男","mascot_cue":"dog","interaction_id":"exchange_01","text":"實質口播"}}]}}]}}
- 只回傳本次指定幕次的 slides，不要重送其他章節或整集 opening/closing。

【目前已接受內容（只供避免重複；不可刪改）】
{json.dumps(existing_payload, ensure_ascii=False)}

【本次指定幕次原文】
{source_payload}
"""

    def request_batch(titles, repair=False, compact=False):
        prompt = make_prompt(titles, repair=repair, compact=compact)
        raw = script_writer.call_gemini(
            STORY_SYSTEM_PROMPT + "\n\n" + prompt,
            max_output_tokens=24576,
            timeout=480,
            json_mode=True,
        )
        data = _parse_story_json(raw)
        return [slide for slide in (data.get("slides") or []) if isinstance(slide, dict)]

    def accept_batch(titles, slides):
        accepted = []
        for title in titles:
            valid = valid_act_slides(title, slides)
            if not valid:
                continue
            accepted_slides[title] = valid
            accepted_chars[title] = dialogue_chars(valid)
            accepted.append(title)
        return accepted

    # 小批次首輪：每次最多兩幕，避免大型輸出遺漏尾端章節。
    for offset in range(0, len(source_acts), batch_size):
        batch = source_acts[offset:offset + batch_size]
        for title in batch:
            act_attempts[title] += 1
        try:
            result_slides = request_batch(batch)
            accepted = accept_batch(batch, result_slides)
            missing = [title for title in batch if title not in accepted_slides]
            print(
                f"[Minimal] 首輪幕次 {offset + 1}～{offset + len(batch)}："
                f"成功 {len(accepted)}/{len(batch)} 幕；缺漏 {len(missing)} 幕。"
            )
        except Exception as error:
            missing = list(batch)
            print(
                f"[Minimal] 首輪小批次模型請求失敗（{error}）；"
                "保留已完成幕次，改為逐幕請求，不重做整批。"
            )

        # 只對未通過的幕次逐幕重試；已通過幕次不再送回模型。
        for title in missing:
            recovered = False
            for attempt in range(1, 3):
                act_attempts[title] += 1
                try:
                    retry_slides = request_batch([title], repair=(title in accepted_slides))
                    valid = valid_act_slides(title, retry_slides)
                    if valid:
                        accepted_slides[title] = valid
                        accepted_chars[title] = dialogue_chars(valid)
                        recovered = True
                        print(
                            f"[Minimal] 單幕修復成功：{title}，"
                            f"{accepted_chars[title]:,} 字（第 {attempt} 次）。"
                        )
                        break
                except Exception as error:
                    print(f"[Minimal] 單幕修復暫時失敗：{title}｜{error}")
            if not recovered:
                print(f"[Minimal] 單幕修復仍未成功：{title}")

    still_missing = [title for title in source_acts if title not in accepted_slides]
    if still_missing:
        raise ValueError(
            "逐幕濃縮後仍缺少獨立口播，停止製片：" + "；".join(still_missing[:8])
        )

    # 逐幕補足字數：只重送低於該幕配置目標的章節，並且只接受更完整的版本。
    for round_index in range(1, 3):
        current_total = sum(accepted_chars.values())
        if current_total >= int(target_min_chars * rules["minimum_ratio"]):
            break
        underlength = [
            title for title in source_acts
            if accepted_chars.get(title, 0) < int(act_targets[title] * rules["minimum_ratio"])
        ]
        if not underlength:
            underlength = sorted(
                source_acts, key=lambda title: accepted_chars.get(title, 0) / max(1, act_targets[title])
            )[:max(1, min(4, len(source_acts)))]
        print(
            f"[Minimal] 第 {round_index}/2 輪逐幕篇幅補強："
            f"目前 {current_total:,} 字；本輪只處理 {len(underlength)} 幕。"
        )
        for title in underlength:
            try:
                expanded_slides = request_batch([title], repair=True)
                expanded_valid = valid_act_slides(title, expanded_slides)
                expanded_chars = dialogue_chars(expanded_valid)
                if expanded_valid and expanded_chars > accepted_chars.get(title, 0):
                    accepted_slides[title] = expanded_valid
                    accepted_chars[title] = expanded_chars
                    print(f"[Minimal] 幕次補強採用：{title}｜{expanded_chars:,} 字。")
                else:
                    print(f"[Minimal] 幕次補強未增加有效口播，保留原稿：{title}。")
            except Exception as error:
                print(f"[Minimal] 幕次補強請求失敗，保留已驗證版本：{title}｜{error}")

    # 模型偶爾會超出單幕預算；自動重寫超額章節，不再直接讓整集因少量超標失敗。
    # 只修整超額幕次，並且只接受「更短且仍有足夠內容」的版本。
    for compact_round in range(1, 3):
        current_spoken_estimate = sum(accepted_chars.values()) + 160
        if current_spoken_estimate <= safe_spoken_budget:
            break
        needed_reduction = current_spoken_estimate - safe_spoken_budget
        candidates = sorted(
            [
                title for title in source_acts
                if accepted_chars.get(title, 0) > act_targets.get(title, 0)
            ],
            key=lambda title: accepted_chars.get(title, 0) - act_targets.get(title, 0),
            reverse=True,
        )
        if not candidates:
            candidates = sorted(
                source_acts, key=lambda title: accepted_chars.get(title, 0), reverse=True
            )
        selected = []
        possible_reduction = 0
        for title in candidates:
            selected.append(title)
            possible_reduction += max(
                0, accepted_chars.get(title, 0) - int(act_targets.get(title, 0) * 0.92)
            )
            if possible_reduction >= needed_reduction * 1.15:
                break
        if not selected:
            break
        print(
            f"[Minimal] 第 {compact_round}/2 輪超標自動修整："
            f"目前約 {current_spoken_estimate:,} 字，安全目標 {safe_spoken_budget:,} 字；"
            f"只重寫 {len(selected)} 幕，不動其他已驗證章節。"
        )
        changed_this_round = False
        for offset in range(0, len(selected), batch_size):
            batch = selected[offset:offset + batch_size]
            try:
                compacted_slides = request_batch(batch, compact=True)
            except Exception as error:
                print(f"[Minimal] 超標修整批次失敗，保留原稿：{error}")
                continue
            for title in batch:
                compacted_valid = valid_act_slides(title, compacted_slides)
                compacted_chars = dialogue_chars(compacted_valid)
                minimum_keep = max(80, int(act_targets.get(title, 0) * 0.70))
                previous_chars = accepted_chars.get(title, 0)
                if (
                    compacted_valid
                    and minimum_keep <= compacted_chars < previous_chars
                ):
                    accepted_slides[title] = compacted_valid
                    accepted_chars[title] = compacted_chars
                    changed_this_round = True
                    print(
                        f"[Minimal] 超標修整採用：{title}｜"
                        f"{previous_chars:,} → {compacted_chars:,} 字。"
                    )
                else:
                    print(
                        f"[Minimal] 超標修整未取得更佳版本，保留原稿：{title}｜"
                        f"原 {previous_chars:,} 字、新 {compacted_chars:,} 字。"
                    )
        if not changed_this_round:
            print("[Minimal] 本輪沒有可安全採用的縮短版本，停止重試。")
            break

    slides = []
    for title in source_acts:
        slides.extend(accepted_slides[title])

    story_data = {
        "topic_title": (re.search(r"^主題[：:]\s*(.+)$", material or "", re.MULTILINE) or [None, "深度專題"])[1][:40],
        "topic_summary": "依照原始研究逐幕整理的深度專題",
        "broll_keywords": "bitcoin blockchain cryptography financial market",
        "yt_title": "幣看深潛｜深度研究專題",
        "opening": [{"role": "男", "text": "歡迎收看《幣看深潛》。今天我們依照完整研究逐幕拆解核心證據、技術機制與風險。"}],
        "closing_title": "研究結論與仍待驗證的風險",
        "closing": [
            {"role": "女", "text": "以上分析區分了原始證據、合理推論與仍待驗證的部分。"},
            {"role": "男", "text": "這裡是《幣看深潛》，持續追蹤證據、尊重風險。節目內容僅供教育研究，不構成投資建議。"},
        ],
        "slides": slides,
    }
    raw_story = json.dumps(story_data, ensure_ascii=False)
    # 原始 JSON 先做逐幕精確標籤驗證，再交給共用標準化器。
    for title in source_acts:
        if not valid_act_slides(title, slides):
            raise ValueError(f"幕次標籤或口播驗證失敗：{title}")
    story = _normalize_story(raw_story, [], prices, require_source=True)
    normalized_slides = story.get("slides") or []
    normalized_invalid = [
        index + 1 for index, slide in enumerate(normalized_slides)
        if len(slide.get("source_sections") or []) != 1
        or not any(str(text).strip() for _role, text in (slide.get("dialogue") or []))
    ]
    if len(normalized_slides) != len(slides) or normalized_invalid:
        raise ValueError(
            f"逐幕濃縮標準化後不完整：原始 {len(slides)} 頁、"
            f"標準化 {len(normalized_slides)} 頁、無效頁 {normalized_invalid[:8]}"
        )

    spoken_chars = (
        sum(len(text) for _, text in (story.get("opening") or []))
        + sum(len(text) for slide in normalized_slides for _, text in slide.get("dialogue") or [])
        + sum(len(text) for _, text in (story.get("closing") or []))
    )
    minimum_spoken_chars = int(target_min_chars * rules["minimum_ratio"])
    if spoken_chars < minimum_spoken_chars:
        raise ValueError(
            f"逐幕濃縮後口播只有 {spoken_chars:,} 字，低於最低要求 "
            f"{minimum_spoken_chars:,} 字；各幕均已獨立補強，拒絕產生過短節目。"
        )
    maximum_spoken_chars = hard_spoken_limit
    if spoken_chars > maximum_spoken_chars:
        raise ValueError(
            f"逐幕自動修整後仍有 {spoken_chars:,} 字，超過 TTS 前共用硬上限 "
            f"{maximum_spoken_chars:,} 字（目標上限 {target_max_chars:,} 字、"
            f"濃縮容許超出 {rules['maximum_overrun_percent']:.0f}%、"
            f"TTS 前上限 {rules['pre_tts_max_chars']:,} 字）；"
            "為避免進入 TTS 後再次失敗，本次停止製片。"
        )

    story["_transcript_spoken_chars"] = spoken_chars
    story["_transcript_act_count"] = len(source_acts)
    story["_transcript_condensed"] = True
    integrity_report = build_integrity_report(
        "mini_story",
        {"source_chars": len(material or ""), "source_sections": len(source_acts),
         "section_titles": source_acts},
        {"normalized_spoken_chars": spoken_chars,
         "source_to_spoken_ratio": round(spoken_chars / max(1, len(material or "")), 4),
         "target_min_chars": target_min_chars, "target_max_chars": target_max_chars,
         "section_coverage_count": len(source_acts),
         "section_coverage_ratio": 1.0,
         "tts_chars_pending": True, "tts_duration_pending": True},
        slides=normalized_slides,
        metadata={"sections": source_acts, "topic_title": story.get("topic_title", ""),
                  "condensed_transcript": True, "repair_mode": "act_by_act"},
    )
    story["content_integrity"] = integrity_report
    write_integrity_report(integrity_report)
    print(
        f"[Minimal] 逐幕濃縮完成：{spoken_chars:,} 字、"
        f"{len(source_acts)} 幕、{len(normalized_slides)} 頁；"
        f"目標 {target_min_chars:,}～{target_max_chars:,} 字。"
    )
    return story


def build_custom_story(material, prices):
    """只接受 ChatGPT 預製片 JSON；完整且未超長的逐字稿可沿用確定性分鏡。

    Mini Story 的 GitHub Actions 不再負責編劇、濃縮、補寫或修復 JSON，
    避免執行時消耗 Gemini/OpenRouter 額度，也避免不同模型改寫已核准的研究稿。
    """
    prebuilt_name = os.path.basename(os.environ.get("MINI_STORY_PREBUILT_FILE", "CHATGPT_MINI_STORY.json"))
    prebuilt_path = os.path.join(BASE_DIR, prebuilt_name)
    if os.path.isfile(prebuilt_path):
        target_min_chars, target_max_chars = _custom_target_range(material)
        story, audit = load_prebuilt_story(
            material=material,
            source_path=_chatgpt_path(),
            prebuilt_path=prebuilt_path,
            prices=prices,
            required_sections=_extract_source_sections(material),
            target_min_chars=target_min_chars,
            target_max_chars=target_max_chars,
            normalizer=_normalize_story,
        )
        print(
            "[Minimal] ChatGPT 預製片 JSON 驗證通過："
            f"{audit['section_count']} 幕、{audit['slide_count']} 頁、"
            f"{audit['spoken_chars']:,} 字；來源 SHA-256 已核對。"
        )
        return story

    transcript_markers = sum(
        1 for line in (material or "").splitlines()
        if line.strip().startswith(("主持人 A：", "主持人 A:", "主持人 B：", "主持人 B:"))
    )
    act_markers = len(_extract_transcript_act_sections(material))
    if act_markers >= 2 and transcript_markers >= 4:
        data = build_transcript_story_data(material)
        target_min_chars, target_max_chars = _custom_target_range(material)
        if data["_transcript_spoken_chars"] > target_max_chars:
            raise RuntimeError(
                "CHATGPT.TXT 是超長逐字稿，但缺少 CHATGPT_MINI_STORY.json。"
                "請由 ChatGPT 預先完成逐幕濃縮與分鏡，並提供與原稿 SHA-256 相符的 JSON；"
                "本次不會呼叫 Gemini，也不會在 GitHub Actions 內改寫原稿。"
            )
        story = _normalize_story(
            json.dumps(data, ensure_ascii=False), [], prices, require_source=True
        )
        stance_metrics = validate_channel_stance(story)
        print(
            "[Minimal] 頻道立場檢查："
            + ("本集涉及比特幣，已自然表達長期立場。" if stance_metrics["channel_stance_required"] else "本集主題不需硬帶入比特幣立場。")
        )
        required_sections = _extract_source_sections(material)
        missing = [
            section for section in required_sections
            if not _transcript_section_has_dedicated_narration(section, data["slides"])
        ]
        if data["_transcript_spoken_chars"] < target_min_chars or missing:
            raise ValueError(
                "完整逐字稿未通過篇幅或章節驗證，請提供 CHATGPT_MINI_STORY.json；"
                f"口播 {data['_transcript_spoken_chars']:,} 字，"
                f"最低 {target_min_chars:,} 字，缺漏章節 {missing[:6]}。"
            )
        print(
            "[Minimal] 未提供預製 JSON；完整逐字稿符合篇幅，"
            "使用確定性分鏡（不呼叫生成式 AI）："
            f"{data['_transcript_act_count']} 幕、{len(story['slides'])} 頁。"
        )
        return story

    raise RuntimeError(
        "Mini Story 缺少 CHATGPT_MINI_STORY.json。"
        "請在準備 CHATGPT.TXT 時，同步由 ChatGPT 產生預製片 JSON；"
        "此流程不再使用 Gemini、OpenRouter 或其他模型代寫。"
    )


# ── 極簡高留白舞台 HTML ──────────────────────────────────
def synth_dialogues(groups, prefix, production_core=None):
    """相容入口：單組口播也透過 Daily／Mini Story 共用 ProductionCore 批次服務。"""
    core = production_core or ProductionCore("minimal_story", broll_engine=broll_engine)
    results = core.synthesize_segments(
        enumerate(groups),
        lambda item: media_engine.synth_audio_segment(
            item, prefix, voice_profile=CHANNEL_TTS_PROFILE
        ),
        max_workers=5,
        context="Mini Story",
    )
    return results


def concat_audio(files, out_name, production_core=None):
    """Backward-compatible wrapper over the shared ordered audio assembler."""
    core = production_core or ProductionCore("minimal_story")
    core.assemble_audio_segments(
        files,
        f"{out_name}.txt",
        out_name,
        absolute_paths=True,
        context="Mini Story",
    )
    return out_name

def distribute_reveal(n_lines, total_dur, dialogue_segments=None):
    """相容入口：依 TTS 句長與文字長度安排重點揭示時間。"""
    return _distribute_reveal_impl(n_lines, total_dur, dialogue_segments)

# ── Mini Story ASS 字幕（保留舊入口相容介面） ────────────
def _fmt_ass(seconds):
    return _fmt_story_ass_impl(seconds)


def _clean_subtitle_text(text):
    return _clean_story_subtitle_impl(text, presentation)


def _split_ass_subtitle(text, max_width, font_size=54):
    return _split_story_subtitle_impl(
        text, max_width, media_engine, font_size=font_size
    )


def build_ass(events, out_path, **options):
    return _build_story_ass_impl(
        events,
        out_path,
        main_width=options.pop('main_width', MAIN_W),
        main_height=options.pop('main_height', MAIN_H),
        media_engine=media_engine,
        presentation=presentation,
        **options,
    )


# ── 把開場＋各頁整理成統一頁面列表 ────────────────────────
def _split_summary_lines(summary):
    summary = presentation.sanitize_text(summary or "")
    if not summary:
        return ["今日最關鍵的一件事"]
    parts = [p for p in re.split(r"[，。；、,;\n]+", summary) if p.strip()]
    lines = []
    for part in parts:
        piece = part.strip()
        if piece:
            lines.append(piece)
    return lines or [summary]


def _story_visual_query_is_specific(value):
    """Reject generic crypto/finance searches that cannot describe this slide's actual scene."""
    generic = {
        "bitcoin", "btc", "crypto", "cryptocurrency", "blockchain", "finance",
        "financial", "research", "documentary", "data", "chart", "market",
        "trading", "coin", "network", "digital", "technology", "token",
        "price", "investment", "asset", "assets",
    }
    words = set(re.findall(r"[a-z0-9]+", str(value or "").lower()))
    return len(words - generic) >= 2


def _story_query_tokens(value):
    """Return meaningful English scene terms, excluding coin names and generic labels."""
    generic = {
        "bitcoin", "btc", "ethereum", "eth", "xrp", "cardano", "solana",
        "crypto", "cryptocurrency", "blockchain", "finance", "financial",
        "research", "documentary", "data", "chart", "market", "trading",
        "coin", "network", "digital", "technology", "token", "price",
        "investment", "asset", "assets", "photo", "video", "footage",
        "realistic", "illustrating", "showing",
    }
    return {
        word for word in re.findall(r"[a-z0-9]+", str(value or "").lower())
        if len(word) > 2 and word not in generic and not word.isdigit()
    }


def _resolve_story_broll_query(page):
    """Prefer a model-authored scene query only when it agrees with the spoken content.

    AI often knows the precise scene better than broad keyword rules, but a specific-
    looking query can still describe the wrong subject. Require at least two meaningful
    scene terms to agree with a deterministic title/narration interpretation.
    """
    page = page if isinstance(page, dict) else {}
    title = str(page.get("big") or page.get("title") or "").strip()
    lines = [str(value) for value in (page.get("lines") or []) if str(value).strip()]
    dialogue = []
    for group in (page.get("dialogue") or []):
        if isinstance(group, dict):
            value = group.get("text") or ""
        elif isinstance(group, (tuple, list)) and len(group) > 1:
            value = group[1]
        else:
            value = ""
        if str(value).strip():
            dialogue.append(str(value).strip())
    body = " ".join(lines + dialogue)

    title_query = presentation.assign_broll_query({
        "title": title, "body": "", "layout": "minimal_story",
    })
    narration_query = presentation.assign_broll_query({
        "title": title, "body": body, "layout": "minimal_story",
    })
    authored_query = str(
        page.get("visual_query") or page.get("broll_query") or ""
    ).strip()
    # assign_broll_query returns comma-separated alternatives. Validate each scene
    # independently; the slide title is the primary subject and narration is secondary.
    def scene_candidates(value):
        return [
            candidate.strip()
            for candidate in re.split(r"[,，;；\n]+", str(value or ""))
            if candidate.strip() and _story_visual_query_is_specific(candidate)
        ]

    title_candidates = scene_candidates(title_query)
    narration_candidates = scene_candidates(narration_query)
    mapped_queries = title_candidates + narration_candidates

    if _story_visual_query_is_specific(authored_query):
        reference_queries = title_candidates or narration_candidates
        if not reference_queries:
            return authored_query
        authored_terms = _story_query_tokens(authored_query)
        if any(
            len(authored_terms & _story_query_tokens(mapped)) >= 2
            for mapped in reference_queries
        ):
            return authored_query

    for candidate in mapped_queries:
        if candidate:
            return candidate
    return authored_query if _story_visual_query_is_specific(authored_query) else ""


def build_pages(story):
    # 防呆：story 若為 None／非 dict（上游漏回傳）一律降級為空 dict，確保 .get 不崩潰。
    if not isinstance(story, dict):
        story = {}
    # 防呆：topic_title／各字串欄位若為 None（模型漏填）不得拋出 TypeError。
    topic_title = (
        story.get("topic_title") or story.get("title") or "今日市場深度聚焦"
    ).strip()
    pages = []
    pages.append(
        {
            "big": topic_title,
            "lines": _split_summary_lines(story.get("topic_summary") or ""),
            "dialogue": story.get("opening") or [],
        }
    )
    for slide in story.get("slides") or []:
        visual_type = slide.get("visual_type") or "broll"
        composition = str(slide.get("composition") or "").strip().lower()
        if composition not in {"full_bleed", "split_panel", "chart_support", "none"}:
            composition = "none" if visual_type in {"chart", "native"} or slide.get("chart") else "full_bleed"
        pages.append(
            {
                "big": (slide.get("big") or "").strip(),
                "lines": slide.get("flow_steps") or slide.get("lines") or [],
                "layout": slide.get("layout") or "",
                "flow_steps": slide.get("flow_steps") or [],
                "motion": slide.get("motion") or "auto",
                "metrics": slide.get("metrics") or [],
                "chart": slide.get("chart"),
                # Preserve AI-authored visual direction; dropping these fields here
                # forced the renderer to guess generic Bitcoin/finance searches.
                "visual_type": visual_type,
                "composition": composition,
                "visual_query": slide.get("visual_query") or slide.get("broll_query") or "",
                "visual_prompt": slide.get("visual_prompt") or "",
                "overlay_text": slide.get("overlay_text") or "",
                "emphasis_words": slide.get("emphasis_words") or [],
                "transition": slide.get("transition") or "",
                "dialogue": slide.get("dialogue") or [],
            }
        )
        # NotebookLM Studio matching happens on story["slides"]. Preserve its
        # page identity, score and content hash through this second page-building
        # boundary; otherwise the renderer silently drops every matched page.
        for metadata_key in (
            "notebooklm_slide_path", "notebooklm_slide_sha256",
            "notebooklm_slide_page", "notebooklm_slide_score",
            "notebooklm_slide_score_components", "notebooklm_slide_title",
            "notebooklm_motion", "visual_direction", "narrative_role", "visual_beat",
        ):
            if metadata_key in slide:
                pages[-1][metadata_key] = slide[metadata_key]
    closing = story.get("closing") or []
    if closing:
        # Closing dialogue belongs exclusively to the narration/subtitle timeline.
        # Never reuse spoken sentences as slide copy; the closing card shows its
        # editorial title only unless a separate, explicitly authored summary exists.
        closing_summary = story.get("closing_summary") or ""
        pages.append({
            "big": story.get("closing_title") or "本集最後判斷",
            "lines": _split_summary_lines(closing_summary) if closing_summary else [],
            "metrics": [], "chart": None, "dialogue": closing,
        })

    # Include opening and closing cards in the episode-level visual distribution.
    layout_counts = assign_story_layouts(pages)
    distinct_layouts = len(layout_counts)
    print(
        "[Minimal Layout QA] 本集版型分布："
        + json.dumps(layout_counts, ensure_ascii=False)
        + f"｜共 {distinct_layouts} 種版型"
    )
    if len(pages) >= 5 and distinct_layouts < 3:
        print(
            "[Minimal Layout QA] 品質提醒：本集可用頁數已達 5 頁，"
            "但可辨識版型少於 3 種；請檢查 AI 是否忽略場景與內容版型指示。"
        )
    with open("story_layout_audit.json", "w", encoding="utf-8") as handle:
        json.dump({
            "slide_count": len(pages),
            "distinct_layout_count": distinct_layouts,
            "layout_distribution": layout_counts,
            "slides": [
                {"slide": index, "title": page.get("big", ""), "layout": page.get("layout", "quote")}
                for index, page in enumerate(pages, 1)
            ],
            "warning": bool(len(pages) >= 5 and distinct_layouts < 3),
        }, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return pages


def _max_story_narration_seconds():
    """Return the configurable hard safety ceiling for measured Mini Story TTS."""
    minutes = mini_story_rules()["max_narration_minutes"]
    return minutes * 60.0


def _story_visual_timeline_origin(page_data):
    """Use the same absolute clock as TTS, including the intro before narration."""
    if not page_data:
        return 0.0
    return round(float(page_data[0].get("start", 0.0)), 3)

def _story_spoken_char_count(story):
    """Count narration only; slide copy and metadata do not affect TTS duration."""
    groups = list(story.get("opening") or [])
    groups.extend(
        item for slide in (story.get("slides") or [])
        for item in (slide.get("dialogue") or [])
    )
    groups.extend(story.get("closing") or [])
    total = 0
    for item in groups:
        if isinstance(item, dict):
            total += len(str(item.get("text") or "").strip())
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            total += len(str(item[1] or "").strip())
    return total


def _max_story_pre_tts_chars():
    """Configurable pre-TTS character ceiling; measured TTS duration remains authoritative."""
    return mini_story_rules()["pre_tts_max_chars"]


def _ensure_nonempty_file(path, label):
    return _ensure_nonempty_file_impl(path, label, context="Minimal")


# ── 主片合成 ─────────────────────────────────────────────
def _mux_story_avatars(video_path, audio_path, output_path, subtitle_path, speaker_intervals, speech_start, speech_end, reaction_intervals=None):
    """Minimal Story 使用共用主片主持人合成器，僅提供自己的字幕與時間軸。"""
    try:
        return _mux_speaker_avatars(
            video_path, audio_path, output_path,
            speaker_intervals, speech_start, speech_end,
            create_speaker_avatars=media_engine.create_speaker_avatars,
            video_fps=FPS,
            video_crf=media_engine.VIDEO_CRF,
            subtitle_path=subtitle_path,
            reaction_intervals=reaction_intervals,
            audio_bitrate="192k",
            movflags="+faststart",
            capture_output=True,
        )
    except subprocess.CalledProcessError as error:
        print("[Minimal] VTuber 雙人動畫合成失敗：")
        print((error.stderr or "")[-3000:])
        raise


def _write_story_scene_preflight(report, path="story_scene_preflight.json"):
    """Persist scene-by-scene QA evidence immediately so failed runs remain diagnosable."""
    report["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["completed_scenes"] = len(report.get("scenes") or [])
    report["fallback_scene_count"] = sum(
        1 for item in report.get("scenes") or []
        if item.get("decision") == "recovered_with_native_fallback"
    )
    report["failed_scene_count"] = sum(
        1 for item in report.get("scenes") or []
        if item.get("status") == "failed"
    )
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temporary, path)


def _audit_story_scene_preflight(video_path, duration, query, composition, *, has_broll):
    """Fast per-slide gate: validate the encoded segment, detect black frames, and score B-roll."""
    from media.ffmpeg_utils import verify_media_output
    from media.visual_qa import analyze_rendered_video, audit_rendered_scene_relevance

    actual_duration = verify_media_output(
        video_path, expected_duration=duration, tolerance=1.25, require_audio=False
    )
    frame_qa = analyze_rendered_video(
        video_path, actual_duration, pipeline="story", label="short",
        sample_interval_seconds=1.0, max_samples=24,
    )
    hard_frame_warnings = [
        item for item in (frame_qa.get("warnings") or [])
        if item.get("code") in {"dark_frames_detected", "no_frames_sampled"}
    ]
    relevance = {
        "status": "not_applicable", "attempted": 0, "accepted": 0,
        "rejected": 0, "unavailable": 0, "scenes": [],
    }
    if has_broll and query:
        relevance = audit_rendered_scene_relevance(
            video_path,
            [{
                "segment": 1,
                "source": "pixabay",
                "query": query,
                "start_seconds": 0.0,
                "end_seconds": float(actual_duration),
                "pixabay_seconds": (
                    float(actual_duration)
                    if str(composition or "").lower() == "side_panel"
                    else min(float(actual_duration), 4.2, max(1.8, float(duration) * 0.32))
                ),
                "composition": composition,
            }],
            max_scenes=1,
        )
    return {
        "status": "failed" if hard_frame_warnings else (
            "warning" if (
                frame_qa.get("warnings")
                or relevance.get("status") in {"warning", "unavailable", "partial", "skipped"}
            ) else "passed"
        ),
        "duration_seconds": round(actual_duration, 3),
        "frame_qa": frame_qa,
        "hard_frame_warnings": hard_frame_warnings,
        "scene_relevance": relevance,
        "relevance_status": relevance.get("status"),
    }


def _synthesize_story_dialogue_with_checkpoint(production_core, dialogue_groups, checkpoint):
    """Persist utterance cache files before later audio assembly or scene rendering."""
    try:
        grouped_synth = production_core.synthesize_grouped_segments(
            dialogue_groups,
            lambda item: media_engine.synth_audio_segment(
                item, "story_line", voice_profile=CHANNEL_TTS_PROFILE
            ),
            max_workers=5,
            context="Mini Story",
        )
    except Exception:
        try:
            checkpoint.flush(force=True)
        except Exception as checkpoint_error:
            print(
                "::warning::[Mini Story Checkpoint] TTS 失敗後保存快取也發生錯誤："
                f"{type(checkpoint_error).__name__}: {checkpoint_error}"
            )
        raise
    # Save all completed TTS before per-page concatenation. A later audio,
    # layout, browser, or render failure must not discard successfully synthesized
    # utterances from this run.
    checkpoint.flush(force=True)
    flat_dialogues = [dialogue for group in dialogue_groups for dialogue in group]
    flat_results = [row for group in grouped_synth for row in group]
    write_voice_delivery_audit(
        "story_voice_delivery_audit.json",
        "mini_story",
        flat_dialogues,
        flat_results,
        CHANNEL_TTS_PROFILE,
        presentation.infer_emotion,
    )
    return grouped_synth


def render_main_story(story, production_core=None):
    production_core = production_core or ProductionCore(
        "minimal_story", broll_engine=broll_engine
    )
    # Reject overlength scripts before generating any TTS files. The later measured
    # duration gate remains authoritative because speaking rate varies by language.
    spoken_chars = _story_spoken_char_count(story)
    pre_tts_limit = _max_story_pre_tts_chars()
    print(f"[Minimal] TTS 前口播字數檢查：{spoken_chars:,}/{pre_tts_limit:,} 字。")
    if spoken_chars > pre_tts_limit:
        raise RuntimeError(
            f"[Minimal] 口播 {spoken_chars:,} 字超過 TTS 前置篇幅上限 "
            f"{pre_tts_limit:,} 字；尚未產生任何語音檔。"
            "請先依原稿逐幕濃縮並重新通過章節完整性驗證；不會截斷或跳過章節。"
        )
    pages = build_pages(story)
    checkpoint = StoryCheckpoint(story, enabled=not IS_TEST)
    checkpoint.restore()
    os.environ["MINI_STORY_TTS_CACHE_DIR"] = checkpoint.tts_cache_dir
    print(f"[Mini Story Checkpoint] 主題指紋={checkpoint.story_id}｜已恢復 {checkpoint.restored_scene_count} 幕")
    production_plan = ProductionPlan.from_story(story, pages)
    production_core.begin_episode(plan=production_plan)
    main_broll_scope = production_core.begin_broll_output("main")

    # Mini Story 主片沿用 Daily 共用品牌片頭素材與合成規格。
    has_intro_video = os.path.isfile("info.mp4") and os.path.isfile("info.mp3")
    if not has_intro_video:
        raise RuntimeError(
            "Mini Story 主片缺少共用品牌片頭素材 info.mp4／info.mp3；"
            "為避免無品牌影片被當成正式成品，不繼續輸出。"
        )
    intro_animation_duration = 15.0
    topic_bridge_duration = 4.5
    intro_duration = prepare_intro_audio(
        "info.mp3", "intro_cut.mp3",
        target_duration=intro_animation_duration + topic_bridge_duration,
        fade_duration=1.5,
        sample_rate=24000, channels=1, bitrate="64k",
        loop_source=True,
    )
    create_brand_intro_frame(
        MAIN_W, MAIN_H, media_engine.get_system_font_path,
        title="《幣看深潛》",
        subtitle="以太喵 × 比特汪｜加密資產深度解析",
        title_font_size=60, subtitle_font_size=51,
        title_y=837, subtitle_y=918,
        inner_frame={"rectangle": (606, 74, 1314, 782), "color": "#fbbf24", "width": 6},
        accent_lines=(
            {"coordinates": (60, 60, 270, 60), "color": "#38bdf8", "width": 3},
            {"coordinates": (1650, 1020, 1860, 1020), "color": "#38bdf8", "width": 3},
        ),
    )
    source_frame_count = probe_video_frame_count("info.mp4")
    intro_filter, intro_geometry = build_intro_animation_filter(
        MAIN_W, MAIN_H, intro_animation_duration, FPS, source_frame_count
    )
    print(f"[Mini Story Intro] contain safe area: {intro_geometry}")
    render_intro_video(
        ["-loop", "1", "-framerate", str(FPS), "-i", "intro_frame.png", "-i", "info.mp4"],
        intro_filter, "output", "intro.mp4",
        duration=intro_animation_duration, fps=FPS,
        crf=media_engine.VIDEO_CRF, preset="medium",
    )
    topic_title = (
        (pages[0].get("big") if pages and isinstance(pages[0], dict) else "")
        or story.get("topic_title")
        or story.get("title")
        or "本集核心議題"
    )
    create_topic_bridge_video(
        topic_title,
        "以太喵 × 比特汪｜先看核心問題，再逐步拆解證據與影響",
        media_engine.get_system_font_path,
        output_path="topic_bridge.mp4",
        frame_path="topic_bridge.png",
        width=MAIN_W,
        height=MAIN_H,
        duration=topic_bridge_duration,
        fps=FPS,
        crf=media_engine.VIDEO_CRF,
    )

    # 1. 所有頁面的 TTS 一次送入共用 worker pool；完成後再依頁面還原，
    #    避免舊架構逐頁等待 TTS、讓同一支影片的 TTS 批次彼此序列化。
    page_data = []
    subtitle_events = []
    narration_segments = []
    narration_timeline = NarrationTimeline(start_time=intro_duration)
    speaker_intervals = narration_timeline.speaker_intervals
    all_audio = []
    dialogue_groups = [list(page.get("dialogue") or []) for page in pages]
    grouped_synth = _synthesize_story_dialogue_with_checkpoint(
        production_core, dialogue_groups, checkpoint
    )
    for page_index, (page, groups, synth) in enumerate(
        zip(pages, dialogue_groups, grouped_synth)
    ):
        page_start = narration_timeline.cursor
        page_audio = []
        reveal_segments = []
        for local_index, (global_index, fn, display, dur) in enumerate(synth):
            role = groups[local_index][0] if local_index < len(groups) else "男"
            narration_segments.append(
                production_core.append_narration_segment(
                    narration_timeline, role, dur, display,
                    len(narration_segments) + 1,
                )
            )
            segment = narration_segments[-1]
            segment_end = narration_timeline.cursor
            segment_start = segment_end - float(dur)
            subtitle_events.append((segment_start, segment_end, display))
            page_audio.append(fn)
            reveal_segments.append(
                (groups[local_index][1] if local_index < len(groups) else display, dur)
            )
        page_dur = narration_timeline.cursor - page_start
        page_audio_path = concat_audio(page_audio, f"story_page_{page_index}.mp3", production_core)
        reveal = distribute_reveal(
            len(page["lines"]), page_dur, reveal_segments
        )
        page_data.append(
            {
                "page": page,
                "dur": page_dur,
                "audio": page_audio_path,
                "reveal": reveal,
                "start": page_start,
            }
        )
        all_audio.append(page_audio_path)

    dialogue_end = narration_timeline.cursor
    max_narration_seconds = _max_story_narration_seconds()
    if dialogue_end > max_narration_seconds:
        raise RuntimeError(
            f"[Minimal] TTS 實際旁白 {dialogue_end / 60:.1f} 分鐘，"
            f"超過安全上限 {max_narration_seconds / 60:.1f} 分鐘；"
            "停止昂貴的逐頁動畫渲染，請先調整稿件篇幅，不會截斷旁白。"
        )
    print(
        f"[Minimal] TTS 時長閘門通過：{dialogue_end / 60:.1f} 分鐘，"
        f"上限 {max_narration_seconds / 60:.1f} 分鐘。"
    )

    # 輸出口播／畫面時間軸，方便逐頁核對資料卡是否在正確口播進度浮現。
    visual_timeline = []
    for page_index, item in enumerate(page_data, 1):
        reveal = item["reveal"]
        if any(reveal[i] > reveal[i + 1] for i in range(len(reveal) - 1)):
            raise RuntimeError(
                f"[Minimal] 第 {page_index} 頁資料卡時間軸不是遞增順序：{reveal}"
            )
        visual_timeline.append({
            "page": page_index,
            "visual_type": item["page"].get("visual_type") or "broll",
            "composition": item["page"].get("composition") or "full_bleed",
            "start_seconds": round(item["start"], 3),
            "duration_seconds": round(item["dur"], 3),
            "insight_reveal_seconds": reveal,
            "metric_reveal_seconds": [
                reveal[min(i, len(reveal) - 1)] for i in range(len(item["page"].get("metrics") or []))
            ] if reveal else [],
            "chart_reveal_seconds": reveal[0] if reveal else 0.0,
            "background_video_continues": True,
        })
    with open("story_visual_timeline.json", "w", encoding="utf-8") as handle:
        json.dump(visual_timeline, handle, ensure_ascii=False, indent=2)
    print(
        f"[Minimal] 口播畫面時間軸完成：{len(visual_timeline)} 頁；"
        "資料卡按實際 TTS 句長排程，背景影片不受前景動畫影響。"
    )

    # 2. 用 Revideo 逐幕產生動態畫面；保存版型、影格與場景契約稽核。
    story_layout_audit_path = "story_slide_layout_audit.jsonl"
    with open(story_layout_audit_path, "w", encoding="utf-8"):
        pass
    revideo_enabled = os.getenv("REVIDEO_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    playwright_context = nullcontext(None) if revideo_enabled else sync_playwright()
    with playwright_context as playwright:
        browser = None if revideo_enabled else playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        try:
            if not production_core.has_broll_api_key():
                print("[Minimal] 未設定 PIXABAY_API_KEY；本集將嘗試使用可用實景素材，失敗時以動態背景備援，不中斷製片。")
            slide_videos = []
            broll_manifest = []
            write_visual_usage_report("mini_story", broll_manifest, status="in_progress")
            broll_reel_metrics = {}
            # B-roll manifest timestamps must share the narration clock. The first
            # slide starts after the intro; zero-based B-roll time shifts every
            # scene early and makes the final narration appear visually uncovered.
            visual_timeline_cursor = _story_visual_timeline_origin(page_data)
            scene_preflight = {
                "schema_version": 1,
                "pipeline": "minimal_story",
                "policy": {
                    "technical_failure": "stop_immediately",
                    "persistent_black_frames": "stop_immediately",
                    "broll_relevance_failure": "rerender_this_scene_with_native_motion",
                    "motion_and_visual_relevance_warnings": "record_and_continue",
                    "final_full_video_qa": "still_required",
                },
                "scene_count": len(page_data),
                "scenes": [],
            }
            _write_story_scene_preflight(scene_preflight)
            # Allocate frame rounding across the whole narration timeline. Rounding
            # each slide independently accumulates drift over 40+ slides.
            story_slide_frame_counts = _story_frame_counts(
                [item["dur"] for item in page_data], FPS
            )
            if len(story_slide_frame_counts) != len(page_data):
                raise RuntimeError("Mini Story 影格分配數量與簡報頁數不符。")
            for i, item in enumerate(page_data):
                broll_manifest_start = len(production_core.get_broll_manifest())
                label = "開場" if i == 0 else f"{i:02d}"
                page_broll_query = ""
                reused = False
                cached_entry = None
                cached_broll_record = {}
                scene_cache_key = None
                try:
                    page_broll_query = _resolve_story_broll_query(item["page"])
                    page_dialogue = " ".join(
                        str(group.get("text") or "") if isinstance(group, dict)
                        else str(group[1]) if isinstance(group, (tuple, list)) and len(group) > 1
                        else ""
                        for group in (item["page"].get("dialogue") or [])
                    )
                    authored_visual_query = str(
                        item["page"].get("visual_query") or item["page"].get("broll_query") or ""
                    ).strip()
                    print("[Minimal B-roll Query QA] " + json.dumps({
                        "page": i + 1,
                        "title": str(item["page"].get("big") or ""),
                        "narration_excerpt": page_dialogue[:360],
                        "ai_visual_query": authored_visual_query,
                        "ai_visual_prompt": str(item["page"].get("visual_prompt") or ""),
                        "selected_pixabay_query": page_broll_query,
                        "query_decision": (
                            "ai_visual_query_consistent"
                            if page_broll_query == authored_visual_query
                            else "deterministic_content_fallback"
                        ),
                    }, ensure_ascii=False))
                    scene = normalize_scene(
                        {
                            **item["page"],
                            # Override model-authored visual_query with the validated
                            # title/narration-derived scene intent before normalization.
                            "visual_query": page_broll_query,
                            "visual_type": item["page"].get("visual_type") or (
                                "chart" if item["page"].get("chart") else "broll"
                            ),
                        },
                        i + 1, fallback_query=page_broll_query,
                    )
                    if not _story_visual_query_is_specific(scene.get("visual_query")):
                        scene["visual_query"] = ""
                    # Model responses often repeat the default slow_zoom_in on every page.
                    # Rotate that default deterministically; preserve any deliberately
                    # requested non-default camera move.
                    if scene.get("motion") == "slow_zoom_in":
                        scene["motion"] = resolve_slide_motion(i + 1, None)
                    item["page"].update(scene)
                    page_broll_query = scene.get("visual_query") or ""
                    # Cache identity is based on normalized scene intent before
                    # runtime B-roll composition is assigned. A completed MP4
                    # already embeds its visual asset, so reuse must not call Pixabay.
                    scene_cache_spec = dict(item["page"])
                    scene_cache_spec.pop("_broll_composition_assigned", None)
                    scene_cache_spec["_renderer_contract"] = REVIDEO_RENDERER_VERSION
                    scene_cache_key = checkpoint.scene_key(
                        scene_cache_spec, item["dur"], item["reveal"],
                        story_slide_frame_counts[i],
                    )
                    cached_entry = checkpoint.load_scene_entry(i + 1, scene_cache_key)
                    if cached_entry:
                        cached_scene_record = dict(cached_entry.get("scene_record") or {})
                        cached_layout_audit = cached_scene_record.get("layout_audit")
                        if (
                            not isinstance(cached_layout_audit, dict)
                            or not isinstance(cached_layout_audit.get("typography"), dict)
                            or not isinstance(cached_layout_audit.get("occupancy"), dict)
                            or not isinstance(cached_layout_audit.get("topic_alignment"), dict)
                            or cached_layout_audit.get("renderer") != "revideo"
                            or cached_layout_audit.get("renderer_version") != REVIDEO_RENDERER_VERSION
                        ):
                            print(
                                f"[Mini Story Checkpoint] 第 {i + 1} 頁快取缺少實際版面／字級觀察紀錄，"
                                "重新渲染以補齊品質證據。"
                            )
                            cached_entry = None
                            cached_scene_record = {}
                        else:
                            with open(story_layout_audit_path, "a", encoding="utf-8") as audit_file:
                                audit_file.write(json.dumps(cached_layout_audit, ensure_ascii=False) + "\n")
                            cached_broll_record = dict(cached_entry.get("broll_record") or {})
                            page_broll_query = cached_broll_record.get("query") or page_broll_query
                            saved_composition = cached_broll_record.get("composition")
                            if saved_composition:
                                item["page"]["composition"] = saved_composition
                            if cached_broll_record.get("source") == "Pixabay":
                                item["page"]["_broll_composition_assigned"] = True
                            reused = bool(cached_broll_record.get("reused"))
                            requested_broll = None
                            print(
                                f"[Mini Story Checkpoint] 第 {i + 1}/{len(page_data)} 幕命中快取；"
                                "沿用已燒錄的視覺素材，略過 Pixabay 搜尋與 Revideo 重繪。"
                            )
                    if not cached_entry:
                        cached_broll_record = {}
                        preferred_image_types = ("photo",)
                        has_native_chart = bool(item["page"].get("chart"))
                        if scene["visual_type"] in ("chart", "native") and has_native_chart:
                            requested_broll = None
                            print(f"[Minimal] 第 {i + 1} 頁使用原生數據圖表作為主視覺，不疊加泛用素材。")
                        elif not page_broll_query:
                            requested_broll = None
                            print(
                                f"[Minimal] 第 {i + 1} 頁沒有足夠具體的場景搜尋詞，"
                                "不搜尋泛用加密貨幣素材，改用原生動態背景。"
                            )
                        else:
                            requested_broll = production_core.resolve_scene_asset(
                                page_broll_query, item["dur"],
                                orientation=broll_engine.HORIZONTAL,
                                clip_seconds=5.0, max_clips=3,
                                context=f"Minimal Main S{i + 1}",
                                image_types=preferred_image_types,
                                motion=scene["motion"],
                                cache_success=True,
                                explicit_scenes=True,
                            )
                            reused = production_core.last_asset_reused
                except Exception as error:
                    print(f"[Minimal] 第 {i + 1} 段 Pixabay 素材搜尋／驗證失敗，改用原生動態背景：{error}")
                    requested_broll = None
                if scene_cache_key is None:
                    scene_cache_spec = dict(item["page"])
                    scene_cache_spec.pop("_broll_composition_assigned", None)
                    scene_cache_key = checkpoint.scene_key(
                        scene_cache_spec, item["dur"], item["reveal"],
                        story_slide_frame_counts[i],
                    )
                if cached_entry:
                    broll_path = None
                    cached_scene = cached_entry["path"]
                    has_broll_visual = cached_broll_record.get("source") == "Pixabay"
                else:
                    broll_path = requested_broll if requested_broll else None
                    cached_scene = None
                    has_broll_visual = bool(broll_path)
                visual_asset_info = resolve_story_visual_asset(
                    item["page"],
                    "cached-broll" if has_broll_visual and cached_entry else broll_path,
                )
                # The Revideo adapter consumes the same selected asset as the
                # legacy HTML renderer; do not merely attach a Studio path and
                # accidentally let it override a native chart or an ineligible page.
                item["page"]["_visual_asset_path"] = visual_asset_info.get("path")
                item["page"]["_visual_asset_source"] = visual_asset_info.get("source")
                if broll_path and not item["page"].get("chart"):
                    # Real footage is the scene, not a thumbnail beside another card.
                    # Split layouts must be deliberately authored for a true comparison.
                    item["page"]["composition"] = (
                        "split_panel"
                        if item["page"].get("layout") in {"comparison", "versus_split"}
                        and item["page"].get("composition") == "split_panel"
                        else "full_bleed"
                    )
                    item["page"]["_broll_composition_assigned"] = True
                if not broll_path and not cached_entry and not (
                    item["page"].get("visual_type") in ("chart", "native")
                    and bool(item["page"].get("chart"))
                ):
                    print(f"[Minimal] 第 {i + 1} 段未取得通過驗證的 Pixabay 素材，改用原生動態背景，不重複舊素材。")
                try:
                    if cached_scene:
                        out = cached_scene
                    else:
                        out = production_core.render_scene(
                            f"story-{i + 1:03d}",
                            lambda: render_slide_video(
                                i, item["page"], item["dur"], item["reveal"],
                                broll_path, browser, label,
                                coin_context=story.get("topic_title", ""),
                                frame_count=story_slide_frame_counts[i],
                                audit_path=story_layout_audit_path,
                            ),
                            output_path=f"story_p{i}.mp4",
                            context="Mini Story Main",
                        )
                except RuntimeError as render_error:
                    # GitHub runner 偶發在連續錄製多頁後讓 Chromium 整個程序提前退出。
                    # 只在 Playwright 明確回報 target/browser closed 時重啟並重試當頁一次；
                    # 其他錯誤立即保存失敗幕次與錯誤摘要，避免只剩一段長 traceback。
                    error_text = str(render_error).lower()
                    retryable_browser_error = (not revideo_enabled) and any(token in error_text for token in (
                        "targetclosederror", "target page", "browser has been closed",
                    ))
                    if not retryable_browser_error:
                        scene_preflight["scenes"].append({
                            "scene": i + 1,
                            "title": str(item["page"].get("big") or ""),
                            "stage": "slide_render",
                            "status": "failed",
                            "failure_reason": f"{type(render_error).__name__}: {str(render_error)[:1000]}",
                        })
                        scene_preflight["status"] = "failed"
                        scene_preflight["failure_scene"] = i + 1
                        _write_story_scene_preflight(scene_preflight)
                        raise
                    print(
                        f"[Minimal] 第 {i + 1} 頁偵測到 Chromium 提前關閉，"
                        "重新啟動瀏覽器並重試當頁一次。"
                    )
                    try:
                        if browser is not None:
                            browser.close()
                    except Exception:
                        pass
                    browser = playwright.chromium.launch(
                        headless=True,
                        args=[
                            "--no-sandbox",
                            "--disable-dev-shm-usage",
                            "--autoplay-policy=no-user-gesture-required",
                        ],
                    )
                    try:
                        out = production_core.render_scene(
                            f"story-{i + 1:03d}",
                            lambda: render_slide_video(
                                i, item["page"], item["dur"], item["reveal"],
                                broll_path, browser, label,
                                coin_context=story.get("topic_title", ""),
                                frame_count=story_slide_frame_counts[i],
                                audit_path=story_layout_audit_path,
                            ),
                            output_path=f"story_p{i}.mp4",
                            context="Mini Story Main",
                        )
                    except Exception as retry_error:
                        scene_preflight["scenes"].append({
                            "scene": i + 1,
                            "title": str(item["page"].get("big") or ""),
                            "stage": "slide_render_retry",
                            "status": "failed",
                            "failure_reason": f"{type(retry_error).__name__}: {str(retry_error)[:1000]}",
                        })
                        scene_preflight["status"] = "failed"
                        scene_preflight["failure_scene"] = i + 1
                        _write_story_scene_preflight(scene_preflight)
                        raise
                except Exception as render_error:
                    scene_preflight["scenes"].append({
                        "scene": i + 1,
                        "title": str(item["page"].get("big") or ""),
                        "stage": "slide_render",
                        "status": "failed",
                        "failure_reason": f"{type(render_error).__name__}: {str(render_error)[:1000]}",
                    })
                    scene_preflight["status"] = "failed"
                    scene_preflight["failure_scene"] = i + 1
                    _write_story_scene_preflight(scene_preflight)
                    raise
                segment_duration = max(0.0, float(item["dur"]))
                scene_number = i + 1
                scene_record = dict(cached_entry.get("scene_record") or {}) if cached_entry else {}
                if cached_entry:
                    scene_record["layout_audit"] = cached_layout_audit
                else:
                    try:
                        with open(story_layout_audit_path, "r", encoding="utf-8") as audit_file:
                            audit_rows = [json.loads(line) for line in audit_file if line.strip()]
                        matching_audit = next(
                            (row for row in reversed(audit_rows) if int(row.get("slide", -1)) == i),
                            None,
                        )
                    except (OSError, ValueError, TypeError, json.JSONDecodeError):
                        matching_audit = None
                    if not isinstance(matching_audit, dict):
                        raise RuntimeError(f"[Mini Story] 第 {i + 1} 頁缺少實際 DOM 字級／版面觀察紀錄。")
                    scene_record["layout_audit"] = matching_audit
                scene_record.update({
                    "scene": scene_number,
                    "title": str(item["page"].get("big") or ""),
                    "query": page_broll_query,
                    "asset": (
                        cached_broll_record.get("asset")
                        if cached_entry else os.path.basename(broll_path) if broll_path else None
                    ),
                    "composition": item["page"].get("composition", "full_bleed"),
                    "status": "checking",
                    "decision": "reuse_cached_scene" if cached_entry else "keep_selected_visual",
                })
                try:
                    preflight = _audit_story_scene_preflight(
                        out, segment_duration, page_broll_query,
                        item["page"].get("composition", "full_bleed"),
                        has_broll=has_broll_visual,
                    )
                    scene_record["initial_check"] = preflight
                    if (
                        has_broll_visual
                        and preflight.get("relevance_status") == "warning"
                        and int((preflight.get("scene_relevance") or {}).get("rejected") or 0) > 0
                    ):
                        print(
                            f"[Mini Story Scene Preflight] 第 {scene_number}/{len(page_data)} 幕 B-roll "
                            "成片相關性未達標；立即改用原生動態版重製本幕，不等整片完成。"
                        )
                        item["page"]["composition"] = "full_bleed"
                        item["page"].pop("_broll_composition_assigned", None)
                        fallback_out = render_slide_video(
                            i, item["page"], item["dur"], item["reveal"],
                            None, browser, label,
                            coin_context=story.get("topic_title", ""),
                            frame_count=story_slide_frame_counts[i],
                            audit_path=story_layout_audit_path,
                        )
                        fallback_check = _audit_story_scene_preflight(
                            fallback_out, segment_duration, "", "full_bleed",
                            has_broll=False,
                        )
                        scene_record["fallback_check"] = fallback_check
                        scene_record["decision"] = "recovered_with_native_fallback"
                        scene_record["asset"] = None
                        scene_record["composition"] = "full_bleed"
                        broll_path = None
                        has_broll_visual = False
                        cached_entry = None
                        cached_broll_record = {}
                        out = fallback_out
                        preflight = fallback_check
                    if preflight.get("status") == "failed":
                        scene_record["status"] = "failed"
                        scene_record["failure_reason"] = "persistent_black_or_undecodable_frames"
                        scene_preflight["scenes"].append(scene_record)
                        scene_preflight["status"] = "failed"
                        scene_preflight["failure_scene"] = scene_number
                        _write_story_scene_preflight(scene_preflight)
                        print(
                            f"::error::[Mini Story Scene Preflight] 第 {scene_number} 幕未通過技術／黑畫面檢查，"
                            "已提前停止後續製作。詳見 story_scene_preflight.json。"
                        )
                        raise RuntimeError(
                            f"Mini Story 第 {scene_number} 幕前置驗收失敗；"
                            "已停止後續場景渲染，請檢查 story_scene_preflight.json。"
                        )
                    scene_record["status"] = "passed" if preflight.get("status") == "passed" else "warning"
                    scene_record["final_check"] = preflight
                    if preflight.get("status") == "warning":
                        print(
                            f"::warning::[Mini Story Scene Preflight] 第 {scene_number} 幕有非致命視覺警告，"
                            "保留紀錄並繼續；不因單一美學指標中止整片。"
                        )
                    print(
                        f"[Mini Story Scene Preflight] 第 {scene_number}/{len(page_data)} 幕 "
                        f"{scene_record['status']}｜B-roll={bool(broll_path)}｜"
                        f"決策={scene_record['decision']}"
                    )
                except Exception as preflight_error:
                    if scene_record.get("status") != "failed":
                        scene_record["status"] = "failed"
                        scene_record["failure_reason"] = (
                            f"{type(preflight_error).__name__}: {str(preflight_error)[:500]}"
                        )
                        scene_preflight["scenes"].append(scene_record)
                        _write_story_scene_preflight(scene_preflight)
                    raise
                scene_preflight["scenes"].append(scene_record)
                _write_story_scene_preflight(scene_preflight)
                slide_videos.append(out)
                pixabay_video_seconds = 0.0
                pixabay_image_seconds = 0.0
                if cached_entry:
                    try:
                        pixabay_video_seconds = max(0.0, float(cached_broll_record.get("pixabay_video_seconds") or 0.0))
                        pixabay_image_seconds = max(0.0, float(cached_broll_record.get("pixabay_image_seconds") or 0.0))
                    except (TypeError, ValueError):
                        pixabay_video_seconds = pixabay_image_seconds = 0.0
                elif broll_path:
                    reel_key = os.path.abspath(broll_path)
                    cached_metrics = broll_reel_metrics.get(reel_key) if reused else None
                    if cached_metrics:
                        pixabay_video_seconds = cached_metrics["video_seconds"]
                        pixabay_image_seconds = cached_metrics["image_seconds"]
                    else:
                        scene_assets = production_core.get_broll_manifest()[broll_manifest_start:]
                        for asset in scene_assets:
                            try:
                                asset_seconds = max(0.0, float(asset.get("segment_seconds") or 0.0))
                            except (TypeError, ValueError):
                                asset_seconds = 0.0
                            if asset.get("asset_type") == "image":
                                pixabay_image_seconds += asset_seconds
                            else:
                                pixabay_video_seconds += asset_seconds
                        broll_reel_metrics[reel_key] = {
                            "video_seconds": pixabay_video_seconds,
                            "image_seconds": pixabay_image_seconds,
                        }
                # Full-bleed footage now remains on screen for the entire scene.
                # A short source clip is looped by the renderer; it is not replaced
                # by a static/native card after the first few seconds.
                pixabay_seconds = segment_duration if broll_path else 0.0
                native_fallback_seconds = max(0.0, segment_duration - pixabay_seconds)
                broll_asset_extension = (
                    os.path.splitext(str(broll_path or ""))[1].lower()
                )
                broll_is_video = broll_asset_extension in {".mp4", ".mov", ".m4v", ".webm"}
                broll_record = dict(cached_broll_record) if cached_entry else {}
                broll_record.update({
                    "slide": i + 1,
                    "start_seconds": round(visual_timeline_cursor, 3),
                    "end_seconds": round(visual_timeline_cursor + segment_duration, 3),
                    "duration_seconds": round(segment_duration, 3),
                    "orientation": "horizontal",
                    "query": page_broll_query or "",
                    "title": item["page"].get("big", story.get("topic_title", "")),
                    "slide_text": " ".join(
                        [str(item["page"].get("big") or story.get("topic_title", ""))]
                        + [str(value) for value in (item["page"].get("lines") or [])]
                        + [str(group[1]) for group in (item["page"].get("dialogue") or []) if len(group) > 1]
                    ),
                    # Record the real visual composition used by _slide_html,
                    # not one constant pipeline label; QA can now measure layout diversity.
                    "layout": resolve_story_layout_variant(item["page"]),
                    "visual_type": item["page"].get("visual_type", "broll"),
                    "composition": item["page"].get("composition", "full_bleed"),
                    "visual_asset_source": visual_asset_info["source"],
                    "notebooklm_slide_attached": bool(item["page"].get("notebooklm_slide_path")),
                    "notebooklm_visual_selected": visual_asset_info["source"] == "notebooklm_studio",
                    "notebooklm_slide_page": item["page"].get("notebooklm_slide_page"),
                    "notebooklm_slide_score": item["page"].get("notebooklm_slide_score"),
                    "notebooklm_slide_sha256": item["page"].get("notebooklm_slide_sha256"),
                    "notebooklm_not_used_reason": (
                        visual_asset_info["reason"]
                        if item["page"].get("notebooklm_slide_path")
                        and visual_asset_info["source"] != "notebooklm_studio"
                        else ""
                    ),
                    "motion": resolve_slide_motion(i + 1, item["page"].get("motion") or "auto"),
                    "transition": item["page"].get("transition", "fade"),
                    "overlay_text": item["page"].get("overlay_text", ""),
                    "emphasis_words": item["page"].get("emphasis_words", []),
                    "asset": (
                        cached_broll_record.get("asset")
                        if cached_entry else os.path.basename(broll_path) if broll_path else None
                    ),
                    "source": (
                        cached_broll_record.get("source")
                        if cached_entry else "Pixabay" if pixabay_seconds > 0 else "native_fallback"
                    ),
                    "pixabay_seconds": round(pixabay_seconds, 3),
                    "pixabay_video_seconds": round(pixabay_video_seconds, 3),
                    "pixabay_image_seconds": round(pixabay_image_seconds, 3),
                    "native_fallback_seconds": round(native_fallback_seconds, 3),
                    "preflight_status": scene_record.get("status"),
                    "preflight_decision": scene_record.get("decision"),
                    "reused": reused,
                    "playback_seconds": (
                        cached_broll_record.get("playback_seconds", segment_duration)
                        if cached_entry else round(segment_duration, 2) if broll_path else 0
                    ),
                    "loop": bool(
                        cached_broll_record.get("loop", broll_is_video)
                        if cached_entry else broll_is_video
                    ),
                })
                broll_manifest.append(broll_record)
                write_visual_usage_report("mini_story", broll_manifest, status="in_progress")
                checkpoint.save_scene(
                    scene_number, scene_cache_key, out,
                    scene_record=scene_record, broll_record=broll_record,
                )
                checkpoint.flush_if_due()
                visual_timeline_cursor += segment_duration

            for timeline_index, timeline_item in enumerate(visual_timeline):
                actual_composition = page_data[timeline_index]["page"].get("composition", "full_bleed")
                timeline_item["composition"] = actual_composition
                visual_record = broll_manifest[timeline_index]
                timeline_item["visual_asset_source"] = visual_record.get("visual_asset_source", "native")
                timeline_item["notebooklm_slide_attached"] = visual_record.get("notebooklm_slide_attached", False)
                timeline_item["notebooklm_visual_selected"] = visual_record.get("notebooklm_visual_selected", False)
                timeline_item["notebooklm_slide_page"] = visual_record.get("notebooklm_slide_page")
                timeline_item["notebooklm_slide_score"] = visual_record.get("notebooklm_slide_score")
                asset_name = str(broll_manifest[timeline_index].get("asset") or "")
                asset_extension = os.path.splitext(asset_name)[1].lower()
                timeline_item["background_video_continues"] = (
                    asset_extension in {".mp4", ".mov", ".m4v", ".webm"}
                    and actual_composition in {"full_bleed", "split_panel"}
                )
            with open("story_visual_timeline.json", "w", encoding="utf-8") as handle:
                json.dump(visual_timeline, handle, ensure_ascii=False, indent=2)
            studio_usage_report = write_visual_usage_report(
                "mini_story", broll_manifest, status="completed"
            )
            print("[NotebookLM Visual Usage] " + json.dumps({
                "attached": studio_usage_report["attached_scene_count"],
                "selected": studio_usage_report["selected_scene_count"],
                "not_selected": len(studio_usage_report["not_selected_scenes"]),
            }, ensure_ascii=False))

            if len(broll_manifest) != len(page_data):
                raise RuntimeError("Minimal Story 背景素材時間軸數量不完整。")
            with open(story_layout_audit_path, "r", encoding="utf-8") as audit_file:
                story_layout_audits = [
                    json.loads(line) for line in audit_file if line.strip()
                ]
            expected_layout_indices = set(range(len(page_data)))
            actual_layout_indices = {
                int(item.get("slide")) for item in story_layout_audits
                if isinstance(item, dict) and item.get("slide") is not None
            }
            if actual_layout_indices != expected_layout_indices:
                raise RuntimeError(
                    "Mini Story 逐頁版面觀察紀錄不完整："
                    f"expected={sorted(expected_layout_indices)}, actual={sorted(actual_layout_indices)}"
                )
            story_design_summary = {
                "schema_version": 1,
                "pipeline": "minimal_story",
                "slide_count": len(story_layout_audits),
                "passed_count": sum(1 for item in story_layout_audits if item.get("passed")),
                "small_text_element_count": sum(
                    int((item.get("typography") or {}).get("small_text_count") or 0)
                    for item in story_layout_audits
                ),
                "layout_distribution": {},
                "slides": [
                    {
                        "slide": item.get("slide"),
                        "title": (item.get("slide_metadata") or {}).get("title", ""),
                        "layout": (item.get("slide_metadata") or {}).get("effective_layout", ""),
                        "small_text_count": int((item.get("typography") or {}).get("small_text_count") or 0),
                        "text_occupied_bbox_ratio": (item.get("occupancy") or {}).get("text_occupied_bbox_ratio"),
                        "topic_alignment": (item.get("topic_alignment") or {}).get("status", "not_checked"),
                    }
                    for item in sorted(story_layout_audits, key=lambda value: int(value.get("slide", -1)))
                ],
            }
            for item in story_design_summary["slides"]:
                layout_name = str(item.get("layout") or "unknown")
                story_design_summary["layout_distribution"][layout_name] = (
                    story_design_summary["layout_distribution"].get(layout_name, 0) + 1
                )
            with open("story_design_audit.json", "w", encoding="utf-8") as handle:
                json.dump(story_design_summary, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            print("[Minimal Design QA] " + json.dumps({
                "slides": story_design_summary["slide_count"],
                "passed": story_design_summary["passed_count"],
                "small_text_elements": story_design_summary["small_text_element_count"],
                "layout_distribution": story_design_summary["layout_distribution"],
            }, ensure_ascii=False))
            scene_preflight["status"] = (
                "passed_with_warnings"
                if any(item.get("status") == "warning" for item in scene_preflight["scenes"])
                else "passed"
            )
            scene_preflight["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
            _write_story_scene_preflight(scene_preflight)
            production_core.write_broll_output_report(
                "story_broll_manifest.json",
                scope=main_broll_scope,
                timeline=broll_manifest,
                extra={
                    "applied_slides": len(broll_manifest),
                    "subtitle_timeline": subtitle_events,
                    "narration_segments": narration_segments,
                    "slide_layout_audit": story_layout_audits,
                    "subtitle_window": {
                        "start_seconds": 0.0,
                        "end_seconds": round(float(dialogue_end), 3),
                    },
                },
            )
            applied_broll = sum(1 for item in broll_manifest if item["source"] == "Pixabay")
            validated_broll_count = len({
                item["asset"] for item in broll_manifest
                if item.get("source") == "Pixabay" and item.get("asset")
            })
            print(
                f"[Minimal] 背景影片／動態備援已就緒：Pixabay {applied_broll}/{len(page_data)} 頁，"
                f"使用 {validated_broll_count} 支已驗證且實際套用的影片；各頁資訊卡依口播時段顯示。"
            )
        finally:
            try:
                if browser is not None:
                    browser.close()
            except Exception as close_error:
                print(
                    "[Minimal] Chromium 結束時已關閉，略過重複 close："
                    f"{type(close_error).__name__}: {close_error}"
                )
            checkpoint.flush(force=True)

    # 3. 拼接語音 + 片尾停頓 + 片尾音樂。
    # The pause is part of the total 12s outro, not extra time after it.
    media_engine.create_outro_audio(OUTRO_DURATION - OUTRO_PAUSE, OUTRO_PAUSE)
    voice = concat_audio(all_audio, "story_voice.mp3", production_core)
    full_audio = concat_audio(
        ["intro_cut.mp3", voice, "outro_pause.mp3", "outro_music.mp3"],
        "story_full_audio.mp3",
        production_core,
    )

    # 4. 拼接所有頁面影片 + 片尾影片。
    media_engine.create_outro_frame()
    media_engine.create_outro_video(OUTRO_TOTAL_DURATION)
    concat_list = "story_video_concat.txt"
    concat_entries = [
        ("intro.mp4", intro_animation_duration),
        ("topic_bridge.mp4", topic_bridge_duration),
    ] + [
        (fn, frame_count / FPS)
        for fn, frame_count in zip(slide_videos, story_slide_frame_counts)
    ]
    concat_entries.append(("outro.mp4", OUTRO_DURATION))
    assembly_result = assemble_episode_segments(
        concat_entries, concat_list, "story_base.mp4", label="Mini Story Main"
    )
    print(
        f"[Mini Story] 共用主片片段組裝完成：{assembly_result['segment_count']} 段，"
        f"{assembly_result['output_size_bytes']} bytes"
    )

    # 5. 字幕 + 雙頭像 + 混音合成：改由 Daily 與 Mini Story 共用的 ProductionCore 統一執行。
    ass_path = build_ass(subtitle_events, "story_subs.ass")
    _ensure_nonempty_file("story_base.mp4", "主片底片")
    _ensure_nonempty_file(ass_path, "字幕檔")
    transition_times = [item["start"] for item in page_data[1:]]
    mixed = "story_mixed.mp3"
    # Story page clips end at the final TTS boundary; unlike Daily's last slide,
    # this renderer starts the outro immediately, so the encoded video is speech + outro.
    expected_duration = dialogue_end + OUTRO_TOTAL_DURATION
    finalized = production_core.finalize_narrated_output(
        speech_path=full_audio,
        mixed_audio_path=mixed,
        transition_times=transition_times,
        base_video_path="story_base.mp4",
        output_video_path="story_main.mp4",
        subtitle_path=ass_path,
        speaker_intervals=speaker_intervals,
        speech_start=intro_duration,
        speech_end=dialogue_end,
        expected_duration=expected_duration,
        mix_audio=media_engine.mix_voice_with_bed,
        mux_video=lambda **kwargs: _mux_story_avatars(
            kwargs["base_video_path"], kwargs["audio_path"], kwargs["output_path"],
            kwargs["subtitle_path"], kwargs["speaker_intervals"],
            kwargs["speech_start"], kwargs["speech_end"],
            reaction_intervals=kwargs["reaction_intervals"],
        ),
        subtitle_events=subtitle_events,
        reaction_report_path="story_host_reactions.json",
        output_label="Mini Story Main",
        tolerance=1.25,
        integrity_extra={
            "intro_duration_seconds": round(intro_duration, 3),
            "outro_duration_seconds": round(OUTRO_TOTAL_DURATION, 3),
            "outro_music_duration_seconds": round(OUTRO_DURATION - OUTRO_PAUSE, 3),
            "outro_audio_lead_in_seconds": round(OUTRO_PAUSE, 3),
        },
    )
    final_duration = finalized["verified_duration"]
    return {
        "dialogue_end": dialogue_end,
        "intro_duration_seconds": round(intro_duration, 3),
        "pages": page_data,
        "subtitle_events": subtitle_events,
        "speaker_intervals": speaker_intervals,
        "narration_segments": narration_segments,
    }


# ── 縮圖 ─────────────────────────────────────────────────
def create_thumbnail(story, production_core=None):
    from media.story_thumbnail import (
        fit_thumbnail_text, centered_text_position,
        select_story_thumbnail_image, compose_thumbnail_background,
    )

    W, H = 1280, 720
    image = Image.new("RGB", (W, H), "#05070f")
    photo_path = None
    if production_core is not None:
        try:
            import media_asset_library
            photo_path = select_story_thumbnail_image(
                story,
                production_core.get_broll_manifest(),
                media_asset_library._read_records(),
                media_asset_library.ROOT,
            )
        except Exception as error:
            print(
                "[Minimal Thumbnail] 主題圖片選取失敗，使用品牌背景備援："
                f"{type(error).__name__}: {error}"
            )
    if photo_path:
        compose_thumbnail_background(image, photo_path, darken=0.38)
        print(f"[Minimal Thumbnail] 已套用本集主題匹配素材：{os.path.basename(photo_path)}")
    else:
        draw = ImageDraw.Draw(image)
        for y in range(H):
            ratio = y / H
            r = max(int(13 - 8 * ratio), 5)
            g = max(int(24 - 16 * ratio), 7)
            b = max(int(48 - 33 * ratio), 15)
            draw.line([(0, y), (W, y)], fill=(r, g, b))
    draw = ImageDraw.Draw(image)
    font_path = media_engine.get_system_font_path()

    topic = story["topic_title"]
    big = story["slides"][0]["big"] if story.get("slides") else topic
    # Two independent measured text regions: no overlap and a 7.5% side safe area.
    safe_width = int(W * 0.85)
    big_font, big_lines = fit_thumbnail_text(
        big, font_path, draw, max_width=safe_width, max_height=170,
        preferred_size=96, min_size=42,
    )
    big_line_height = max(big_font.size, int(big_font.size * 1.12))
    big_y = 78
    for line in big_lines:
        draw.text(
            centered_text_position(draw, line, big_font, W, big_y),
            line, fill="#fbbf24", font=big_font,
        )
        big_y += big_line_height

    title_font, title_lines = fit_thumbnail_text(
        topic, font_path, draw, max_width=safe_width, max_height=max(120, 650 - max(300, big_y + 28)),
        preferred_size=78, min_size=30,
    )
    title_line_height = max(title_font.size, int(title_font.size * 1.16))
    title_y = max(300, big_y + 28)
    for line in title_lines:
        draw.text(
            centered_text_position(draw, line, title_font, W, title_y),
            line, fill="#ffffff", font=title_font,
        )
        title_y += title_line_height
    image.save("story_thumb.jpg", "JPEG", quality=92)
# ── Shorts 直式精華（9:16） ──────────────────────────────
def _short_html(page, reveal_seconds, broll_path=None, coin_context='', *, is_last=False, cta_delay=0.0):
    big = html.escape(page["big"])
    coin_context_text = " ".join([str(page.get("big") or ""), " ".join(page.get("lines") or [])])
    coin_badges = build_coin_badges_html(coin_context_text, fallback_text=coin_context)
    dialogue = page.get("dialogue") or []
    spoken_texts = []
    for item in dialogue:
        if isinstance(item, dict):
            spoken_texts.append(str(item.get("text") or ""))
        elif isinstance(item, (list, tuple)) and len(item) > 1:
            spoken_texts.append(str(item[1] or ""))
    spoken_keys = [
        "".join(ch.casefold() for ch in value if ch.isalnum())
        for value in spoken_texts if value.strip()
    ]
    visual_lines = []
    for line in dedupe_slide_lines(page.get("big"), page.get("lines") or []):
        key = "".join(ch.casefold() for ch in line if ch.isalnum())
        if len(key) >= 8 and any(
            key in spoken or spoken in key
            for spoken in spoken_keys if len(spoken) >= 8
        ):
            continue
        visual_lines.append(line)
    line_markup = "".join(
        f'<div class="line">{html.escape(ln)}</div>' for ln in visual_lines
    )
    cta_markup = (
        f'<div class="short-cta" style="animation-delay:{max(0.0, float(cta_delay)):.2f}s">'
        '<span>想看完整分析？</span><strong>觀看完整版・追蹤訂閱《幣看深潛》</strong></div>'
        if is_last else ""
    )
    reveal_json = json.dumps([round(x, 3) for x in reveal_seconds])
    SW, SH = media_engine.SHORT_VIDEO_WIDTH, media_engine.SHORT_VIDEO_HEIGHT
    broll_markup = _broll_background_html(broll_path) if broll_path else ""
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<style>
html,body{{margin:0;width:{SW}px;height:{SH}px;overflow:hidden;background:#05070f;
font-family:"Noto Sans CJK TC","Microsoft JhengHei",sans-serif;}}
.stage{{position:relative;width:100%;height:100%;
background:radial-gradient(120% 90% at 50% 20%,#0d1830 0%,#0a1122 45%,#05070f 100%);}}
.stage::before{{content:'';position:absolute;inset:-18%;z-index:1;pointer-events:none;background:radial-gradient(circle at 18% 25%,rgba(56,189,248,.28),transparent 34%),radial-gradient(circle at 82% 76%,rgba(167,139,250,.24),transparent 38%);animation:ambientDrift 7s ease-in-out infinite alternate;}}
@keyframes ambientDrift{{from{{transform:translate3d(-5%,2%,0) scale(1);}}to{{transform:translate3d(5%,-4%,0) scale(1.12);}}}}
.coin-dock{{position:absolute;top:110px;left:0;right:0;z-index:5;display:flex;justify-content:center;gap:18px;align-items:center;}}
.coin-badge{{display:flex;flex-direction:column;align-items:center;gap:5px;color:#fff;font-size:22px;font-weight:900;text-shadow:0 2px 10px rgba(0,0,0,.95);}}
.coin-badge img{{width:94px;height:94px;object-fit:contain;filter:drop-shadow(0 3px 12px rgba(0,0,0,.6));}}
 .broll{{position:absolute;inset:0 0 auto;width:100%;height:80%;object-fit:cover;z-index:2;opacity:1;
animation:none;}}
.dark-mask{{display:none;}}
.center{{position:absolute;left:4%;top:38%;transform:translateY(-50%);width:92%;text-align:center;z-index:3;}}
.stage.has-broll .center{{animation:none !important;}}
@keyframes storyShortBroll{{0%,68%,94%,100%{{opacity:0;}}72%,90%{{opacity:1;}}}}
@keyframes storyShortSlide{{0%,68%,94%,100%{{opacity:1;}}72%,90%{{opacity:0;}}}}
/* Shorts 採影片持續播放，資訊卡只作為前景疊圖。 */
.broll{{opacity:1;animation:none;transition:opacity .65s ease;}}
.stage.has-broll .center{{animation:none !important;}}
.big{{color:#fbbf24;font-size:88px;font-weight:900;line-height:1.12;margin-bottom:70px;max-width:100%;overflow-wrap:anywhere;white-space:normal;
text-shadow:0 6px 40px rgba(251,191,36,.45);animation:none !important;opacity:1 !important;transform:none !important;}}
.lines{{display:flex;flex-direction:column;gap:46px;align-items:center;}}
.line{{font-size:62px;font-weight:800;color:#5b6675;opacity:0;visibility:hidden;max-width:100%;overflow-wrap:anywhere;text-align:center;padding:12px 20px;border:1px solid rgba(255,255,255,.18);border-radius:18px;background:rgba(5,13,27,.62);
transition:color .35s,opacity .35s,text-shadow .35s,transform .35s;}}
.line.active{{color:#fff;opacity:1;visibility:visible;transform:scale(1.05);
text-shadow:0 0 26px rgba(251,191,36,.75),0 0 54px rgba(251,191,36,.4);}}
.line.done{{color:#d2dbe8;opacity:.72;visibility:visible;transform:none;}}
.short-cta{{position:absolute;left:6%;right:6%;bottom:22%;z-index:6;display:flex;flex-direction:column;align-items:center;gap:10px;padding:18px 20px;border:1px solid rgba(251,191,36,.75);border-radius:20px;background:rgba(3,10,24,.94);color:#fff;text-align:center;opacity:0;animation:shortCtaIn .45s ease forwards;}}
.short-cta span{{font-size:30px;font-weight:800;color:#dbeafe;}}
.short-cta strong{{font-size:38px;font-weight:900;color:#fbbf24;}}
@keyframes shortCtaIn{{to{{opacity:1;transform:translateY(0);}}}}
</style></head><body><div class="stage{' has-broll' if broll_path and os.path.exists(broll_path) else ''}" style="--broll-cycle:{min(18.0, max(8.0, float(reveal_seconds[-1] if reveal_seconds else 18.0))):.3f}s;">{broll_markup}{coin_badges}<div class="center">
<div class="big">{big}</div><div class="lines">{line_markup}</div></div>{cta_markup}</div>
<script>(function(){{
const nodes=[].slice.call(document.querySelectorAll(".line"));const times={reveal_json};
let start=null;
const broll=document.querySelector(".broll");
if(broll){{
const hideBroll=()=>{{broll.style.opacity="0";window.setTimeout(()=>broll.pause(),700);}};
broll.addEventListener("ended",hideBroll,{{once:true}});
}}
function apply(a){{for(let i=0;i<nodes.length;i++){{nodes[i].classList.remove("active","done");
if(i<a)nodes[i].classList.add("done");else if(i===a)nodes[i].classList.add("active");}}}}
function tick(n){{const t=(n-start)/1000;let a=-1;for(let i=0;i<times.length;i++)if(t>=times[i])a=i;
apply(a);if(a<nodes.length-1)requestAnimationFrame(tick);}}apply(-1);window.startRevealTimeline=()=>{{if(start!==null)return;start=performance.now();requestAnimationFrame(tick);}};}})();
</script></body></html>"""


def _mux_short_story_avatars(video_path, output_path, speaker_intervals, speech_end, subtitle_path=None, reaction_intervals=None):
    """Minimal Story Short 直式版型交由共用主持人合成器處理。"""
    try:
        return _mux_vertical_speaker_avatars(
            video_path, output_path, speaker_intervals, speech_end,
            create_speaker_avatars=media_engine.create_speaker_avatars,
            video_fps=FPS,
            video_crf=media_engine.VIDEO_CRF,
            video_width=media_engine.SHORT_VIDEO_WIDTH,
            video_height=media_engine.SHORT_VIDEO_HEIGHT,
            subtitle_path=subtitle_path,
            reaction_intervals=reaction_intervals,
        )
    except subprocess.CalledProcessError as error:
        print("[Minimal Shorts] 雙主持人頭像合成失敗：")
        print((error.stderr or "")[-3000:])
        raise


def _select_minimal_short_story_pages(all_pages, max_duration=90.0):
    """Select a continuous opening-to-ending excerpt that fits the Shorts limit.

    Keep the opening and the dedicated conclusion mandatory. Add consecutive
    middle pages only while the complete sequence still fits; never truncate a
    narration page or jump over an oversized middle page to create a misleading
    discontinuous summary.
    """
    if not all_pages:
        raise RuntimeError("[Minimal Shorts] 沒有可用的故事頁面。")

    limit = float(max_duration)
    opening = all_pages[0]
    closing = all_pages[-1] if len(all_pages) > 1 else None
    mandatory_duration = float(opening["dur"])
    if closing is not None:
        mandatory_duration += float(closing["dur"])
    if mandatory_duration > limit + 0.001:
        raise RuntimeError(
            f"[Minimal Shorts] 開場與完整結尾本身需要 {mandatory_duration:.1f}s，"
            f"已超過 {limit:.0f}s 上限；必須縮寫旁白，不能截斷語音。"
        )

    selected = [opening]
    selected_duration = float(opening["dur"])
    middle_pages = all_pages[1:-1] if closing is not None else []
    for page in middle_pages:
        candidate_duration = selected_duration + float(page["dur"])
        if closing is not None:
            candidate_duration += float(closing["dur"])
        if candidate_duration > limit + 0.001:
            break
        selected.append(page)
        selected_duration += float(page["dur"])

    if closing is not None:
        selected.append(closing)
    return selected


def render_short_story(story, main_result, production_core=None):
    production_core = production_core or ProductionCore(
        "minimal_story", broll_engine=broll_engine
    )
    short_broll_scope = production_core.begin_broll_output("short")
    W, H = media_engine.SHORT_VIDEO_WIDTH, media_engine.SHORT_VIDEO_HEIGHT
    all_pages = main_result["pages"]
    # Preserve a continuous story arc and its complete ending within 90 seconds.
    # Add consecutive evidence pages only when their full narration fits.
    short_pages = _select_minimal_short_story_pages(all_pages, max_duration=90.0)
    short_total = sum(float(item["dur"]) for item in short_pages)
    selected_titles = [
        str(item.get("page", {}).get("big", f"第 {index + 1} 頁"))
        for index, item in enumerate(short_pages)
    ]
    print(
        f"[Minimal Shorts] 依 90 秒上限選取 {len(short_pages)} 頁，"
        f"完整口播 {short_total:.1f}s；保留開場與結尾：{selected_titles}"
    )
    subtitle_events = main_result.get("subtitle_events") or []
    remaining = short_total
    clip_durations = []
    for item in short_pages:
        clip_duration = min(item["dur"], max(0.0, remaining))
        clip_durations.append(clip_duration)
        remaining -= clip_duration
    # Shorts still use the existing vertical HTML renderer; Revideo currently
    # replaces the shared 16:9 scene renderer only.
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--autoplay-policy=no-user-gesture-required"],
        )
        try:
            clips = []
            rendered_clip_durations = []
            short_visual_timeline = []
            short_visual_cursor = 0.0
            for i, item in enumerate(short_pages):
                clip_duration = clip_durations[i]
                if clip_duration <= 0:
                    continue
                # 每頁 Shorts 優先使用新直式實景素材；外部素材失敗時改用原生動態底圖。
                short_broll_query = []
                short_query_is_authored = False
                try:
                    authored_short_query = str(
                        item["page"].get("visual_query")
                        or item["page"].get("broll_query") or ""
                    ).strip()
                    # Use the same title/narration consistency gate as the horizontal
                    # Mini Story. A specific-looking but off-topic AI query must not
                    # bypass the main-video B-roll validation in Shorts.
                    short_broll_query = _resolve_story_broll_query(item["page"])
                    short_query_is_authored = bool(
                        authored_short_query
                        and short_broll_query == authored_short_query
                    )
                    print("[Minimal Shorts B-roll Query QA] " + json.dumps({
                        "page": i + 1,
                        "query_origin": "authored_scene" if short_query_is_authored else "deterministic_fallback",
                        "query": short_broll_query,
                    }, ensure_ascii=False))
                    short_broll_path = production_core.resolve_scene_asset(
                        short_broll_query, clip_duration,
                        orientation=broll_engine.VERTICAL,
                        clip_seconds=4.0, max_clips=4,
                        context=f"Minimal Shorts S{i + 1}",
                        cache_success=True,
                        explicit_scenes=short_query_is_authored,
                    )
                except Exception as error:
                    print(f"[Minimal Shorts] 第 {i + 1} 段 Pixabay 搜尋失敗，改用動態背景：{error}")
                    short_broll_path = None
                if not short_broll_path:
                    print(
                        f"[Minimal Shorts] 第 {i + 1} 段沒有可用直式素材，"
                        "不使用橫式素材硬裁切，改用原生動態背景。"
                    )
                if not short_broll_path or not os.path.isfile(short_broll_path):
                    short_broll_path = None
                    print(
                        f"[Minimal Shorts] 第 {i + 1} 段沒有通過相關性檢查的背景影片，"
                        "改用原生動態背景；不以無關素材補位，也不因此中止整支 Shorts。"
                    )
                page_text = " ".join(
                    [str(item["page"].get("big") or story.get("topic_title", ""))]
                    + [str(value) for value in (item["page"].get("lines") or [])]
                    + [str(group[1]) for group in (item["page"].get("dialogue") or []) if len(group) > 1]
                )
                short_visual_timeline.append({
                    "segment": i + 1,
                    "start_seconds": round(short_visual_cursor, 3),
                    "end_seconds": round(short_visual_cursor + clip_duration, 3),
                    "duration_seconds": round(clip_duration, 3),
                    "orientation": "vertical",
                    "source": "Pixabay" if short_broll_path else "native_fallback",
                    "query": " ".join(short_broll_query) if isinstance(short_broll_query, list) else str(short_broll_query or ""),
                    "query_origin": "authored_scene" if short_query_is_authored else "deterministic_fallback",
                    "title": str(item["page"].get("big") or story.get("topic_title", "")),
                    "slide_text": page_text,
                    "layout": "short_story",
                })
                short_visual_cursor += clip_duration
                doc = _short_html(item["page"], item["reveal"], short_broll_path, coin_context=story.get("topic_title", ""), is_last=(i == len(short_pages) - 1), cta_delay=max(0.0, clip_duration - 3.5))
                out = f"story_short_p{i}.mp4"
                rec_sec = clip_duration + 0.4
                with BrowserVideoCapture(
                    browser,
                    viewport={"width": W, "height": H},
                    device_scale_factor=1,
                    record_video_size={"width": W, "height": H},
                    prefix="mini_short_scene_",
                ) as capture:
                    page = capture.page
                    page.set_content(doc, wait_until="load")
                    page.evaluate("() => document.fonts.ready.then(() => true)")
                    page.wait_for_function(
                        "() => { const v = document.querySelector('.broll'); "
                        "return !v || (v.readyState >= 2 && v.videoWidth > 0); }",
                        timeout=20000,
                    )
                    page.evaluate(
                        "() => { const v = document.querySelector('.broll'); "
                        "if (v) v.play(); if (window.startRevealTimeline) window.startRevealTimeline(); }"
                    )
                    page.wait_for_timeout(max(1, round(rec_sec * 1000)))
                    recording_path = capture.close()
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-i", recording_path,
                            "-vf", f"fps={FPS},scale={W}:{H}:flags=lanczos,"
                                   f"trim=duration={rec_sec:.4f},setpts=PTS-STARTPTS,format=yuv420p",
                            "-t", f"{clip_duration:.4f}", "-an", "-r", str(FPS),
                            "-c:v", "libx264", "-preset", "medium",
                            "-crf", media_engine.VIDEO_CRF, "-pix_fmt", "yuv420p", out,
                        ],
                        check=True,
                    )
                clips.append(out)
                rendered_clip_durations.append(float(clip_duration))

            broll_stats = production_core.get_broll_stats(short_broll_scope)[broll_engine.VERTICAL]
            if os.environ.get("PIXABAY_API_KEY", "").strip():
                coverage = (
                    broll_stats["success"] / broll_stats["requested"]
                    if broll_stats["requested"] else 0.0
                )
                print(
                    f"[Minimal] Shorts Pixabay 覆蓋率：{broll_stats['success']}/"
                    f"{broll_stats['requested']}（{coverage:.0%}）"
                )
                min_coverage = float(os.environ.get("PIXABAY_MIN_COVERAGE", "0.5"))
                if coverage < min_coverage:
                    print(
                        f"[Minimal] Shorts Pixabay 覆蓋率 {coverage:.0%}，"
                        f"低於參考值 {min_coverage:.0%}；保留已取得素材，其餘使用動態背景，"
                        "不因可選 B-Roll 覆蓋率中止影片製作。"
                    )
            else:
                print("[Minimal] 未設定 Pixabay API Key，Shorts 將使用預設動態底圖。")
        finally:
            browser.close()

    short_audio_full = concat_audio([p["audio"] for p in short_pages], "story_short_audio_full.mp3", production_core)
    short_audio = "story_short_audio.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-i", short_audio_full, "-t", f"{short_total:.4f}",
         "-c:a", "libmp3lame", "-q:a", "2", short_audio],
        check=True,
    )
    list_name = "story_short_concat.txt"
    short_clip_entries = [
        (clip_path, clip_duration)
        for clip_path, clip_duration in zip(clips, rendered_clip_durations)
    ]
    assemble_episode_segments(
        short_clip_entries,
        list_name,
        "story_short_base.mp4",
        label="Mini Story Shorts",
    )
    short_subtitle_events = []
    short_narration_segments = []
    short_speaker_intervals = {"F": [], "M": []}
    # Rebase captions, TTS utterances and speaker states onto the Shorts clock.
    short_timeline = NarrationTimeline()
    source_speakers = main_result.get("speaker_intervals") or {"F": [], "M": []}
    source_narration = main_result.get("narration_segments") or []
    for page_item in short_pages:
        short_offset = short_timeline.cursor
        page_start = float(page_item["start"])
        page_end = page_start + float(page_item["dur"])
        for start, end, spoken in subtitle_events:
            start, end = float(start), float(end)
            if start >= page_start - 0.001 and end <= page_end + 0.001:
                short_subtitle_events.append((
                    short_offset + max(0.0, start - page_start),
                    short_offset + min(float(page_item["dur"]), end - page_start),
                    spoken,
                ))
        for segment in source_narration:
            start = float(segment.get("start_seconds", 0.0))
            end = float(segment.get("end_seconds", 0.0))
            if start >= page_start - 0.001 and end <= page_end + 0.001:
                rebased = dict(segment)
                rebased["start_seconds"] = round(short_offset + max(0.0, start - page_start), 3)
                rebased["end_seconds"] = round(short_offset + min(float(page_item["dur"]), end - page_start), 3)
                short_narration_segments.append(rebased)
        rebased_speakers = rebase_speaker_intervals(
            source_speakers, page_start, page_end, short_offset
        )
        for role in ("F", "M"):
            for start, end in rebased_speakers[role]:
                append_speaker_interval(short_speaker_intervals, role, start, end)
        short_timeline.advance(float(page_item["dur"]))
    if abs(short_timeline.cursor - short_total) > 0.05:
        raise RuntimeError(
            f"[Minimal Shorts] 時間軸不一致：timeline={short_timeline.cursor:.3f}s，"
            f"expected={short_total:.3f}s"
        )
    if not short_subtitle_events:
        raise RuntimeError("[Minimal Shorts] 沒有可用的旁白字幕事件，停止輸出無字幕短影音。")
    short_ass_path = build_ass(
        short_subtitle_events, "story_short_subs.ass",
        main_width=W, main_height=H, font_size=64,
        max_width=W - 440, margin_v=18, max_lines=1,
        baseline_y=shorts_subtitle_baseline_y(H),
    )
    _ensure_nonempty_file(short_ass_path, "Shorts 字幕檔")
    mux_video_audio(
        "story_short_base.mp4", short_audio, "story_short.mp4",
        fps=FPS,
        crf=media_engine.VIDEO_CRF,
        preset="medium",
        audio_bitrate="192k",
        movflags="+faststart",
        expected_duration=short_total,
        tolerance=0.5,
    )
    print(f"[Minimal Shorts] 已燒錄同步字幕：{len(short_subtitle_events)} 個語音區間。")
    short_reactions = production_core.schedule_reactions(
        short_subtitle_events,
        short_speaker_intervals,
        "story_short_host_reactions.json",
        report_pipeline="minimal_story_short",
    )
    _mux_short_story_avatars(
        "story_short.mp4", "story_short_avatars.mp4",
        short_speaker_intervals, short_total,
        subtitle_path=short_ass_path,
        reaction_intervals=short_reactions,
    )
    os.replace("story_short_avatars.mp4", "story_short.mp4")

    # 與 Daily Shorts 共用同一個直式輸出驗收、靜音品牌片尾及最終尺寸檢查。
    short_finalization = finalize_short_output(
        production_core,
        narration_video_path="story_short.mp4",
        output_path="story_short.mp4",
        normalized_path="story_short_normalized.mp4",
        outro_path="story_short_outro.mp4",
        concat_manifest_path="story_short_final_concat.txt",
        combined_path="story_short_with_outro.mp4",
        narration_duration=short_total,
        label="Minimal Story Shorts",
        get_system_font_path=media_engine.get_system_font_path,
        width=media_engine.SHORT_VIDEO_WIDTH,
        height=media_engine.SHORT_VIDEO_HEIGHT,
        fps=FPS,
        crf=media_engine.VIDEO_CRF,
        outro_duration=SHORT_OUTRO_DURATION,
        narration_tolerance=0.5,
        final_tolerance=1.25,
    )
    short_outro_path = short_finalization["outro_path"]
    short_final_duration = short_finalization["expected_duration"]
    verified_short_duration = short_finalization["verified_duration"]
    print(
        f"[Minimal] Shorts 完成並通過影音驗收：{verified_short_duration:.2f}s "
        f"（旁白 {short_total:.2f}s＋無音樂共用片尾 {SHORT_OUTRO_DURATION:.1f}s）"
    )
    production_core.write_broll_output_report(
        "story_short_broll_manifest.json",
        scope=short_broll_scope,
        timeline=short_visual_timeline,
        extra={
            "output_path": "story_short.mp4",
            "brand_outro": {
                "path": short_outro_path,
                "duration_seconds": SHORT_OUTRO_DURATION,
                "music": False,
            },
            "subtitle_timeline": short_subtitle_events,
            "narration_segments": short_narration_segments,
            "subtitle_window": {"start_seconds": 0.0, "end_seconds": round(short_total, 3)},
            "subtitle_safe_area": {
                "baseline_y": shorts_subtitle_baseline_y(H),
                "baseline_ratio": SHORTS_SUBTITLE_BASELINE_RATIO,
            },
        },
    )
    return short_total
# ── Metadata ─────────────────────────────────────────────
def _broll_attribution_text(production_core=None):
    """相容入口：授權標註仍由共用 ProductionCore 取得素材清單。"""
    core = production_core or ProductionCore("minimal_story", broll_engine=broll_engine)
    return format_broll_attribution(core.get_broll_manifest())



def write_story_editorial_audit(story):
    """Record mascot catchphrase candidates and actual two-host banter."""
    dialogue_items = []
    for role, spoken in (story.get("opening") or []):
        dialogue_items.append((role, str(spoken)))
    for slide in (story.get("slides") or []):
        for role, spoken in (slide.get("dialogue") or []):
            dialogue_items.append((role, str(spoken)))
    for role, spoken in (story.get("closing") or []):
        dialogue_items.append((role, str(spoken)))

    all_spoken = "\n".join(text for _role, text in dialogue_items)
    used = [phrase for phrase in STORY_CATCHPHRASE_CANDIDATES if phrase in all_spoken]
    mascot_metrics = _mascot_banter_metrics(story)
    payload = {
        "candidate_phrases": STORY_CATCHPHRASE_CANDIDATES,
        "used_candidate_phrases": used,
        "dialogue_count": len(dialogue_items),
        "speaker_dialogue_count": {
            "以太喵": sum(1 for role, _text in dialogue_items if role == "女"),
            "比特汪": sum(1 for role, _text in dialogue_items if role == "男"),
        },
        "mascot_expression_count": mascot_metrics["mascot_moment_count"],
        "mascot_moment_count": mascot_metrics["mascot_moment_count"],
        "banter_exchange_count": mascot_metrics["banter_exchange_count"],
        "structured_mascot_moment_count": mascot_metrics.get("structured_mascot_moment_count", 0),
        "structured_banter_exchange_count": mascot_metrics.get("structured_banter_exchange_count", 0),
        "mascot_banter_lines": mascot_metrics["mascot_banter_lines"],
        "mascot_editorial_status": (
            "pass"
            if mascot_metrics["mascot_moment_count"] >= 3
            and mascot_metrics["banter_exchange_count"] >= 2
            else "review_required"
        ),
    }
    with open("story_editorial_audit.json", "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("[Minimal] 主持人角色梗驗收：" + json.dumps(payload, ensure_ascii=False))
    return payload


def write_metadata(story, main_result, production_core=None):
    lines = [f"【極簡故事】{story['yt_title']}\n", "本集核心看點："]
    for slide in story["slides"][:3]:
        head = slide["lines"][0] if slide["lines"] else ""
        lines.append(f"• {slide['big']}｜{head}")
    lines.append("")
    lines.append("⏱️ 章節（依實際語音秒數）")
    cursor = float(main_result.get("intro_duration_seconds", 15.0))
    # YouTube chapters must begin at 00:00; the first story page follows the intro.
    lines.append("00:00 主題動畫片頭")
    for item in main_result["pages"]:
        label = item["page"]["big"] or "開場"
        m, s = divmod(int(cursor), 60)
        lines.append(f"{m:02d}:{s:02d} {label}")
        cursor += item["dur"]
    lines.append("")
    lines.append("免責聲明：本節目為市場資訊分享，不構成任何投資建議。加密貨幣波動劇烈，請審慎評估風險。")
    lines.append(coin_icon_credit())
    credits = _broll_attribution_text(production_core)
    if credits:
        lines.append(credits)
    with open("story_metadata.txt", "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("[Minimal] Metadata 完成：story_metadata.txt")


# ── 主流程 ───────────────────────────────────────────────
def main():
    # 正式故事影片完成後預設上傳；測試模式永遠只產生預覽。
    enable_yt = youtube_upload_enabled(default=True, test_mode=IS_TEST)
    production_core = ProductionCore("minimal_story", broll_engine=broll_engine)
    print(f"=== 極簡故事圖解線啟動 [{TODAY_STR}]（測試模式:{IS_TEST}）===")
    prices = fetch_opening_prices()

    # Mini Story 唯一原稿入口：必須讀取 CHATGPT.TXT，絕不退回 RSS／新聞腳本。
    material, chatgpt_path = read_chatgpt_material()
    print(
        f"[Minimal] 已載入唯一腳本來源：{os.path.basename(chatgpt_path)}"
        f"（{len(material)} 字）；保留原稿全文與章節格式。"
    )
    print("[Minimal 1/4] 依 CHATGPT.TXT 原稿整理雙人旁白與分鏡...")
    story = build_custom_story(material, prices)
    # Run structural/editorial checks before NotebookLM, TTS, browser capture or rendering.
    # Warnings remain advisory; only missing/invalid narration structure or the
    # configured pre-TTS character ceiling can stop this episode.
    story_preflight = audit_story_preflight(
        story, max_spoken_chars=_max_story_pre_tts_chars()
    )
    write_story_preflight_report(story_preflight, "story_content_preflight.json")
    print("[Mini Story Preflight] " + json.dumps({
        "status": story_preflight.get("status"),
        "spoken_chars": (story_preflight.get("summary") or {}).get("spoken_chars"),
        "slide_count": (story_preflight.get("summary") or {}).get("slide_count"),
        "blocker_count": len(story_preflight.get("blockers") or []),
        "warning_count": len(story_preflight.get("warnings") or []),
    }, ensure_ascii=False))
    if story_preflight.get("status") != "passed":
        raise RuntimeError(
            "Mini Story 內容前置驗證失敗；已在 NotebookLM/TTS/渲染前停止："
            + "；".join(item.get("message", "unknown") for item in story_preflight.get("blockers") or [])
        )
    print("[Minimal 2/4] NotebookLM 來源同步與自動研究核對...")
    run_mini_story_research_assist(material, story)
    visual_direction_report = apply_visual_direction(
        story.get("slides") or [], pipeline="mini_story"
    )
    write_visual_direction_report(visual_direction_report, "visual_direction_mini_story.json")
    print("[Visual Director] Mini Story scene plans: {}".format(
        visual_direction_report.get("scene_count", 0)
    ))
    print("[Visual Director] Mini Story visual diversity: {}".format(
        json.dumps(visual_direction_report.get("diagnostics") or {}, ensure_ascii=False)
    ))

    if not STORY_CATCHPHRASE_CANDIDATES:
        _guidance, picked = sample_host_catchphrases()
        STORY_CATCHPHRASE_CANDIDATES[:] = picked
    write_story_editorial_audit(story)
    print("[Minimal 3/4] 合成完整資訊圖解主片與 Shorts...")
    main_result = render_main_story(story, production_core=production_core)
    create_thumbnail(story, production_core=production_core)
    short_render_validation = {}
    short_result = production_core.render_optional_output(
        lambda: render_short_story(story, main_result, production_core=production_core),
        "story_short.mp4",
        "Minimal Story Shorts",
        validate=lambda _result: short_render_validation.update(
            result=_validate_story_video("story_short.mp4", "極簡故事 Shorts", production_core)
        ),
    )
    short_total = float(short_result or 0.0)
    short_video_path = "story_short.mp4" if short_result is not None else None
    if short_video_path:
        print(f"[Minimal Shorts] 短片渲染完成，長度 {short_total:.1f}s")

    # The main-story manifest is initially written before Shorts rendering.
    # Refresh it here so the final artifact contains searches and assets from both outputs.
    manifest_path = "story_broll_manifest.json"
    if os.path.isfile(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as manifest_file:
            story_manifest = json.load(manifest_file)
        story_extra = dict(story_manifest.get("extra") or {})
        story_extra["applied_slides"] = len(story_manifest.get("timeline") or story_manifest.get("slides") or [])
        story_extra["search_audit_scope"] = "main_and_shorts"
        # Preserve narration segments and subtitle timing from the first render;
        # rebuilding the asset inventory must never erase the editorial QA evidence.
        story_episode_report = production_core.write_broll_episode_report(
            manifest_path,
            timeline=story_manifest.get("timeline") or story_manifest.get("slides") or [],
            extra=story_extra,
        )
        production_core.write_broll_audit_report(
            "story_broll_audit.json", story_episode_report
        )

    render_validation = {
        "main": _validate_story_video("story_main.mp4", "極簡故事主片", production_core),
    }
    if short_video_path and os.path.isfile(short_video_path):
        render_validation["short"] = short_render_validation["result"]
    production_core.audit_outputs(
        "story_broll_manifest.json",
        {"main": {"path": "story_main.mp4", "tolerance": 1.25}},
    )
    if short_video_path and os.path.isfile("story_short_broll_manifest.json"):
        production_core.audit_outputs(
            "story_short_broll_manifest.json",
            {"short": {"path": "story_short.mp4", "tolerance": 1.25}},
        )
    print(f"[Minimal Render QA] 影音檔完整性通過：{render_validation}")
    require_publish_ready("production_qa_report.json", pipeline="story")
    print("[Minimal 4/4] 輸出 metadata...")
    write_metadata(story, main_result, production_core=production_core)

    # 輸出標準化發佈清單，供雲端一鍵發佈腳本（publish_preview_to_youtube.py）使用。
    import youtube_uploader
    story_description = (
        open("story_metadata.txt", encoding="utf-8").read()
        if os.path.exists("story_metadata.txt") else ""
    )
    youtube_uploader.write_publish_bundle(
        pipeline_type="story",
        main_video_path="story_main.mp4",
        short_video_path=short_video_path,
        thumb_path="story_thumb.jpg",
        main_title=story["yt_title"],
        main_description=story_description,
        short_title=f"{story['yt_title']}｜{int(short_total)} 秒精華 #Shorts" if short_video_path else "",
        short_description=(
            f"完整極簡故事：https://is.gd/2JOYTF\n\n"
            "📊 比特汪 BTC 定期定額公開帳本（即時追蹤）：https://is.gd/2JOYTF\n\n"
            "本節目為市場資訊分享，不構成任何投資建議。"
            + _broll_attribution_text(production_core)
            + "\n#Shorts #比特幣 #加密貨幣 #幣看趨勢"
        ),
        tags=["加密貨幣", "比特幣", "以太幣", "區塊鏈", "極簡故事", "幣看趨勢"],
        first_comment=(
            "📊 比特汪 BTC 定期定額公開帳本（即時追蹤）：https://is.gd/2JOYTF\n"
            f"你對「{story['yt_title']}」這集的看法是？留言告訴比特汪與以太喵！👇"
        ),
    )

    if not enable_yt:
        print("[ENABLE_YOUTUBE_UPLOAD=false] 跳過 YouTube 上傳，保留 story_main.mp4 等供 Releases 預覽。")
        return
    youtube = youtube_uploader.build_youtube_client()
    if youtube is None:
        raise RuntimeError("YouTube 用戶端建立失敗；保留 CHATGPT.txt 原始素材，不執行重置。")
    description = (
        open("story_metadata.txt", encoding="utf-8").read()
        if os.path.exists("story_metadata.txt") else ""
    )
    upload_result = youtube_uploader.upload_episode_outputs(
        youtube,
        main_video_path="story_main.mp4",
        thumb_path="story_thumb.jpg",
        main_title=story["yt_title"],
        main_description=description,
        tags=["加密貨幣", "比特幣", "以太幣", "區塊鏈", "極簡故事", "幣看趨勢"],
        show_dca=False,
        cur_p=0,
        btc_pct=0.0,
        fng_num=0,
        is_test=IS_TEST,
        short_video_path=short_video_path,
        short_title=f"{story['topic_title']} #Shorts" if short_video_path else "",
        today_str=TODAY_STR,
        short_description_suffix=_broll_attribution_text(production_core),
        short_asset="Mini Story Shorts",
    )
    video_id = upload_result["main_video_id"]


if __name__ == "__main__":
    main()
    print("[Minimal] 縮圖完成：story_thumb.jpg")