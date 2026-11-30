"""深度故事圖解線（數據分析版型 A）——完全獨立主程式，不修改任何舊程式。

設計目標：
- 深色專業財經數據分析版型：主標題、核心 KPI 卡、數據圖表與口播同步重點。
- 僅呈現素材中有來源依據的數據；缺少可靠數值時不虛構圖表，改顯示分析重點。
- 主片採 16:9 資訊圖解，Shorts 維持直式精華版型。
- 雙人 TTS、逐頁字幕與 Pixabay 動態實景素材維持獨立運作。

輸出：story_main.mp4、story_short.mp4、story_thumb.jpg、story_metadata.txt。
"""

import html
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import presentation
import script_writer
import market_data
import broll_engine
import media_engine
from scripts.editorial import sample_host_catchphrases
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

from media.story_slides import _broll_background_html, _slide_html
from media.crypto_visuals import build_coin_badges_html, coin_icon_credit
from media.story_capture import render_slide_video

from scripts.story_research import (
    _custom_target_range,
    _extract_source_section_blocks,
    _extract_source_sections,
    _parse_story_json,
    _section_coverage_keywords,
    _section_covered_by_content,
)

from media.timeline import distribute_reveal_timestamps as _distribute_reveal_impl
from media.story_subtitles import (
    build_ass as _build_story_ass_impl,
    clean_subtitle_text as _clean_story_subtitle_impl,
    fmt_ass as _fmt_story_ass_impl,
    split_ass_subtitle as _split_story_subtitle_impl,
    latest_complete_subtitle_end,
)
from media.ffmpeg_utils import (
    concat_media as _concat_media,
    escape_filter_path as _escape_filter_path,
    ensure_nonempty_file as _ensure_nonempty_file_impl,
    verify_media_output,
)
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright


# ── 常數 ──────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TW_TZ = timezone(timedelta(hours=8))
TODAY_STR = datetime.now(TW_TZ).strftime("%Y年%m月%d日")
IS_TEST = os.environ.get("TEST_MODE", "").strip().lower() == "true"

OUTRO_DURATION = 12.0
OUTRO_PAUSE = 1.5
MAIN_W, MAIN_H = media_engine.MAIN_VIDEO_WIDTH, media_engine.MAIN_VIDEO_HEIGHT
FPS = media_engine.VIDEO_FPS

# 單一主題總口播字數目標（含開場；頁數不設硬性限制）。
TARGET_MIN_CHARS = 2600
TARGET_MAX_CHARS = 3400

# 根目錄自訂深度素材檔（CHATGPT.txt）。
CHATGPT_FILENAMES = ("CHATGPT.txt", "CHATGPT.TXT")
# 有效內文超過此字數才進入專屬主題製片模式。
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
    """讀取根目錄 CHATGPT.txt，過濾以 # 開頭的註解行與空白行後回傳純內文。

    回傳 (material_text, used_path)：material_text 為 '' 代表無有效素材；
    used_path 為實際讀到的檔案路徑（找不到時為 None）。
    """
    path = _chatgpt_path()
    if not os.path.exists(path):
        return "", None
    try:
        with open(path, encoding="utf-8") as handle:
            raw = handle.read()
    except Exception as err:  # 讀檔失敗則靜默退回當日新聞流程
        print(f"[Minimal] 讀取 CHATGPT.txt 失敗，改走當日新聞：{err}")
        return "", None
    kept = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # 只移除程式提供的預設說明註解；Markdown 標題是研究稿結構，
        # 絕不可因為以 # 開頭就刪掉，否則章節脈絡會在進入 AI 前消失。
        if stripped.startswith("# 若要使用 ChatGPT 深度討論內容製片"):
            continue
        kept.append(stripped)
    material = "\n".join(kept).strip()
    return material, path


def _validate_story_video(path, label):
    """發布前確認極簡故事影音檔案存在且同時含有影音串流。"""
    if not path or not os.path.isfile(path) or os.path.getsize(path) <= 0:
        raise RuntimeError(f"{label} 渲染檔不存在或為空，停止發佈。")
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=codec_type",
            "-of", "json", path,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    metadata = json.loads(probe.stdout or "{}")
    stream_types = {
        str(stream.get("codec_type") or "")
        for stream in metadata.get("streams") or []
    }
    try:
        duration = float((metadata.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0 or not {"video", "audio"}.issubset(stream_types):
        raise RuntimeError(
            f"{label} 影音串流驗收失敗：{duration:.3f}s，{sorted(stream_types)}"
        )
    print(
        f"[Minimal Render QA] {label} 通過：{duration:.2f}s，"
        f"{os.path.getsize(path):,} bytes。"
    )
    return {"duration_seconds": round(duration, 3), "size_bytes": os.path.getsize(path)}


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
每集請自然選用 1～2 句最符合當下對話的貓狗冷笑梗或互相吐槽，優先安排在質疑、轉折或接話處；不可硬塞、不可連續堆疊，也不可犧牲研究資訊。至少讓觀眾感受到以太喵與比特汪有鮮明個性。

【專業研究與寫稿規則】
1. 單一主軸：整集深挖一個核心事件或研究問題，不做逐條新聞流水帳；可使用多則新聞或背景資料作為交叉證據。
2. 研究先於敘事：釐清事件時間線、涉及主體、協議或市場機制、可驗證數據、受影響對象及尚未確定事項。不要只重述新聞結論。
3. 事實分級：區分已確認事實、資料支持的解釋與未證實推論。新聞標題或摘要不能代替原始證據；來源沒有提供的數字、日期、機構立場、採用進度不得自行補上。
4. 因果與替代解釋：每個核心結論都要說明「為何這些證據支持該結論」，並檢查至少一個合理替代解釋。相關性不等於因果，鏈上地址不等於真實身份，交易所流出不必然等於累積，TVL 不等於收入，協議收入不必然歸代幣持有人。
5. 依題目選擇研究維度：視相關性分析技術機制、Tokenomics、供給與解鎖、排放與銷毀、質押收益與稀釋、協議費用與收入、代幣價值捕獲、鏈上活躍與留存、競爭格局、安全、治理、流動性及宏觀因素；不相關或沒有可靠資料的維度不要硬塞。
6. 生活比喻是選配：只在能讓抽象機制更易懂時使用，之後仍須說清楚真實技術機制與數據；禁止每個概念都先套比喻。
7. 雙人對話：由「男」（比特汪）與「女」（以太喵）自然交替。角色個性可以鮮明，但不能預設任何資產必然上漲或必須被支持；至少有一位主持人要提出有力質疑，另一位以證據回應。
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
      "metrics": [{{"label": "指標名稱", "value": "素材中的數值", "detail": "數值意義"}}],
      "chart": {{"title": "比較圖表", "unit": "%", "labels": ["項目A", "項目B"], "values": [12.5, 8.2]}},
      "dialogue": [{{"role": "女", "text": "這一頁的口播段落"}}]
    }}
  ]
}}

