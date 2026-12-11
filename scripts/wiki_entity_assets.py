"""自動從維基百科、Wikidata、Open Library 與 Wikimedia Commons 採集人物、書籍與特定建築物授權素材。

安全授權原則：
1. 所有收錄影像皆必須回查 Wikimedia Commons 的 extmetadata，僅接受可商業使用授權
   （CC0、CC BY、CC BY-SA、Public domain），嚴格排除合理使用（Fair Use）、NC、ND。
2. 優先以維基百科主條目（en/zh Wikipedia `pageimages`）與 Wikidata `P18` 鎖定精準主體，
   若無可商用主圖（例如現代書籍封面多為版權非自由圖片），再回退至 Wikimedia Commons
   搜尋該人物／書籍展覽／特定建築實景的商用授權相片。
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import media_asset_library
from media.broll_visual_relevance import score_image_relevance
from scripts import commons_asset_collector

USER_AGENT = "DailyCryptoPodcastMediaBot/1.0 (Wikipedia/Wikimedia Commons entity asset research)"
EN_WIKI_API = "https://en.wikipedia.org/w/api.php"
ZH_WIKI_API = "https://zh.wikipedia.org/w/api.php"
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
OPEN_LIBRARY_API = "https://openlibrary.org/search.json"

# 排除節目名稱與常見非書籍《》詞彙
_BOOK_TITLE_STOPWORDS = {
    "幣看深潛", "幣看日報", "每日加密晨報", "加密貨幣日報", "比特幣日報",
    "憲法", "公司法", "證券交易法", "銀行法", "洗錢防制法", "民法", "刑法",
}

_NON_PERSON_ENGLISH_WORDS = {
    "bitcoin", "ethereum", "solana", "ripple", "cardano", "tether", "binance",
    "coinbase", "blackrock", "fidelity", "microstrategy", "strategy", "sec",
    "fed", "federal", "reserve", "bank", "exchange", "capital", "ventures",
    "foundation", "protocol", "network", "chain", "token", "coin", "etf",
    "building", "tower", "bridge", "plaza", "center", "centre", "university",
    "street", "wall", "silicon", "valley", "white", "house", "capitol",
}

# ── 常見加密／財經／科技人物中英對照表 ───────────────────────────
# tuple: (中文別名清單, 英文維基條目／檢索名稱, 補充檢索關鍵字)
KNOWN_PEOPLE: list[tuple[tuple[str, ...], str, str]] = [
    (("中本聰", "Satoshi Nakamoto", "Satoshi"), "Satoshi Nakamoto", "Satoshi Nakamoto Bitcoin statue"),
    (("維塔利克", "布特林", "V神", "Vitalik Buterin"), "Vitalik Buterin", "Vitalik Buterin Ethereum portrait"),
    (("布萊恩·阿姆斯壯", "阿姆斯壯", "Brian Armstrong"), "Brian Armstrong (businessman)", "Brian Armstrong Coinbase CEO"),
    (("趙長鵬", "CZ", "Changpeng Zhao"), "Changpeng Zhao", "Changpeng Zhao Binance"),
    (("麥可·賽勒", "賽勒", "Michael Saylor"), "Michael J. Saylor", "Michael Saylor portrait"),
    (("班克曼-弗里德", "班克曼", "SBF", "Sam Bankman-Fried"), "Sam Bankman-Fried", "Sam Bankman-Fried portrait"),
    (("蓋瑞·詹斯勒", "詹斯勒", "Gary Gensler"), "Gary Gensler", "Gary Gensler SEC portrait"),
    (("鮑爾", "鮑威爾", "傑洛姆·鮑爾", "Jerome Powell"), "Jerome Powell", "Jerome Powell Federal Reserve portrait"),
    (("葉倫", "珍妮特·葉倫", "Janet Yellen"), "Janet Yellen", "Janet Yellen Treasury portrait"),
    (("馬斯克", "伊隆·馬斯克", "Elon Musk"), "Elon Musk", "Elon Musk portrait"),
    (("巴菲特", "華倫·巴菲特", "Warren Buffett"), "Warren Buffett", "Warren Buffett portrait"),
    (("蒙格", "查理·蒙格", "Charlie Munger"), "Charlie Munger", "Charlie Munger portrait"),
    (("達里歐", "瑞·達里歐", "Ray Dalio"), "Ray Dalio", "Ray Dalio portrait"),
    (("木頭姐", "凱薩琳·伍德", "凱西·伍德", "Cathie Wood"), "Cathie Wood", "Cathie Wood ARK Invest"),
    (("芬克", "賴瑞·芬克", "Larry Fink"), "Larry Fink", "Larry Fink BlackRock"),
    (("戴蒙", "傑米·戴蒙", "Jamie Dimon"), "Jamie Dimon", "Jamie Dimon JPMorgan"),
    (("尼克·薩博", "薩博", "Nick Szabo"), "Nick Szabo", "Nick Szabo cryptography"),
    (("哈爾·芬尼", "芬尼", "Hal Finney"), "Hal Finney (computer scientist)", "Hal Finney computer scientist"),
    (("亞當·貝克", "Adam Back"), "Adam Back", "Adam Back Hashcash Bitcoin"),
    (("加文·伍德", "Gavin Wood"), "Gavin Wood", "Gavin Wood Ethereum Polkadot"),
    (("查爾斯·霍斯金森", "霍斯金森", "Charles Hoskinson"), "Charles Hoskinson", "Charles Hoskinson Cardano"),
    (("傑克·多西", "多西", "Jack Dorsey"), "Jack Dorsey", "Jack Dorsey portrait"),
    (("彼得·提爾", "提爾", "Peter Thiel"), "Peter Thiel", "Peter Thiel portrait"),
    (("馬克·安德里森", "安德里森", "Marc Andreessen"), "Marc Andreessen", "Marc Andreessen portrait"),
    (("海耶克", "弗里德里希·海耶克", "Friedrich Hayek"), "Friedrich Hayek", "Friedrich Hayek economist"),
    (("傅利曼", "米爾頓·傅利曼", "Milton Friedman"), "Milton Friedman", "Milton Friedman economist"),
    (("凱因斯", "約翰·梅納德·凱因斯", "John Maynard Keynes"), "John Maynard Keynes", "John Maynard Keynes economist"),
    (("亞當·斯密", "Adam Smith"), "Adam Smith", "Adam Smith economist"),
    (("葛林斯潘", "Alan Greenspan"), "Alan Greenspan", "Alan Greenspan Federal Reserve"),
    (("柏南奇", "班·柏南奇", "Ben Bernanke"), "Ben Bernanke", "Ben Bernanke Federal Reserve"),
    (("川普", "唐納·川普", "Donald Trump"), "Donald Trump", "Donald Trump portrait"),
    (("塔雷伯", "納西姆·塔雷伯", "Nassim Nicholas Taleb"), "Nassim Nicholas Taleb", "Nassim Nicholas Taleb portrait"),
    (("麥可·路易斯", "Michael Lewis"), "Michael Lewis", "Michael Lewis author"),
    (("克里斯·迪克森", "Chris Dixon"), "Chris Dixon", "Chris Dixon venture capital"),
    (("賽菲丁·阿莫斯", "Saifedean Ammous"), "Saifedean Ammous", "Saifedean Ammous Bitcoin economist"),
    (("納撒尼爾·波普爾", "Nathaniel Popper"), "Nathaniel Popper", "Nathaniel Popper journalist"),
    (("傑夫·布斯", "Jeff Booth"), "Jeff Booth", "Jeff Booth author"),
    (("摩根·豪澤爾", "Morgan Housel"), "Morgan Housel", "Morgan Housel author"),
    (("哈拉瑞", "尤瓦爾·赫拉利", "Yuval Noah Harari"), "Yuval Noah Harari", "Yuval Noah Harari author"),
    (("黃仁勳", "Jensen Huang"), "Jensen Huang", "Jensen Huang NVIDIA portrait"),
    (("奧特曼", "山姆·奧特曼", "Sam Altman"), "Sam Altman", "Sam Altman OpenAI portrait"),
    (("羅斯·烏布利希", "烏布利希", "Ross Ulbricht"), "Ross Ulbricht", "Ross Ulbricht"),
    (("馬克·卡佩萊斯", "Mark Karpelès"), "Mark Karpelès", "Mark Karpeles Mt Gox"),
    (("佛瑞德·艾爾薩姆", "Fred Ehrsam"), "Fred Ehrsam", "Fred Ehrsam Coinbase"),
    (("史蒂夫·賈伯斯", "賈伯斯", "Steve Jobs"), "Steve Jobs", "Steve Jobs portrait"),
    (("比爾·蓋茲", "蓋茲", "Bill Gates"), "Bill Gates", "Bill Gates portrait"),
    (("貝佐斯", "傑夫·貝佐斯", "Jeff Bezos"), "Jeff Bezos", "Jeff Bezos portrait"),
]

# ── 常見財經／加密／思想書籍中英對照表 ───────────────────────────
KNOWN_BOOKS: list[tuple[tuple[str, ...], str, str]] = [
    (("比特幣標準", "The Bitcoin Standard"), "The Bitcoin Standard", "The Bitcoin Standard book economics"),
    (("數位黃金", "Digital Gold"), "Digital Gold (book)", "Digital Gold Bitcoin book"),
    (("無限機器", "The Infinite Machine"), "The Infinite Machine", "Ethereum book The Infinite Machine"),
    (("加密國王", "Kings of Crypto"), "Kings of Crypto", "Coinbase Kings of Crypto book"),
    (("區塊鏈革命", "Blockchain Revolution"), "Blockchain Revolution", "Blockchain Revolution book"),
    (("精通比特幣", "Mastering Bitcoin"), "Mastering Bitcoin", "Mastering Bitcoin book"),
    (("金錢心理學", "The Psychology of Money"), "The Psychology of Money", "The Psychology of Money book"),
    (("黑天鵝效應", "黑天鵝", "The Black Swan"), "The Black Swan: The Impact of the Highly Improbable", "The Black Swan book Nassim Taleb"),
    (("國富論", "The Wealth of Nations"), "The Wealth of Nations", "The Wealth of Nations Adam Smith book"),
    (("通往奴役之路", "The Road to Serfdom"), "The Road to Serfdom", "The Road to Serfdom Hayek book"),
    (("貨幣非國家化", "Denationalisation of Money"), "The Denationalisation of Money", "Denationalisation of Money Hayek"),
    (("從0到1", "Zero to One"), "Zero to One", "Zero to One Peter Thiel book"),
    (("讀寫擁有", "Read Write Own"), "Read Write Own", "Read Write Own Chris Dixon book"),
    (("失控的幣圈帝國", "Going Infinite"), "Going Infinite", "Going Infinite Michael Lewis book"),
    (("明日的價格", "The Price of Tomorrow"), "The Price of Tomorrow", "The Price of Tomorrow Jeff Booth book"),
    (("漫步華爾街", "A Random Walk Down Wall Street"), "A Random Walk Down Wall Street", "A Random Walk Down Wall Street book"),
    (("非理性繁榮", "Irrational Exuberance"), "Irrational Exuberance (book)", "Irrational Exuberance book"),
    (("智慧型股票投資人", "聰明的投資者", "The Intelligent Investor"), "The Intelligent Investor", "The Intelligent Investor book"),
    (("大賣空", "The Big Short"), "The Big Short", "The Big Short Michael Lewis book"),
    (("人類大歷史", "Sapiens"), "Sapiens: A Brief History of Humankind", "Sapiens book Yuval Harari"),
]

# ── 特定建築物與金融地標中英對照表 ───────────────────────────────
KNOWN_BUILDINGS: list[tuple[tuple[str, ...], str, str]] = [
    (("紐約證券交易所", "紐交所", "New York Stock Exchange", "NYSE"), "New York Stock Exchange Building", "New York Stock Exchange Building Wall Street exterior"),
    (("聯準會大樓", "聯準會總部", "埃克爾斯大樓", "Eccles Building", "Federal Reserve Building"), "Eccles Building", "Marriner S Eccles Federal Reserve Building Washington"),
    (("華爾街", "Wall Street"), "Wall Street", "Wall Street Manhattan financial district architecture"),
    (("美國國會大廈", "國會山莊", "United States Capitol", "U.S. Capitol"), "United States Capitol", "United States Capitol Building Washington"),
    (("白宮", "White House"), "White House", "White House Washington exterior"),
    (("五角大廈", "The Pentagon"), "The Pentagon", "The Pentagon building aerial"),
    (("英格蘭銀行", "Bank of England"), "Bank of England", "Bank of England Threadneedle Street building"),
    (("歐洲央行總部", "歐洲中央銀行大樓", "European Central Bank Seat"), "Seat of the European Central Bank", "European Central Bank tower Frankfurt"),
    (("台北101", "台北 101", "Taipei 101"), "Taipei 101", "Taipei 101 skyscraper Taiwan"),
    (("帝國大廈", "Empire State Building"), "Empire State Building", "Empire State Building New York"),
    (("世貿中心一號大樓", "世界貿易中心", "One World Trade Center"), "One World Trade Center", "One World Trade Center New York"),
    (("金門大橋", "Golden Gate Bridge"), "Golden Gate Bridge", "Golden Gate Bridge San Francisco"),
    (("布魯克林大橋", "Brooklyn Bridge"), "Brooklyn Bridge", "Brooklyn Bridge New York"),
    (("史丹佛大學", "Stanford University"), "Stanford University", "Stanford University campus Memorial Church"),
    (("麻省理工學院", "MIT"), "Massachusetts Institute of Technology", "MIT Great Dome building Cambridge"),
    (("哈佛大學", "Harvard University"), "Harvard University", "Harvard University campus building"),
    (("那斯達克", "Nasdaq MarketSite", "NASDAQ"), "Nasdaq MarketSite", "Nasdaq MarketSite Times Square building"),
    (("倫敦證券交易所", "London Stock Exchange"), "London Stock Exchange", "London Stock Exchange Paternoster Square building"),
    (("東京證券交易所", "Tokyo Stock Exchange"), "Tokyo Stock Exchange", "Tokyo Stock Exchange building Nihonbashi"),
    (("國際清算銀行", "BIS Tower", "Bank for International Settlements"), "Bank for International Settlements", "BIS Tower Basel Switzerland"),
    (("美國證交會總部", "SEC Headquarters", "Station Place"), "Station Place", "SEC headquarters Washington DC building"),
    (("布雷頓森林", "華盛頓山飯店", "Mount Washington Hotel", "Bretton Woods"), "Omni Mount Washington Resort", "Mount Washington Hotel Bretton Woods"),
    (("自由女神像", "Statue of Liberty"), "Statue of Liberty", "Statue of Liberty New York"),
    (("艾菲爾鐵塔", "Eiffel Tower"), "Eiffel Tower", "Eiffel Tower Paris"),
    (("大笨鐘", "伊莉莎白塔", "Big Ben"), "Big Ben", "Big Ben Elizabeth Tower London"),
    (("羅馬競技場", "Colosseum"), "Colosseum", "Colosseum Rome architecture"),
    (("萬里長城", "Great Wall of China"), "Great Wall of China", "Great Wall of China architecture"),
    (("東京鐵塔", "Tokyo Tower"), "Tokyo Tower", "Tokyo Tower architecture"),
    (("香港中銀大廈", "Bank of China Tower"), "Bank of China Tower (Hong Kong)", "Bank of China Tower Hong Kong"),
    (("金絲雀碼頭", "Canary Wharf"), "Canary Wharf", "Canary Wharf London skyline"),
]

_BOOK_MARK_RE = re.compile(r"《([^《》\n]{2,36})》")
_ZH_EN_PAREN_RE = re.compile(
    r"([\u4e00-\u9fff·．]{2,12})\s*[（(]\s*([A-Z][a-zA-Z.-]+(?:\s+[A-Z][a-zA-Z.-]+){1,2})\s*[）)]"
)
_ZH_TRANSLIT_PERSON_RE = re.compile(
    r"(?<![\u4e00-\u9fffA-Za-z])([\u4e00-\u9fff]{1,5}[·・][\u4e00-\u9fff]{1,6})(?![\u4e00-\u9fff])"
)
_ZH_BUILDING_RE = re.compile(
    r"([\u4e00-\u9fff]{2,10}(?:大廈|大樓|總部|廣場|大橋|博物館|美術館|紀念館|圖書館|國會大廈|宮殿|大教堂|證券交易所|銀行大樓|摩天樓|高塔|塔樓))"
)
_EN_BUILDING_RE = re.compile(
    r"\b((?:[A-Z][a-zA-Z0-9'&-]+\s+){1,4}(?:Building|Tower|Exchange|Capitol|Headquarters|Palace|Bridge|Cathedral|Museum|Library|Center|Centre|Plaza|Hall|Hotel|University|Monument))\b"
)


def _norm_key(entity_type: str, name: str) -> str:
    normalized_name = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(name or "").lower())
    return f"{entity_type}:{normalized_name}"


def _contains_alias(text: str, alias: str) -> bool:
    if not alias:
        return False
    if alias.isascii():
        return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", text, re.IGNORECASE))
    return alias in text


def extract_named_entities(
    text: str,
    *,
    title: str = "",
    author: str = "",
    title_original: str = "",
    max_entities: int = 12,
) -> list[dict]:
    """從旁白文字與節目中繼資料擷取人物（person）、書籍（book）與特定建築物（building）。"""
    haystack = "\n".join(part for part in (title, title_original, author, text) if part).strip()
    if not haystack:
        return []

    entities: list[dict] = []
    seen: set[str] = set()

    def add_entity(
        entity_type: str,
        name: str,
        *,
        zh_name: str = "",
        wiki_titles: list[str] | None = None,
        commons_queries: list[str] | None = None,
    ) -> None:
        clean_name = re.sub(r"\s+", " ", str(name or "")).strip()
        if not clean_name or len(clean_name) < 2:
            return
        key = _norm_key(entity_type, clean_name)
        zh_key = _norm_key(entity_type, zh_name) if zh_name else ""
        if key in seen or (zh_key and zh_key in seen):
            return
        seen.add(key)
        if zh_key:
            seen.add(zh_key)
        titles = list(dict.fromkeys(
            item.strip() for item in (wiki_titles or [clean_name, zh_name]) if item and item.strip()
        ))
        queries = list(dict.fromkeys(
            item.strip() for item in (commons_queries or [clean_name]) if item and item.strip()
        ))
        entities.append({
            "entity_type": entity_type,
            "name": clean_name,
            "zh_name": zh_name or (clean_name if not clean_name.isascii() else ""),
            "query": queries[0] if queries else clean_name,
            "wiki_titles": titles,
            "commons_queries": queries,
        })

    # 1) 明確中繼資料：書名與作者優先收錄
    if title_original or title:
        book_en = re.sub(r"\s+", " ", str(title_original or "")).strip()
        book_zh = re.sub(r"\s+", " ", str(title or "")).strip().strip("《》")
        if book_zh in _BOOK_TITLE_STOPWORDS:
            book_zh = ""
        if book_en or book_zh:
            add_entity(
                "book",
                book_en or book_zh,
                zh_name=book_zh,
                wiki_titles=[book_en, book_zh],
                commons_queries=[f"{book_en} book" if book_en else f"{book_zh} book", book_en or book_zh],
            )
    if author:
        for part in re.split(r"[/,、與&]+", str(author)):
            author_name = part.strip()
            if len(author_name) >= 2:
                add_entity(
                    "person",
                    author_name,
                    zh_name="" if author_name.isascii() else author_name,
                    wiki_titles=[author_name],
                    commons_queries=[f"{author_name} portrait", author_name],
                )

    # 2) 高精準雙語字典比對（人物 / 書籍 / 特定建築）
    for aliases, canonical, search_query in KNOWN_PEOPLE:
        if any(_contains_alias(haystack, alias) for alias in aliases):
            zh_alias = next((alias for alias in aliases if not alias.isascii()), "")
            add_entity(
                "person",
                canonical,
                zh_name=zh_alias,
                wiki_titles=[canonical, zh_alias],
                commons_queries=[search_query, canonical],
            )

    for aliases, canonical, search_query in KNOWN_BOOKS:
        if any(_contains_alias(haystack, alias) for alias in aliases):
            zh_alias = next((alias for alias in aliases if not alias.isascii()), "")
            add_entity(
                "book",
                canonical,
                zh_name=zh_alias,
                wiki_titles=[canonical, zh_alias],
                commons_queries=[search_query, canonical],
            )

    for aliases, canonical, search_query in KNOWN_BUILDINGS:
        if any(_contains_alias(haystack, alias) for alias in aliases):
            zh_alias = next((alias for alias in aliases if not alias.isascii()), "")
            add_entity(
                "building",
                canonical,
                zh_name=zh_alias,
                wiki_titles=[canonical, zh_alias],
                commons_queries=[search_query, canonical],
            )

    # 3) 通用規則抽取：書名號《...》
    for match in _BOOK_MARK_RE.finditer(haystack):
        candidate = match.group(1).strip()
        if not candidate or candidate in _BOOK_TITLE_STOPWORDS:
            continue
        if any(candidate.endswith(suffix) for suffix in ("法", "條例", "法案", "公報", "報告")):
            continue
        add_entity(
            "book",
            candidate,
            zh_name=candidate,
            wiki_titles=[candidate],
            commons_queries=[f"{candidate} book", candidate],
        )

    # 4) 通用規則抽取：中文（English Name）雙語人名／地標
    for match in _ZH_EN_PAREN_RE.finditer(haystack):
        zh_part, en_part = match.group(1).strip(), match.group(2).strip()
        words = [word.lower() for word in en_part.split()]
        if any(word in _NON_PERSON_ENGLISH_WORDS for word in words):
            continue
        add_entity(
            "person",
            en_part,
            zh_name=zh_part,
            wiki_titles=[en_part, zh_part],
            commons_queries=[f"{en_part} portrait", en_part],
        )

    # 5) 通用規則抽取：中文音譯間隔號人名（如 納西姆·塔雷伯）
    for match in _ZH_TRANSLIT_PERSON_RE.finditer(haystack):
        person_zh = match.group(1).strip()
        add_entity(
            "person",
            person_zh,
            zh_name=person_zh,
            wiki_titles=[person_zh],
            commons_queries=[person_zh],
        )

    # 6) 通用規則抽取：特定建築物（中文後綴＋英文專名建築）
    for match in _ZH_BUILDING_RE.finditer(haystack):
        building_zh = match.group(1).strip()
        if any(generic in building_zh for generic in ("這棟", "那棟", "一座", "每個", "任何", "許多", "當地")):
            continue
        add_entity(
            "building",
            building_zh,
            zh_name=building_zh,
            wiki_titles=[building_zh],
            commons_queries=[f"{building_zh} building", building_zh],
        )

    for match in _EN_BUILDING_RE.finditer(haystack):
        building_en = match.group(1).strip()
        add_entity(
            "building",
            building_en,
            zh_name="",
            wiki_titles=[building_en],
            commons_queries=[f"{building_en} exterior", building_en],
        )

    return entities[:max(1, int(max_entities))]


def _fetch_json(url: str, params: dict | None = None, timeout: int = 20) -> dict:
    full_url = url
    if params:
        full_url = url + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(full_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _verify_commons_file(file_title: str, *, fetch_json=_fetch_json) -> dict | None:
    """回查 Wikimedia Commons 確認該圖片確屬可商用授權（CC0 / CC BY / CC BY-SA / Public domain）。"""
    cleaned = str(file_title or "").strip()
    if not cleaned:
        return None
    if not cleaned.lower().startswith("file:"):
        cleaned = "File:" + cleaned
    # 排除向量圖示與非靜態影像格式，維持實景攝影／高畫質肖像質感
    lower_name = cleaned.lower()
    if lower_name.endswith((".svg", ".ogv", ".webm", ".ogg", ".wav", ".mp3", ".pdf", ".djvu", ".tif", ".tiff")):
        return None
    payload = fetch_json(
        commons_asset_collector.API,
        {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "titles": cleaned,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|size",
            "iiurlwidth": 1600,
        },
    )
    pages = (payload.get("query") or {}).get("pages") or []
    if isinstance(pages, dict):
        pages = list(pages.values())
    for page in pages:
        if page.get("missing"):
            continue
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        license_name = commons_asset_collector._license(meta)
        if not license_name:
            return None
        width = int(info.get("thumbwidth") or info.get("width") or 0)
        height = int(info.get("thumbheight") or info.get("height") or 0)
        if width and width < 320:
            return None
        if height and height < 240:
            return None
        image_url = info.get("thumburl") or info.get("url") or ""
        if not image_url:
            return None
        page_title = str(page.get("title") or cleaned)
        creator = re.sub(r"<[^>]+>", "", str(meta.get("Artist", {}).get("value") or "")).strip()
        source_url = "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(page_title.replace(" ", "_"))
        return {
            "file_title": page_title,
            "image_url": image_url,
            "source_url": source_url,
            "source_id": "commons:" + str(page.get("pageid") or page_title),
            "creator": creator,
            "license_name": license_name,
            "width": width,
            "height": height,
        }
    return None


def _query_wikipedia_page(api_url: str, title: str, *, fetch_json=_fetch_json) -> dict | None:
    payload = fetch_json(
        api_url,
        {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "redirects": 1,
            "titles": title,
            "prop": "pageimages|pageprops|info",
            "piprop": "name|original",
            "inprop": "url",
        },
    )
    pages = (payload.get("query") or {}).get("pages") or []
    if isinstance(pages, dict):
        pages = list(pages.values())
    for page in pages:
        if not page.get("missing"):
            return page
    # 精確條目名未命中時，以 opensearch / search 找最相近條目一次
    search_payload = fetch_json(
        api_url,
        {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "list": "search",
            "srsearch": title,
            "srlimit": 1,
        },
    )
    hits = (search_payload.get("query") or {}).get("search") or []
    if not hits:
        return None
    best_title = str(hits[0].get("title") or "").strip()
    if not best_title or best_title.lower() == title.lower():
        return None
    retry = fetch_json(
        api_url,
        {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "redirects": 1,
            "titles": best_title,
            "prop": "pageimages|pageprops|info",
            "piprop": "name|original",
            "inprop": "url",
        },
    )
    retry_pages = (retry.get("query") or {}).get("pages") or []
    if isinstance(retry_pages, dict):
        retry_pages = list(retry_pages.values())
    return next((page for page in retry_pages if not page.get("missing")), None)


def _wikidata_p18_filename(qid: str, *, fetch_json=_fetch_json) -> str:
    if not qid:
        return ""
    payload = fetch_json(
        WIKIDATA_API,
        {
            "action": "wbgetentities",
            "format": "json",
            "ids": qid,
            "props": "claims",
        },
    )
    entity = ((payload.get("entities") or {}).get(qid) or {})
    claims = (entity.get("claims") or {}).get("P18") or []
    for claim in claims:
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _lookup_open_library_book(title: str, *, fetch_json=_fetch_json) -> dict:
    """向公開書籍資料集 Open Library 查詢書名與作者，輔助精準配對維基／Commons 素材。"""
    try:
        payload = fetch_json(OPEN_LIBRARY_API, {"title": title, "limit": 1}, timeout=12)
    except Exception:
        return {}
    docs = payload.get("docs") or []
    if not docs or not isinstance(docs[0], dict):
        return {}
    doc = docs[0]
    authors = [str(item).strip() for item in (doc.get("author_name") or []) if str(item).strip()]
    return {
        "title": str(doc.get("title") or "").strip(),
        "authors": authors[:2],
        "first_publish_year": doc.get("first_publish_year"),
    }


def resolve_wikipedia_entity_image(entity: dict, *, fetch_json=_fetch_json) -> dict | None:
    """針對單一人物／書籍／特定建築實體，從維基百科＋Wikidata＋公開資料查得經商用授權驗證的圖片。"""
    entity_type = str(entity.get("entity_type") or "general")
    titles = list(entity.get("wiki_titles") or [])
    if not titles and entity.get("name"):
        titles = [str(entity["name"])]

    extra_book_meta = {}
    if entity_type == "book":
        seed_title = str(entity.get("name") or "")
        if seed_title:
            extra_book_meta = _lookup_open_library_book(seed_title, fetch_json=fetch_json)
            canonical_book = extra_book_meta.get("title")
            if canonical_book and canonical_book not in titles:
                titles.insert(0, canonical_book)

    for title in titles:
        if not title:
            continue
        api_order = [EN_WIKI_API, ZH_WIKI_API] if title.isascii() else [ZH_WIKI_API, EN_WIKI_API]
        for api_url in api_order:
            try:
                page = _query_wikipedia_page(api_url, title, fetch_json=fetch_json)
            except Exception:
                continue
            if not page:
                continue
            wiki_url = str(page.get("fullurl") or "")
            candidate_files = []
            if page.get("pageimage"):
                candidate_files.append(str(page["pageimage"]))
            qid = str((page.get("pageprops") or {}).get("wikibase_item") or "").strip()
            if qid and not candidate_files:
                try:
                    p18 = _wikidata_p18_filename(qid, fetch_json=fetch_json)
                    if p18:
                        candidate_files.append(p18)
                except Exception:
                    pass
            for filename in candidate_files:
                try:
                    verified = _verify_commons_file(filename, fetch_json=fetch_json)
                except Exception:
                    verified = None
                if verified:
                    return {
                        **verified,
                        "entity_type": entity_type,
                        "entity_name": str(entity.get("name") or title),
                        "zh_name": str(entity.get("zh_name") or ""),
                        "query": str(entity.get("query") or entity.get("name") or title),
                        "wiki_page_url": wiki_url,
                        "wikidata_id": qid,
                        "open_library": extra_book_meta or None,
                        "data_source": "wikipedia_wikidata_commons",
                        "canonical_lead_image": True,
                    }
    return None


def _search_commons_fallback(entity: dict, *, fetch_json=_fetch_json) -> dict | None:
    """當維基百科主圖缺漏或屬非自由授權（如現代書封）時，回退至 Wikimedia Commons 商用相片搜尋。"""
    queries = list(entity.get("commons_queries") or [])
    if not queries and entity.get("name"):
        queries = [str(entity["name"])]
    for query in queries[:2]:
        try:
            payload = fetch_json(
                commons_asset_collector.API,
                {
                    "action": "query",
                    "format": "json",
                    "formatversion": 2,
                    "generator": "search",
                    "gsrsearch": "filetype:bitmap " + query,
                    "gsrnamespace": 6,
                    "gsrlimit": 6,
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata|size",
                    "iiurlwidth": 1600,
                },
            )
        except Exception:
            continue
        pages = (payload.get("query") or {}).get("pages") or []
        if isinstance(pages, dict):
            pages = list(pages.values())
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            license_name = commons_asset_collector._license(meta)
            if not license_name:
                continue
            page_title = str(page.get("title") or "")
            if page_title.lower().endswith((".svg", ".pdf", ".tif", ".tiff")):
                continue
            image_url = info.get("thumburl") or info.get("url") or ""
            if not image_url:
                continue
            creator = re.sub(r"<[^>]+>", "", str(meta.get("Artist", {}).get("value") or "")).strip()
            source_url = "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(page_title.replace(" ", "_"))
            return {
                "file_title": page_title,
                "image_url": image_url,
                "source_url": source_url,
                "source_id": "commons:" + str(page.get("pageid") or page_title),
                "creator": creator,
                "license_name": license_name,
                "entity_type": str(entity.get("entity_type") or "general"),
                "entity_name": str(entity.get("name") or query),
                "zh_name": str(entity.get("zh_name") or ""),
                "query": query,
                "wiki_page_url": "",
                "wikidata_id": "",
                "data_source": "wikimedia_commons_search",
                "canonical_lead_image": False,
            }
    return None


def collect_wiki_entity_assets(
    entities: list[dict],
    *,
    max_assets: int = 12,
    score_visual: bool = True,
    fetch_json=_fetch_json,
    downloader=None,
) -> dict:
    """批次從維基百科／公開資料集採集人物、書籍、特定建築物授權素材並註冊至加密素材庫。"""
    download_fn = downloader or commons_asset_collector._download
    existing = {
        str(item.get("source_id") or "")
        for item in media_asset_library._read_records()
        if item.get("source_id")
    }
    collected = []
    rejected = 0
    limit = max(1, int(max_assets))

    for entity in entities or []:
        if len(collected) >= limit:
            break
        candidate = resolve_wikipedia_entity_image(entity, fetch_json=fetch_json)
        if not candidate:
            candidate = _search_commons_fallback(entity, fetch_json=fetch_json)
        if not candidate:
            rejected += 1
            continue
        source_id = str(candidate.get("source_id") or "")
        if not source_id or source_id in existing:
            continue

        entity_type = str(candidate.get("entity_type") or "general")
        entity_name = str(candidate.get("entity_name") or "")
        zh_name = str(candidate.get("zh_name") or "")
        query = str(candidate.get("query") or entity_name)
        license_name = str(candidate.get("license_name") or "")
        tags = " ".join(part for part in (entity_name, zh_name, entity_type, "wikipedia", candidate.get("file_title")) if part)
        display_title = f"{zh_name} ({entity_name})" if zh_name and zh_name != entity_name else (entity_name or str(candidate.get("file_title") or ""))

        try:
            with tempfile.TemporaryDirectory(prefix="wiki_entity_") as temp:
                image_path = os.path.join(temp, "entity.jpg")
                if not download_fn(candidate["image_url"], image_path):
                    rejected += 1
                    continue
                visual = None
                if score_visual:
                    visual = score_image_relevance(image_path, query)
                    # 維基百科／Wikidata 條目主圖本身具有權威對應關係；
                    # 若是 Commons 關鍵字回退搜尋，則須通過 OpenCLIP 視覺關聯門檻。
                    if not candidate.get("canonical_lead_image") and visual.get("available") and not visual.get("accepted"):
                        rejected += 1
                        print(f"[WikiEntity] 視覺關聯未通過：{entity_name} / {candidate.get('file_title')}")
                        continue
                record = media_asset_library.register_asset_file(
                    image_path,
                    media_type="image",
                    provider="Wikimedia Commons",
                    source_id=source_id,
                    title=display_title,
                    creator=str(candidate.get("creator") or ""),
                    source_url=str(candidate.get("source_url") or ""),
                    search_query=query,
                    tags=tags,
                    orientation="horizontal",
                    license_name=license_name,
                    license_url=commons_asset_collector.LICENSE_URL,
                    license_status="commercial_allowed_with_restrictions",
                    attribution_required=not license_name.lower().startswith("cc0"),
                    auto_reuse=True,
                    editorial_group=f"wiki_{entity_type}",
                )
                if record:
                    if visual and visual.get("available"):
                        media_asset_library.set_visual_screening(
                            record, query, visual, commons_asset_collector.MODEL_ID
                        )
                    existing.add(source_id)
                    collected.append({
                        "asset_key": record.get("asset_key"),
                        "entity_type": entity_type,
                        "entity_name": entity_name,
                        "zh_name": zh_name,
                        "title": display_title,
                        "license": license_name,
                        "source_url": candidate.get("source_url"),
                        "wiki_page_url": candidate.get("wiki_page_url"),
                        "data_source": candidate.get("data_source"),
                        "path": os.path.join(media_asset_library.ROOT, record.get("relative_path", "")),
                    })
                    print(f"[WikiEntity] 已收錄 {entity_type}：{display_title} / {license_name} ({candidate.get('data_source')})")
        except Exception as error:
            rejected += 1
            print(f"[WikiEntity] 處理失敗 {entity_name}: {type(error).__name__}: {error}")

    if collected:
        media_asset_library.prune_library()
    return {
        "provider": "Wikipedia/Wikimedia Commons",
        "entity_count": len(entities or []),
        "collected": collected,
        "rejected": rejected,
    }


def fetch_wiki_entity_image_for_text(
    text: str,
    *,
    orientation: str = "horizontal",
    exclude_keys: set[str] | None = None,
    exclude_source_ids: set[str] | None = None,
    allow_live_fetch: bool = True,
) -> str | None:
    """當文字提及人名、書名或特定建築物時，優先從素材庫或維基／公開資料取得對應實景／肖像圖片路徑。"""
    entities = extract_named_entities(text, max_entities=4)
    if not entities:
        return None
    excluded_keys = set(exclude_keys or set())
    excluded_sources = set(exclude_source_ids or set())

    # 1) 先查本地素材庫是否已有已收錄的對應實體圖片
    for entity in entities:
        for query in (entity.get("name"), entity.get("zh_name"), entity.get("query")):
            if not query:
                continue
            matches = media_asset_library.find_assets(
                query, media_type="image", orientation=orientation, limit=5
            )
            for match in matches:
                if match.get("asset_key") in excluded_keys or match.get("source_id") in excluded_sources:
                    continue
                if match.get("provider") != "Wikimedia Commons":
                    continue
                path = str(match.get("path") or "")
                if path and os.path.isfile(path):
                    return path

    # 2) 本地無存貨時，即時向維基百科／公開資料集抓取並快取（離線或逾時靜默回傳 None）
    if not allow_live_fetch:
        return None
    try:
        summary = collect_wiki_entity_assets(entities[:2], max_assets=2, score_visual=True)
    except Exception:
        return None
    for item in summary.get("collected") or []:
        path = str(item.get("path") or "")
        if path and os.path.isfile(path):
            return path
    return None