【slides 規則】
- 建議依素材內容安排約 6～10 頁，但不是硬性頁數；可少於或多於此範圍。以完整論點、合理段落節奏與口播總長為優先，禁止為湊頁數拆散或重複內容。全部口播加總約 {TARGET_MIN_CHARS}～{TARGET_MAX_CHARS} 字（約 9～11 分鐘）。
- 每頁 dialogue 依論點複雜度自然安排長度，優先把事件、機制、數據與限制講清楚；生活比喻只在能真正降低理解門檻時使用，不要求每頁都有比喻，也不要求每頁相同字數。
- metrics 只在本頁口播確實解釋且素材有明確證據時才提供，可為 0～4 個；沒有數值依據時不輸出 KPI，不為填滿版面拆分或重複數字。
- 至少有 2 組可比較的真實數值時才提供 chart；labels 與 values 必須一一對應，不能自行估算。
- lines 保留 2～4 個短分析結論，每行 ≤{MAX_LINE_CHARS} 字，作為 KPI／圖表旁的解讀。
- **畫面與口播順序必須一致**：lines 必須依照 dialogue 實際講述的先後順序排列；每個 line 都要在 dialogue 中有明確對應的解釋，不得先顯示尚未講到的結論。
- metrics 依照 dialogue 中數值被提及的順序排列；只有講到該數值及其意義時才讓對應 KPI 卡出現。chart 亦須在口播開始解釋其比較內容時才出現。
- dialogue 為該頁要唸的 1～3 段對話，必須解釋畫面 KPI、圖表及其限制。
- big 是本頁完整主標題，不得按固定字數截斷；專有名詞、年份、協議名稱與英文詞不得切掉。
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

【任務】以下是一份使用者提供的「ChatGPT 深度研究原稿」。你的工作不是把它改寫成一般新聞摘要，而是把原稿的核心命題、獨特觀點、論證脈絡、關鍵證據與敘事張力，轉化成觀眾聽得懂、願意聽完的雙人深度節目。依原稿篇幅，本集口播目標約 {target_min_chars}～{target_max_chars} 個中文字元；頁數依論點自然安排，不預設固定頁數。不得提及、引用或模仿任何外部創作者、頻道或品牌名稱。

{opening}

【雙主播角色梗素材】
{catchphrase_guidance}
每集請自然選用 1～2 句最符合當下對話的貓狗冷笑梗或互相吐槽，優先安排在質疑、轉折或接話處；不可硬塞、不可連續堆疊，也不可犧牲研究資訊。至少讓觀眾感受到以太喵與比特汪有鮮明個性。

【專業研究與寫稿規則】
1. 原稿保真優先：保留原稿真正想回答的問題、最重要的結論、作者獨特的觀察角度、推理順序與最後留下的判斷。不可把有鮮明論點的研究稿磨平成四平八穩、沒有立場重心的百科摘要。
2. 論證鏈完整：每個核心論點盡量依「主張 → 原始證據／數據 → 為何能支持主張 → 對市場或投資人的意義 → 證據限制」呈現。不可只保留結論，卻刪掉讓結論成立的關鍵推理。
3. 章節覆蓋：下列原文主要篇章必須在口播中有實質內容；每個篇章至少標記到一個相關頁面的 source_sections，並在該頁 dialogue 中真正解釋，不可只列標題、只放投影片或在片尾一筆帶過。
4. 保留敘事靈魂：保留原稿最有辨識度的切入問題、重要對比、關鍵反例、代表性案例、作者提出的獨特比喻與結論張力。可以改寫語句讓口語更自然，但不可用泛用開場、制式轉折或空泛勵志句取代原稿特色。
5. 壓縮順序：篇幅不足時，優先刪除重複背景、同義反覆、次要例子與不影響結論的枝節；不得優先刪除核心數據、因果解釋、反方證據、風險限制、關鍵案例或結論成立的必要前提。
6. 事實分級：區分可驗證事實、原稿作者的解讀與本節目的情境推演；重要數字保留日期、單位、比較基準、資料來源與口徑。不得把相關性寫成因果，也不得把模型假設或長期目標改寫成短期預測。
7. 研究深度：依素材實際涵蓋範圍，釐清技術機制、經濟誘因、利益關係人、資金流向、價值捕獲與風險傳導；不得為了顯得專業而添加無關指標。
8. 反方審查：保留原稿提出的反方論點與限制；若原稿沒有反方，才補充有證據基礎的合理替代解釋，不為戲劇效果捏造衝突。
9. 生活比喻是選配：只在能幫助理解時使用，並在比喻後說清楚真實機制；不可用比喻替代技術解釋或數據。
10. 雙人對話：由「男」（比特汪）與「女」（以太喵）自然交流。主持人不是輪流念稿；一方提出問題、質疑或指出矛盾，另一方用原稿證據回答，必要時再追問。不得預設資產立場或價格方向。
11. 數字不是裝飾：所有會改變結論的重要數字需納入口播並解釋意義；次要數字可省略，避免流水帳。不得更改數字、日期、百分比、價格區間或機構歸屬。
12. 結論忠於原稿：明確交代原稿最終判斷、證據支持範圍、尚未解決的問題，以及什麼新證據會改變判斷；不可自行換成更聳動或更保守的結論。
13. 口語品質：避免「接下來我們來看」「值得注意的是」等制式句連續堆疊；每段都要帶來新資訊、新推理、新例子或有效追問，禁止灌水與重複總結。
14. 來源不足時誠實處理：原稿若有數字或說法缺乏可追溯來源、內部矛盾或資料時間不一致，保留其問題並明確說明，不可擅自補齊或包裝成已驗證事實。
15. closing 必須是 1～2 段自然雙人收尾口播，約 8～12 秒；回扣原稿最終判斷、指出仍待驗證處，最後自然邀請觀眾追蹤《幣看深潛》，不可只靠片尾音樂收尾。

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
      "big": "完整呈現本頁主旨的標題，不可截斷專有名詞",
      "lines": ["分析重點1", "分析重點2", "分析重點3"],
      "metrics": [{{"label": "指標名稱", "value": "素材中的數值", "detail": "數值意義", "source": "原文中支持此數值的短句"}}],
      "chart": {{"title": "比較圖表", "unit": "%", "labels": ["項目A", "項目B"], "values": [12.5, 8.2], "source": "原文中支持整組比較的短句"}},
      "source_sections": ["必須逐字引用上方清單中的原文一級章節標題"],
      "dialogue": [{{"role": "女", "text": "這一頁的口播段落"}}]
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
- big 是本頁完整主標題，不得按固定字數截斷；專有名詞、年份、協議名稱與英文詞不得切掉。
- lines 每頁建議 2～4 點，但每點必須是完整意思；不可以為符合字數而刪除句尾。畫面會依實際寬度換行。

【自訂深度素材正文】
{material}
"""


def build_custom_story(material, prices):
    """把 CHATGPT.txt 自訂深度素材改寫為頁數彈性的深度分析長談。

    模型呼叫、JSON 解析或內容品質檢查失敗時直接中止，
    不得使用通用保底故事取代使用者提供的深度報導。
    """
    target_min_chars, target_max_chars = _custom_target_range(material)
    prompt = _build_custom_prompt(material, prices, target_min_chars, target_max_chars)
    try:
        raw = script_writer.call_gemini(
            STORY_SYSTEM_PROMPT + "\n\n" + prompt,
            max_output_tokens=16384,
            timeout=300,
            json_mode=True,
        )
        try:
            raw_data = _parse_story_json(raw)
        except ValueError as parse_error:
            print(f"[Minimal] AI 初稿不是可解析 JSON，啟動一次格式修復：{parse_error}")
            json_repair_prompt = f"""你是嚴格的 JSON 格式修復器。上一個模型回應因格式錯誤而無法解析。
請只修復 JSON 語法，不要刪除、摘要、改寫或縮短任何內容，不要更動任何數字、章節標記、論點、口播台詞或欄位值。
只輸出一個完整合法 JSON 物件，不要 Markdown code fence、前言或說明。
若原回應確實在中途截斷，請依現有內容完整性盡可能補完結構，但不可自行創造新的研究事實。
錯誤資訊：{parse_error}

【待修復的模型原始回應】
{raw}
"""
            repaired_json = script_writer.call_gemini(
                STORY_SYSTEM_PROMPT + "\n\n" + json_repair_prompt,
                max_output_tokens=16384,
                timeout=300,
                json_mode=True,
            )
            raw_data = _parse_story_json(repaired_json)
            raw = repaired_json
            print("[Minimal] JSON 格式修復成功，接續進行原稿章節覆蓋檢查。")
        required_sections = _extract_source_sections(material)

        def _validate_story_output(output_text):
            output_data = _parse_story_json(output_text)
            raw_slides = output_data.get("slides") or []
            missing_sections = []
            section_audit = {}
            for section in required_sections:
                # 先找模型明確標記的對應頁；若未標記，才在全文口播中尋找，
                # 但不能只因 source_sections 有填標題就直接視為合格。
                assigned_slides = [
                    slide for slide in raw_slides
                    if section in (slide.get("source_sections") or [])
                ]
                # 優先檢查模型明確標記的頁面；若標記漏失，再掃描全部口播，
                # 避免內容已講到、卻因 source_sections 漏標而被誤判為缺漏。
                candidates = assigned_slides or raw_slides
                is_covered, matched = _section_covered_by_content(section, candidates)
                spoken_chars = sum(
                    len(str(item.get("text", "") if isinstance(item, dict) else item))
                    for slide in candidates
                    for item in (slide.get("dialogue") or [])
                )
                section_audit[section] = {
                    "tagged": bool(assigned_slides),
                    "audited_all_slides": not bool(assigned_slides),
                    "spoken_chars": spoken_chars,
                    "matched_terms": matched,
                }
                if not is_covered:
                    missing_sections.append(section)
            if section_audit:
                print(
                    "[Minimal] 章節實質口播覆蓋檢查："
                    + json.dumps(section_audit, ensure_ascii=False)
                )
            if missing_sections:
                print("[Minimal] 需要補強的篇章：" + "；".join(missing_sections))

            normalized = _normalize_story(output_text, [], prices, require_source=True)
            lengths = [
                sum(len(dialogue_text) for _, dialogue_text in slide["dialogue"])
                for slide in normalized["slides"]
            ]
            count = sum(lengths) + sum(len(d[1]) for d in normalized["opening"])
            # 字數範圍僅作節目長度參考，不作為製片硬性門檻。
            # 不因略短或略長而拒絕內容；實際品質由章節覆蓋與口播內容決定。
            return normalized, lengths, count, missing_sections

        story, page_lengths, total, missing_sections = _validate_story_output(raw)

        # 若篇章覆蓋不足或口播確實過短，先做定向補強；不因頁數或字數本身卡住。
        repair_attempts = 3
        for repair_index in range(1, repair_attempts + 1):
            if not missing_sections:
                break
            print(
                f"[Minimal] 第 {repair_index}/{repair_attempts} 次缺漏篇章補寫："
                f"目前口播 {total} 字、待補篇章 {len(missing_sections)} 個。"
            )
            missing_source = _extract_source_section_blocks(material, missing_sections)
            existing_outline = [
                {
                    "big": slide.get("big", ""),
                    "source_sections": slide.get("source_sections") or [],
                    "dialogue": slide.get("dialogue") or [],
                }
                for slide in (raw_data.get("slides") or [])
                if isinstance(slide, dict)
            ]
            repair_prompt = f"""你是《幣看深潛》的資深財經 Podcast 主筆。這不是重寫整集，而是為現有逐字稿補上確實遺漏的原稿篇章。

【目前狀況】
目前完整口播約 {total} 字。下列篇章尚未在口播中獲得充分呈現：
{json.dumps(missing_sections, ensure_ascii=False)}

【補寫規則】
1. 只處理下方提供的缺漏篇章，不得重複已完成的內容。
2. 每個缺漏篇章都必須有對應的 source_sections，標題必須逐字使用原文一級篇章標題。
3. 每個篇章至少提供一段 120～300 字的實質口播；若該章節論證複雜，可更長。不能只念標題、列數字或一句帶過。
4. 保留原稿的重要數據、推理、案例、反方觀點、限制與作者原本結論；不可自行補造事實。
5. 每個缺漏篇章各自新增一張投影片，不要合併章節；每張投影片只標記一個缺漏篇章，並在 dialogue 中用至少 120～300 字真正解釋。
6. **請新增補充投影片，不要把缺漏內容硬塞進既有 7 張投影片，也不要重寫或刪除既有投影片。** 頁數完全依內容需要決定。
7. 新增口播要能自然接續整集論述，維持比特汪與以太喵的自然雙人對話。
8. 投影片的 big、lines、metrics、chart 必須與新增口播一致；沒有原文證據的數據卡或圖表就留空或省略。
9. 只輸出合法 JSON，格式為 {{"slides":[{{"big":"...","lines":[],"metrics":[],"chart":null,"source_sections":["原文篇章標題"],"dialogue":[{{"role":"男","text":"..."}}]}}]}}。只包含新增投影片，不要重送原有投影片。

【既有投影片摘要，避免重複】
{json.dumps(existing_outline, ensure_ascii=False)}

【本輪必須補寫的原文篇章】
{missing_source}
"""
            supplement_raw = script_writer.call_gemini(
                STORY_SYSTEM_PROMPT + "\n\n" + repair_prompt,
                max_output_tokens=16384,
                timeout=300,
                json_mode=True,
            )
            try:
                supplement_data = _parse_story_json(supplement_raw)
            except ValueError as parse_error:
                print(
                    f"[Minimal] 第 {repair_index} 輪補寫回傳的 JSON 格式錯誤，"
                    f"啟動一次格式修復：{parse_error}"
                )
                supplement_json_repair_prompt = f"""你是嚴格的 JSON 格式修復器。以下是 Mini Story 缺漏章節補寫的模型回應，但 JSON 語法有錯。
請只修復 JSON 語法，不要刪除、摘要、改寫或縮短任何內容，不要更動任何數字、章節標記、論點、口播台詞或欄位值。
只輸出一個完整合法 JSON 物件，不要 Markdown code fence、前言或說明。
若原回應確實在中途截斷，請依現有內容完整性盡可能補完結構，但不可自行創造新的研究事實。
錯誤資訊：{parse_error}

【待修復的原始補寫回應】
{supplement_raw}
"""
                repaired_supplement = script_writer.call_gemini(
                    STORY_SYSTEM_PROMPT + "\n\n" + supplement_json_repair_prompt,
                    max_output_tokens=16384,
                    timeout=300,
                    json_mode=True,
                )
                supplement_data = _parse_story_json(repaired_supplement)
                print(f"[Minimal] 第 {repair_index} 輪補寫 JSON 格式修復成功。")
            supplement_slides = [
                slide for slide in (supplement_data.get("slides") or [])
                if isinstance(slide, dict)
                and set(slide.get("source_sections") or []).intersection(missing_sections)
            ]
            if not supplement_slides:
                print("[Minimal] 本輪補寫沒有產生帶有正確篇章標記的新投影片。")
                continue

            raw_data = dict(raw_data)
            raw_data["slides"] = list(raw_data.get("slides") or []) + supplement_slides
            repaired_raw = json.dumps(raw_data, ensure_ascii=False)
            story, page_lengths, total, missing_sections = _validate_story_output(repaired_raw)
            print(
                f"[Minimal] 第 {repair_index} 次補寫後：新增 {len(supplement_slides)} 頁，"
                f"口播 {total} 字｜剩餘缺漏篇章 {len(missing_sections)} 個。"
            )

        if missing_sections:
            raise ValueError(
                "經過定向補強後，以下篇章仍未在口播中獲得足夠呈現："
                + "；".join(missing_sections)
            )
        if total < target_min_chars:
            print(
                f"[Minimal] 提醒：口播 {total} 字，低於本稿參考下限 "
                f"{target_min_chars:,} 字；字數不作為製片阻擋條件，繼續製片。"
            )
        elif total > target_max_chars:
            print(
                f"[Minimal] 提醒：口播 {total} 字，高於本稿參考上限 "
                f"{target_max_chars:,} 字；字數不作為製片阻擋條件，繼續製片。"
            )
        print(
            f"[Minimal] 深度報導初步檢查：{len(story['slides'])} 頁｜"
            f"口播 {total} 字（本稿參考 {target_min_chars:,}～{target_max_chars:,} 字；仍須檢視論證保真）"
            f"｜各頁字數 {page_lengths}"
        )
    except Exception as err:
        print(f"[Minimal] CHATGPT.TXT 深度報導製稿失敗，停止本次製片以保留原始素材：{err}")
        raise RuntimeError(
            "CHATGPT.TXT 深度報導未通過品質檢查；已中止製片，不會改用一般新聞或保底故事。"
        ) from err
    return story


# ── 極簡高留白舞台 HTML ──────────────────────────────────
def synth_dialogues(groups, prefix):
    """groups: list of (role, text)。回傳 [(idx, fn, display, dur), ...]。"""
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(
            executor.map(
                media_engine.synth_audio_segment,
                enumerate(groups),
                [prefix] * len(groups),
            )
        )
    return results


def concat_audio(files, out_name):
    list_name = f"{out_name}.txt"
    with open(list_name, "w", encoding="utf-8") as handle:
        for fn in files:
            handle.write(f"file '{os.path.abspath(fn)}'\n")
    _concat_media(list_name, out_name)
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
        pages.append(
            {
                "big": (slide.get("big") or "").strip(),
                "lines": slide.get("lines") or [],
                "metrics": slide.get("metrics") or [],
                "chart": slide.get("chart"),
                "dialogue": slide.get("dialogue") or [],
            }
        )
    closing = story.get("closing") or []
    if closing:
        closing_text = " ".join(str(item[1]) for item in closing if len(item) > 1)
        pages.append({
            "big": story.get("closing_title") or "本集最後判斷",
            "lines": _split_summary_lines(closing_text),
            "metrics": [], "chart": None, "dialogue": closing,
        })
    return pages


def _ensure_nonempty_file(path, label):
    return _ensure_nonempty_file_impl(path, label, context="Minimal")


# ── 主片合成 ─────────────────────────────────────────────
def _mux_story_avatars(video_path, audio_path, output_path, subtitle_path, speaker_intervals, speech_end):
    """沿用 Render and Upload Podcast 的 VTuber 合成方式，依實際說話時間切換兩位主持人。"""
    talk_videos = {
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    }
    assets = media_engine.create_speaker_avatars(talk_videos)
    cat_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})" for start, end in speaker_intervals["F"]
    ) or "0"
    dog_speaking = "+".join(
        f"between(t,{start:.6f},{end:.6f})" for start, end in speaker_intervals["M"]
    ) or "0"
    speech_window = f"between(t,0,{speech_end:.6f})"
    command = ["ffmpeg", "-y", "-i", video_path, "-i", audio_path]
    indexes = {}

    def add_input(name, path, is_video=False):
        indexes[name] = len(indexes) + 2
        if is_video:
            command.extend(["-stream_loop", "-1", "-i", path])
        else:
            command.extend(["-loop", "1", "-framerate", str(FPS), "-i", path])

    add_input("cat_idle", assets["cat_idle"])
    add_input("cat_talk", talk_videos["cat"] or assets["cat_speaking"], bool(talk_videos["cat"]))
    add_input("dog_idle", assets["dog_idle"])
    add_input("dog_talk", talk_videos["dog"] or assets["dog_speaking"], bool(talk_videos["dog"]))
    if any(talk_videos.values()):
        add_input("circle_mask", assets["circle_mask"])
    for speaker in ("cat", "dog"):
        if talk_videos[speaker]:
            add_input(f"{speaker}_ring", assets[f"{speaker}_ring"])

    filters = [f"[0:v]ass='{_escape_filter_path(subtitle_path)}'[v_sub]"]
    active = [speaker for speaker in ("cat", "dog") if talk_videos[speaker]]
    if len(active) == 2:
        filters.append(f"[{indexes['circle_mask']}:v]format=gray,split=2[cat_mask][dog_mask]")
    elif active:
        filters.append(f"[{indexes['circle_mask']}:v]format=gray[{active[0]}_mask]")
    for speaker in active:
        filters.append(
            f"[{indexes[f'{speaker}_talk']}:v]fps={FPS},"
            "scale=252:252:force_original_aspect_ratio=increase,crop=252:252,setsar=1,format=rgba"
            f"[{speaker}_square];[{speaker}_square][{speaker}_mask]alphamerge[{speaker}_talk_circle]"
        )
    cat_talk = "[cat_talk_circle]" if talk_videos["cat"] else f"[{indexes['cat_talk']}:v]"
    dog_talk = "[dog_talk_circle]" if talk_videos["dog"] else f"[{indexes['dog_talk']}:v]"
    filters.extend([
        f"[v_sub][{indexes['cat_idle']}:v]overlay=x=42:y=817.5:enable='{speech_window}*not({cat_speaking})'[v_cat_idle]",
        f"[v_cat_idle]{cat_talk}overlay=x=42:y='804+6*sin(t*14)':eval=frame:enable='{cat_speaking}'[v_cat_talk]",
    ])
    stage = "v_cat_talk"
    if talk_videos["cat"]:
        filters.append(
            f"[{stage}][{indexes['cat_ring']}:v]overlay=x=42:y='804+6*sin(t*14)':eval=frame:enable='{cat_speaking}'[v_cat_speaking]"
        )
        stage = "v_cat_speaking"
    filters.extend([
        f"[{stage}][{indexes['dog_idle']}:v]overlay=x=1653:y=817.5:enable='{speech_window}*not({dog_speaking})'[v_dog_idle]",
        f"[v_dog_idle]{dog_talk}overlay=x=1653:y='804+6*sin(t*16)':eval=frame:enable='{dog_speaking}'[v_dog_talk]",
    ])
    stage = "v_dog_talk"
    if talk_videos["dog"]:
        filters.append(
            f"[{stage}][{indexes['dog_ring']}:v]overlay=x=1653:y='804+6*sin(t*16)':eval=frame:enable='{dog_speaking}'[v_dog_speaking]"
        )
        stage = "v_dog_speaking"
    filters.append(f"[{stage}]null[v_out]")
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[v_out]", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", media_engine.VIDEO_CRF,
        "-r", str(FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", output_path,
    ])
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        print("[Minimal] VTuber 雙人動畫合成失敗：")
        print(result.stderr[-3000:])
        raise subprocess.CalledProcessError(
            result.returncode, result.args, output=result.stdout, stderr=result.stderr
        )
    print(
        "[Minimal] VTuber 動畫已合成："
        f"以太喵={'影片動畫' if talk_videos['cat'] else '靜態說話圖'}，"
        f"比特汪={'影片動畫' if talk_videos['dog'] else '靜態說話圖'}"
    )


def render_main_story(story):
    pages = build_pages(story)
    broll_engine.reset_episode_rotation()

    # 1. 逐頁合成 TTS，算出每頁時長與字幕事件。
    page_data = []
    subtitle_events = []
    speaker_intervals = {"F": [], "M": []}
    cursor = 0.0
    all_audio = []
    global_index = 0
    for page in pages:
        groups = page["dialogue"]
        synth = synth_dialogues(groups, f"story_line{global_index}_")
        global_index += len(groups)
        page_dur = 0.0
        page_audio = []
        for idx, fn, display, dur in synth:
            segment_start = cursor + page_dur
            page_dur += dur
            segment_end = cursor + page_dur
            subtitle_events.append((segment_start, segment_end, display))
            role = groups[idx][0] if idx < len(groups) else "男"
            speaker_intervals["F" if role == "女" else "M"].append((segment_start, segment_end))
            page_audio.append(fn)
        page_audio_path = concat_audio(page_audio, f"story_page_{len(page_data)}.mp3")
        reveal_segments = [
            (groups[idx][1] if idx < len(groups) else display, dur)
            for idx, _fn, display, dur in synth
        ]
        reveal = distribute_reveal(
            len(page["lines"]), page_dur, reveal_segments
        )
        page_data.append(
            {
                "page": page,
                "dur": page_dur,
                "audio": page_audio_path,
                "reveal": reveal,
                "start": cursor,
            }
        )
        all_audio.append(page_audio_path)
        cursor += page_dur

    dialogue_end = cursor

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

    # 2. 用 Playwright 逐頁錄影。
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        try:
            if not broll_engine._api_key():
                print("[Minimal] 未設定 PIXABAY_API_KEY；本集將嘗試使用可用實景素材，失敗時以動態背景備援，不中斷製片。")
            slide_videos = []
            broll_manifest = []
            last_broll_path = None
            validated_broll = set()
            for i, item in enumerate(page_data):
                label = "開場" if i == 0 else f"{i:02d}"
                try:
                    page_broll_query = presentation.assign_broll_query({
                        "title": item["page"].get("big", story.get("topic_title", "")),
                        "body": " ".join(item["page"].get("lines") or []),
                        "layout": "minimal_story",
                    })
                    requested_broll = broll_engine.fetch_pixabay_broll_reel(
                        page_broll_query,
                        item["dur"],
                        orientation=broll_engine.HORIZONTAL,
                        clip_seconds=4.0,
                        max_clips=12,
                    )
                except Exception as error:
                    print(f"[Minimal] 第 {i + 1} 段 Pixabay 素材搜尋失敗，改用原生動態背景：{error}")
                    requested_broll = None
                reused = False
                broll_path = requested_broll if requested_broll else None
                if broll_path:
                    last_broll_path = broll_path
                    if broll_path not in validated_broll:
                        probe = subprocess.check_output(
                            [
                                "ffprobe", "-v", "error", "-show_entries",
                                "stream=codec_type", "-of", "json", broll_path,
                            ],
                            text=True,
                        )
                        stream_info = json.loads(probe)
                        if not any(x.get("codec_type") == "video" for x in stream_info.get("streams", [])):
                            print(f"[Minimal] Pixabay 素材無可解碼影像，改用原生動態背景：{broll_path}")
                            broll_path = None
                        else:
                            validated_broll.add(broll_path)
                else:
                    print(f"[Minimal] 第 {i + 1} 段未取得 Pixabay 新素材，改用原生動態背景，不重複舊素材。")
                try:
                    out = render_slide_video(
                        i, item["page"], item["dur"], item["reveal"],
                        broll_path, browser, label, coin_context=story.get("topic_title", ""),
                    )
                except RuntimeError as render_error:
                    # GitHub runner 偶發在連續錄製多頁後讓 Chromium 整個程序提前退出。
                    # 只在 Playwright 明確回報 target/browser closed 時重啟並重試當頁一次；
                    # 一般 HTML、素材或 FFmpeg 錯誤仍直接失敗，避免掩蓋真正問題。
                    error_text = str(render_error).lower()
                    if not any(token in error_text for token in (
                        "targetclosederror", "target page", "browser has been closed",
                    )):
                        raise
                    print(
                        f"[Minimal] 第 {i + 1} 頁偵測到 Chromium 提前關閉，"
                        "重新啟動瀏覽器並重試一次。"
                    )
                    try:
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
                    out = render_slide_video(
                        i, item["page"], item["dur"], item["reveal"],
                        broll_path, browser, label, coin_context=story.get("topic_title", ""),
                    )
                slide_videos.append(out)
                broll_manifest.append({
                    "slide": i + 1,
                    "asset": os.path.basename(broll_path) if broll_path else None,
                    "source": "Pixabay" if broll_path else "native_motion_fallback",
                    "reused": reused,
                    "playback_seconds": round(float(item["dur"]), 2) if broll_path else 0,
                    "loop": False,
                })

            if len(broll_manifest) != len(page_data):
                raise RuntimeError("Minimal Story 背景素材時間軸數量不完整。")
            source_assets = broll_engine.get_episode_manifest()
            unique_source_ids = {
                (item.get("provider"), item.get("asset_id"))
                for item in source_assets
            }
            with open("story_broll_manifest.json", "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "source": "Pixabay",
                        "slides": broll_manifest,
                        "source_assets": source_assets,
                        "search_audit": broll_engine.get_episode_audit(),
                        "unique_assets": len(unique_source_ids),
                        "applied_slides": len(broll_manifest),
                    },
                    handle,
                    ensure_ascii=False,
                    indent=2,
                )
            applied_broll = sum(1 for item in broll_manifest if item["source"] == "Pixabay")
            print(
                f"[Minimal] 背景影片／動態備援已就緒：Pixabay {applied_broll}/{len(page_data)} 頁，"
                f"使用 {len(validated_broll)} 支已驗證影片；各頁資訊卡依口播時段顯示。"
            )
        finally:
            try:
                browser.close()
            except Exception as close_error:
                print(
                    "[Minimal] Chromium 結束時已關閉，略過重複 close："
                    f"{type(close_error).__name__}: {close_error}"
                )

    # 3. 拼接語音 + 片尾停頓 + 片尾音樂。
    media_engine.create_outro_audio(OUTRO_DURATION, OUTRO_PAUSE)
    voice = concat_audio(all_audio, "story_voice.mp3")
    full_audio = concat_audio(
        [voice, "outro_pause.mp3", "outro_music.mp3"], "story_full_audio.mp3"
    )

    # 4. 拼接所有頁面影片 + 片尾影片。
    media_engine.create_outro_frame()
    media_engine.create_outro_video(OUTRO_DURATION)
    concat_list = "story_video_concat.txt"
    with open(concat_list, "w", encoding="utf-8") as handle:
        for fn in slide_videos:
            handle.write(f"file '{os.path.abspath(fn)}'\n")
        handle.write(f"file '{os.path.abspath('outro.mp4')}'\n")
    base_result = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list,
         "-c", "copy", "story_base.mp4"],
        capture_output=True,
        text=True,
    )
    if base_result.returncode != 0:
        print("[Minimal] 底片拼接（story_base.mp4）失敗，stderr 末尾內容：")
        print(base_result.stderr[-2000:])
        raise subprocess.CalledProcessError(
            base_result.returncode, base_result.args,
            output=base_result.stdout, stderr=base_result.stderr,
        )
    _ensure_nonempty_file("story_base.mp4", "主片底片")

    # 5. 字幕 + 雙頭像 + 混音合成最終主片。
    ass_path = build_ass(subtitle_events, "story_subs.ass")
    transition_times = [item["start"] for item in page_data[1:]]
    mixed = "story_mixed.mp3"
    media_engine.mix_voice_with_bed(full_audio, mixed, transition_times)

    # 執行 FFmpeg 前確認主片底片與字幕存在，再依每段 TTS 時間疊入兩位主持人的動態頭像。
    _ensure_nonempty_file("story_base.mp4", "主片底片")
    _ensure_nonempty_file(ass_path, "字幕檔")
    _mux_story_avatars(
        "story_base.mp4", mixed, "story_main.mp4", ass_path,
        speaker_intervals, dialogue_end,
    )
    print(f"[Minimal] 主片完成：story_main.mp4（口播 {dialogue_end:.1f}s + 片尾）")
    return {
        "dialogue_end": dialogue_end,
        "pages": page_data,
        "subtitle_events": subtitle_events,
        "speaker_intervals": speaker_intervals,
    }


# ── 縮圖 ─────────────────────────────────────────────────
def create_thumbnail(story):
    W, H = 1280, 720
    image = Image.new("RGB", (W, H), "#05070f")
    draw = ImageDraw.Draw(image)
    for y in range(H):
        ratio = y / H
        r = max(int(13 - 8 * ratio), 5)
        g = max(int(24 - 16 * ratio), 7)
        b = max(int(48 - 33 * ratio), 15)
        draw.line([(0, y), (W, y)], fill=(r, g, b))
    font_path = media_engine.get_system_font_path()
    title_font = ImageFont.truetype(font_path, 78)
    big_font = ImageFont.truetype(font_path, 96)

    topic = story["topic_title"]
    big = story["slides"][0]["big"] if story.get("slides") else topic
    bbox = draw.textbbox((0, 0), big, font=big_font)
    draw.text(((W - (bbox[2] - bbox[0])) / 2, 120), big, fill="#fbbf24", font=big_font)
    lines, cur = [], ""
    for ch in list(topic):
        if draw.textbbox((0, 0), cur + ch, font=title_font)[2] > 1080:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    y = 300
    for ln in lines[:3]:
        bbox = draw.textbbox((0, 0), ln, font=title_font)
        draw.text(((W - (bbox[2] - bbox[0])) / 2, y), ln, fill="#ffffff", font=title_font)
        y += 96
    image.save("story_thumb.jpg", "JPEG", quality=92)
# ── Shorts 直式精華（9:16） ──────────────────────────────
def _short_html(page, reveal_seconds, broll_path=None, coin_context=''):
    big = html.escape(page["big"])
    coin_context_text = " ".join([str(page.get("big") or ""), " ".join(page.get("lines") or [])])
    coin_badges = build_coin_badges_html(coin_context_text, fallback_text=coin_context)
    line_markup = "".join(
        f'<div class="line">{html.escape(ln)}</div>' for ln in page["lines"]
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
.stage::before{{content:'';position:absolute;inset:-12%;z-index:1;pointer-events:none;background:radial-gradient(circle at 18% 25%,rgba(56,189,248,.24),transparent 34%),radial-gradient(circle at 82% 76%,rgba(167,139,250,.2),transparent 38%);animation:ambientDrift 16s ease-in-out infinite alternate;}}
@keyframes ambientDrift{{from{{transform:translate3d(-1%,0,0) scale(1);}}to{{transform:translate3d(1%,-1%,0) scale(1.05);}}}}
.stage::before{{content:'';position:absolute;inset:-12%;z-index:1;pointer-events:none;background:radial-gradient(circle at 18% 25%,rgba(56,189,248,.24),transparent 34%),radial-gradient(circle at 82% 76%,rgba(167,139,250,.2),transparent 38%);animation:ambientDrift 16s ease-in-out infinite alternate;}}
@keyframes ambientDrift{{from{{transform:translate3d(-1%,0,0) scale(1);}}to{{transform:translate3d(1%,-1%,0) scale(1.05);}}}}
.coin-dock{{position:absolute;top:110px;left:0;right:0;z-index:5;display:flex;justify-content:center;gap:18px;align-items:center;}}
.coin-badge{{display:flex;flex-direction:column;align-items:center;gap:5px;color:#fff;font-size:22px;font-weight:900;text-shadow:0 2px 10px rgba(0,0,0,.95);}}
.coin-badge img{{width:94px;height:94px;object-fit:contain;filter:drop-shadow(0 3px 12px rgba(0,0,0,.6));}}
 .broll{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:2;opacity:1;
animation:none;}}
.dark-mask{{display:none;}}
.center{{position:absolute;left:4%;top:46%;transform:translateY(-50%);width:92%;text-align:center;z-index:3;}}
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
</style></head><body><div class="stage{' has-broll' if broll_path and os.path.exists(broll_path) else ''}" style="--broll-cycle:{min(18.0, max(8.0, float(reveal_seconds[-1] if reveal_seconds else 18.0))):.3f}s;">{broll_markup}{coin_badges}<div class="center">
<div class="big">{big}</div><div class="lines">{line_markup}</div></div></div>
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


def _mux_short_story_avatars(video_path, output_path, speaker_intervals, speech_end):
    """在直式 Shorts 成片上疊加雙主持人頭像，並依實際口播時間高亮說話者。"""
    talk_videos = {
        "cat": "cat_vtober.mp4" if os.path.exists("cat_vtober.mp4") else None,
        "dog": "dor_vtober.mp4" if os.path.exists("dor_vtober.mp4") else None,
    }
    assets = media_engine.create_speaker_avatars(talk_videos)
    width, height = media_engine.SHORT_VIDEO_WIDTH, media_engine.SHORT_VIDEO_HEIGHT
    avatar_size = 220
    y = height - avatar_size - 34
    cat_x = 24
    dog_x = width - avatar_size - 24

    def enable_expression(intervals):
        return "+".join(
            f"between(t,{float(start):.6f},{float(end):.6f})"
            for start, end in intervals
        ) or "0"

    cat_speaking = enable_expression(speaker_intervals.get("F") or [])
    dog_speaking = enable_expression(speaker_intervals.get("M") or [])
    command = ["ffmpeg", "-y", "-i", video_path]
    for key in ("cat_idle", "cat_speaking", "dog_idle", "dog_speaking"):
        command.extend([
            "-loop", "1", "-framerate", str(media_engine.VIDEO_FPS),
            "-i", assets[key],
        ])
    filters = [
        f"[1:v]scale={avatar_size}:{avatar_size},format=rgba[cat_idle]",
        f"[2:v]scale={avatar_size}:{avatar_size},format=rgba[cat_talk]",
        f"[3:v]scale={avatar_size}:{avatar_size},format=rgba[dog_idle]",
        f"[4:v]scale={avatar_size}:{avatar_size},format=rgba[dog_talk]",
        f"[0:v][cat_idle]overlay=x={cat_x}:y={y}:enable='between(t,0,{float(speech_end):.6f})'[v1]",
        f"[v1][cat_talk]overlay=x={cat_x}:y={y}:enable='{cat_speaking}'[v2]",
        f"[v2][dog_idle]overlay=x={dog_x}:y={y}:enable='between(t,0,{float(speech_end):.6f})'[v3]",
        f"[v3][dog_talk]overlay=x={dog_x}:y={y}:enable='{dog_speaking}'[vout]",
    ]
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "0:a:0",
        "-t", f"{float(speech_end):.4f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", media_engine.VIDEO_CRF,
        "-r", str(media_engine.VIDEO_FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_path,
    ])
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        print("[Minimal Shorts] 雙主持人頭像合成失敗：")
        print((result.stderr or "")[-3000:])
        raise subprocess.CalledProcessError(
            result.returncode, result.args, output=result.stdout, stderr=result.stderr
        )
    print("[Minimal Shorts] 已加入以太喵與比特汪，並依口播時間切換說話狀態。")


def render_short_story(story, main_result):
    W, H = media_engine.SHORT_VIDEO_WIDTH, media_engine.SHORT_VIDEO_HEIGHT
    all_pages = main_result["pages"]
    # Shorts is a standalone micro-story: opening hook, first evidence page, and
    # the dedicated closing page. It must never be an arbitrary mid-story cut.
    short_pages = all_pages[:2]
    if len(all_pages) > 2 and all_pages[-1] not in short_pages:
        short_pages.append(all_pages[-1])
    short_total = sum(float(item["dur"]) for item in short_pages)
    if short_total > 90.0:
        raise RuntimeError(
            f"[Minimal Shorts] 開場、核心內容與結尾合計 {short_total:.1f}s，"
            "超過 90 秒品質上限；拒絕輸出沒有完整收尾的短片。"
        )
    subtitle_events = main_result.get("subtitle_events") or []
    remaining = short_total
    clip_durations = []
    for item in short_pages:
        clip_duration = min(item["dur"], max(0.0, remaining))
        clip_durations.append(clip_duration)
        remaining -= clip_duration
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--autoplay-policy=no-user-gesture-required"],
        )
        try:
            clips = []
            for i, item in enumerate(short_pages):
                clip_duration = clip_durations[i]
                if clip_duration <= 0:
                    continue
                # 每頁 Shorts 優先使用新直式實景素材；外部素材失敗時改用原生動態底圖。
                try:
                    short_broll_query = presentation.assign_broll_query({
                        "title": item["page"].get("big", story.get("topic_title", "")),
                        "body": " ".join(item["page"].get("lines") or []),
                        "layout": "short_story",
                    })
                    short_broll_path = broll_engine.fetch_pixabay_broll_reel(
                        short_broll_query,
                        clip_duration,
                        orientation=broll_engine.VERTICAL,
                        clip_seconds=4.0,
                        max_clips=4,
                    )
                except Exception as error:
                    print(f"[Minimal Shorts] 第 {i + 1} 段 Pixabay 搜尋失敗，改用動態背景：{error}")
                    short_broll_path = None
                if not short_broll_path:
                    print(f"[Minimal Shorts] 第 {i + 1} 段直式素材不足，改以橫式素材裁切補位。")
                    try:
                        short_broll_path = broll_engine.fetch_pixabay_broll_reel(
                            short_broll_query or ["cryptocurrency technology", "financial market screens"],
                            clip_duration,
                            orientation=broll_engine.HORIZONTAL,
                            clip_seconds=4.0,
                            max_clips=4,
                        )
                    except Exception as error:
                        print(f"[Minimal Shorts] 橫式背景素材備援失敗：{error}")
                        short_broll_path = None
                if not short_broll_path or not os.path.isfile(short_broll_path):
                    raise RuntimeError(
                        f"[Minimal Shorts] 第 {i + 1} 段沒有可用的背景影片；"
                        "拒絕輸出只有靜態底圖的 Shorts。請檢查 Pixabay API 或素材庫。"
                    )
                doc = _short_html(item["page"], item["reveal"], short_broll_path, coin_context=story.get("topic_title", ""))
                out = f"story_short_p{i}.mp4"
                rec_sec = clip_duration + 0.4
                with tempfile.TemporaryDirectory() as rd:
                    ctx = browser.new_context(
                        viewport={"width": W, "height": H}, device_scale_factor=1,
                        record_video_dir=rd, record_video_size={"width": W, "height": H},
                    )
                    page = ctx.new_page()
                    video = page.video
                    try:
                        page.set_content(doc, wait_until="load")
                        page.evaluate("() => document.fonts.ready.then(() => true)")
                        page.wait_for_function("() => { const v = document.querySelector('.broll'); return !v || (v.readyState >= 2 && v.videoWidth > 0); }", timeout=20000)
                        page.evaluate("() => { const v = document.querySelector('.broll'); if (v) v.play(); if (window.startRevealTimeline) window.startRevealTimeline(); }")
                        page.wait_for_timeout(max(1, round(rec_sec * 1000)))
                    finally:
                        ctx.close()
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", video.path(),
                         "-vf", f"fps={FPS},scale={W}:{H}:flags=lanczos,"
                                f"trim=duration={rec_sec:.4f},setpts=PTS-STARTPTS,format=yuv420p",
                         "-t", f"{clip_duration:.4f}", "-an", "-r", str(FPS),
                         "-c:v", "libx264", "-preset", "medium",
                         "-crf", media_engine.VIDEO_CRF, "-pix_fmt", "yuv420p", out],
                        check=True,
                    )
                clips.append(out)

            broll_stats = broll_engine.get_episode_stats()[broll_engine.VERTICAL]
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

    short_audio_full = concat_audio([p["audio"] for p in short_pages], "story_short_audio_full.mp3")
    short_audio = "story_short_audio.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-i", short_audio_full, "-t", f"{short_total:.4f}",
         "-c:a", "libmp3lame", "-q:a", "2", short_audio],
        check=True,
    )
    list_name = "story_short_concat.txt"
    with open(list_name, "w", encoding="utf-8") as handle:
        for fn in clips:
            handle.write(f"file '{os.path.abspath(fn)}'\n")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_name,
         "-c", "copy", "story_short_base.mp4"], check=True,
    )
    short_subtitle_events = []
    short_speaker_intervals = {"F": [], "M": []}
    # Rebase captions and speaker states onto the concatenated Shorts clock.
    short_offset = 0.0
    source_speakers = main_result.get("speaker_intervals") or {"F": [], "M": []}
    for page_item in short_pages:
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
        for role in ("F", "M"):
            for start, end in source_speakers.get(role, []):
                start, end = float(start), float(end)
                if start >= page_start - 0.001 and end <= page_end + 0.001:
                    short_speaker_intervals[role].append((
                        short_offset + max(0.0, start - page_start),
                        short_offset + min(float(page_item["dur"]), end - page_start),
                    ))
        short_offset += float(page_item["dur"])
    if not short_subtitle_events:
        raise RuntimeError("[Minimal Shorts] 沒有可用的旁白字幕事件，停止輸出無字幕短影音。")
    short_ass_path = build_ass(
        short_subtitle_events, "story_short_subs.ass",
        main_width=W, main_height=H, font_size=64,
        max_width=W - 180, margin_v=250,
    )
    _ensure_nonempty_file(short_ass_path, "Shorts 字幕檔")
    subtitle_filter = f"ass='{_escape_filter_path(short_ass_path)}'"
    subprocess.run(
        ["ffmpeg", "-y", "-i", "story_short_base.mp4", "-i", short_audio,
         "-map", "0:v", "-map", "1:a", "-vf", subtitle_filter,
         "-c:v", "libx264", "-preset", "medium", "-crf", media_engine.VIDEO_CRF,
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", "-shortest", "story_short.mp4"], check=True,
    )
    print(f"[Minimal Shorts] 已燒錄同步字幕：{len(short_subtitle_events)} 個語音區間。")
    _mux_short_story_avatars(
        "story_short.mp4", "story_short_avatars.mp4",
        short_speaker_intervals, short_total,
    )
    os.replace("story_short_avatars.mp4", "story_short.mp4")
    verified_short_duration = verify_media_output(
        "story_short.mp4", expected_duration=short_total, tolerance=1.25
    )
    print(
        f"[Minimal] Shorts 完成並通過影音驗收：{verified_short_duration:.2f}s "
        f"（旁白 {short_total:.2f}s）"
    )
    return short_total
# ── Metadata ─────────────────────────────────────────────
def _broll_attribution_text():
    """依本次實際使用素材產生可放入 YouTube 說明欄的來源與授權標註。"""
    manifest = broll_engine.get_episode_manifest()
    unique = {}
    for item in manifest:
        key = (item.get("provider"), item.get("asset_id"))
        if key not in unique:
            unique[key] = item
    lines = []
    for item in unique.values():
        creator = str(item.get("creator") or "Pixabay contributor").strip()
        source = str(item.get("source_url") or "").strip()
        if not source:
            continue
        lines.append(
            f"- Pixabay｜{creator}｜{source}｜Pixabay Content License: "
            "https://pixabay.com/service/license/"
        )
    if not lines:
        return ""
    return "\n\n🎬 動態影像素材來源與授權\n" + "\n".join(lines)


def write_story_editorial_audit(story):
    """Record which mascot catchphrases were offered and actually spoken."""
    dialogue_items = []
    for role, spoken in (story.get("opening") or []):
        dialogue_items.append((role, str(spoken)))
    for slide in (story.get("slides") or []):
        for role, spoken in (slide.get("dialogue") or []):
            dialogue_items.append((role, str(spoken)))

    all_spoken = "\n".join(text for _role, text in dialogue_items)
    used = [phrase for phrase in STORY_CATCHPHRASE_CANDIDATES if phrase in all_spoken]
    payload = {
        "candidate_phrases": STORY_CATCHPHRASE_CANDIDATES,
        "used_candidate_phrases": used,
        "dialogue_count": len(dialogue_items),
        "speaker_dialogue_count": {
            "以太喵": sum(1 for role, _text in dialogue_items if role == "女"),
            "比特汪": sum(1 for role, _text in dialogue_items if role == "男"),
        },
        "mascot_expression_count": sum(
            1 for _role, text in dialogue_items
            if re.search(r"喵|汪|貓|猫|狗|本喵|本汪", text)
        ),
    }
    with open("story_editorial_audit.json", "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("[Minimal] 主持人角色梗驗收：" + json.dumps(payload, ensure_ascii=False))
    return payload


def write_metadata(story, main_result):
    lines = [f"【極簡故事】{story['yt_title']}\n", "本集核心看點："]
    for slide in story["slides"][:3]:
        head = slide["lines"][0] if slide["lines"] else ""
        lines.append(f"• {slide['big']}｜{head}")
    lines.append("")
    lines.append("⏱️ 章節（依實際語音秒數）")
    cursor = 0.0
    for item in main_result["pages"]:
        label = item["page"]["big"] or "開場"
        m, s = divmod(int(cursor), 60)
        lines.append(f"{m:02d}:{s:02d} {label}")
        cursor += item["dur"]
    lines.append("")
    lines.append("免責聲明：本節目為市場資訊分享，不構成任何投資建議。加密貨幣波動劇烈，請審慎評估風險。")
    lines.append(coin_icon_credit())
    credits = _broll_attribution_text()
    if credits:
        lines.append(credits)
    with open("story_metadata.txt", "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("[Minimal] Metadata 完成：story_metadata.txt")


# ── 主流程 ───────────────────────────────────────────────
def main():
    # 正式故事影片完成後預設上傳；測試模式永遠只產生預覽。
    enable_yt = (not IS_TEST) and os.environ.get("ENABLE_YOUTUBE_UPLOAD", "true").strip().lower() == "true"
    print(f"=== 極簡故事圖解線啟動 [{TODAY_STR}]（測試模式:{IS_TEST}）===")
    prices = fetch_opening_prices()

    # 優先使用根目錄 CHATGPT.txt 自訂深度素材；無有效內容（<100 字）時退回當日新聞。
    material, chatgpt_path = read_chatgpt_material()
    used_chatgpt = len(material) >= CHATGPT_MIN_CHARS
    if used_chatgpt:
        print(
            f"[Minimal] 偵測到 CHATGPT.txt 自訂深度素材（共 {len(material)} 字），"
            "進入專屬主題製片模式！"
        )
        print("[Minimal 1/4] 以 CHATGPT.txt 自訂深度素材撰寫生活比喻長談...")
        story = build_custom_story(material, prices)
    else:
        print("[Minimal 1/4] 抓取今日完整新聞正文...")
        news_items = gather_news()
        print(
            f"[Minimal 2/4] 選定單一主題並撰寫生活比喻長談"
            f"（{len(news_items)} 則素材）..."
        )
        story = build_story(news_items, prices)

    write_story_editorial_audit(story)
    print("[Minimal 3/4] 合成完整資訊圖解主片與 Shorts...")
    main_result = render_main_story(story)
    create_thumbnail(story)
    short_total = render_short_story(story, main_result)

    # The main-story manifest is initially written before Shorts rendering.
    # Refresh it here so the final artifact contains searches and assets from both outputs.
    manifest_path = "story_broll_manifest.json"
    if os.path.isfile(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as manifest_file:
            story_manifest = json.load(manifest_file)
        source_assets = broll_engine.get_episode_manifest()
        story_manifest["source_assets"] = source_assets
        story_manifest["search_audit"] = broll_engine.get_episode_audit()
        story_manifest["search_audit_summary"] = broll_engine.get_episode_audit_summary()
        story_manifest["metadata_relevance_method"] = "Pixabay title/tag keyword relevance v1"
        story_manifest["visual_frame_analysis"] = True
        story_manifest["visual_score_method"] = "OpenCLIP ViT-B-32 laion2b_s34b_b79k; 3 sampled frames"
        story_manifest["visual_acceptance_threshold"] = 0.22
        story_manifest["unique_assets"] = len({
            (item.get("provider"), item.get("asset_id")) for item in source_assets
        })
        story_manifest["search_audit_scope"] = "main_and_shorts"
        with open(manifest_path, "w", encoding="utf-8") as manifest_file:
            json.dump(story_manifest, manifest_file, ensure_ascii=False, indent=2)
            manifest_file.write("\n")

    render_validation = {
        "main": _validate_story_video("story_main.mp4", "極簡故事主片"),
        "short": _validate_story_video("story_short.mp4", "極簡故事 Shorts"),
    }
    print(f"[Minimal Render QA] 影音檔完整性通過：{render_validation}")
    print("[Minimal 4/4] 輸出 metadata...")
    write_metadata(story, main_result)

    # 輸出標準化發佈清單，供雲端一鍵發佈腳本（publish_preview_to_youtube.py）使用。
    import youtube_uploader
    story_description = (
        open("story_metadata.txt", encoding="utf-8").read()
        if os.path.exists("story_metadata.txt") else ""
    )
    youtube_uploader.write_publish_bundle(
        pipeline_type="story",
        main_video_path="story_main.mp4",
        short_video_path="story_short.mp4",
        thumb_path="story_thumb.jpg",
        main_title=story["yt_title"],
        main_description=story_description,
        short_title=f"{story['yt_title']}｜{int(short_total)} 秒精華 #Shorts",
        short_description=(
            f"完整極簡故事：https://is.gd/2JOYTF\n\n"
            "📊 比特汪 BTC 定期定額公開帳本（即時追蹤）：https://is.gd/2JOYTF\n\n"
            "本節目為市場資訊分享，不構成任何投資建議。"
            + _broll_attribution_text()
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
    video_id = youtube_uploader.upload_main_video(
        youtube, video_path="story_main.mp4", thumb_path="story_thumb.jpg",
        title=story["yt_title"], description=description,
        tags=["加密貨幣", "比特幣", "以太幣", "區塊鏈", "極簡故事", "幣看趨勢"],
        show_dca=False, cur_p=0, btc_pct=0.0, fng_num=0, is_test=IS_TEST,
    )
    youtube_uploader.upload_short_video(
        youtube, short_path="story_short.mp4", main_video_id=video_id,
        cur_p=0, fng_num=0, today_str=TODAY_STR,
        short_title=f"{story['topic_title']} #Shorts",
        description_suffix=_broll_attribution_text(),
    )


if __name__ == "__main__":
    main()
    print("[Minimal] 縮圖完成：story_thumb.jpg")