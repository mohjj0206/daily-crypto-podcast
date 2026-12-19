"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '日本升息到三十一年最高，比特幣不但沒崩，還漲破四萬七千美元！'),
    ('+0%', '+12%', '十二月十八日，日本央行升息一碼，利率來到百分之一點五，是一九九五年以來最高，七比二通過，二十一日生效。'),
    ('+0%', '+12%', '以前日本升息，日圓套利交易平倉，幣圈常跟著大跌。二零二四年七月那次，比特幣跌了約兩成六。'),
    ('+0%', '+12%', '這次不一樣：升息早被市場預期，日圓只短暫走強到一百六十點七八，很快又回到一百六十一附近。'),
    ('+0%', '+12%', '結果星期六比特幣二十四小時漲逾百分之六，站上四萬七千；以太幣更漲百分之八點五，到一千五百六十五美元。'),
    ('+0%', '+12%', '美國比特幣ETF星期五也轉為流入一千兩百六十萬美元，結束連續六天流出，六天共流出約十一點五億。'),
    ('+0%', '+12%', '但別高興太早：日本央行明說還會繼續升息，套利平倉壓力還沒消失，漲勢也含空單回補。'),
    ('+0%', '+12%', '喵的判斷：這次沒崩，是利空先被消化，不代表風險解除。長期持有、現貨分批、不開槓桿，別追著漲幅跑。'),
    ('+0%', '+12%', '你覺得日本再升息，比特幣還撐得住嗎？留言點題想看哪件事。每天兩則時事拆解，訂閱跟上，明天中午見！'),
]

# Graded breaks (mid-line only; trailing break would just pad the mp3):
# comma 180ms, period/exclamation 340ms, question 400ms, colon 250ms.
BREAK_AFTER = {"，": 180, "、": 180, "：": 250, "。": 340, "！": 340, "？": 400}

def ssml_inner(text):
    parts = []
    for pos, ch in enumerate(text):
        parts.append(xu.escape(ch))
        if ch in BREAK_AFTER and pos < len(text) - 1:
            parts.append(f'<break time="{BREAK_AFTER[ch]}ms"/>')
    return "".join(parts)

def main():
    key = os.environ["AZURE_SPEECH_KEY"]
    region = os.environ.get("AZURE_SPEECH_REGION", "eastasia")
    os.makedirs("azure_tts_ep02/out", exist_ok=True)
    for old in glob.glob("azure_tts_ep02/out/*.mp3"):
        os.remove(old)
    total = 0
    for i, (pitch, rate, text) in enumerate(LINES):
        ssml = (
            "<speak version='1.0' xml:lang='zh-TW'>"
            "<voice name='zh-TW-HsiaoChenNeural'>"
            f"<prosody pitch='{pitch}' rate='{rate}'>{ssml_inner(text)}</prosody>"
            "</voice></speak>"
        )
        req = urllib.request.Request(
            f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=ssml.encode("utf-8"),
            headers={
                "Ocp-Apim-Subscription-Key": key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-48khz-192kbitrate-mono-mp3",
                "User-Agent": "boj-hike-short-azure",
            },
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if len(data) < 1000:
            raise RuntimeError(f"L{i} suspiciously small: {len(data)} bytes")
        with open(f"azure_tts_ep02/out/L{i}.mp3", "wb") as f:
            f.write(data)
        total += len(text)
        print(f"L{i} chars={len(text)} pitch={pitch} rate={rate} bytes={len(data)}", flush=True)
    print(f"TOTAL_CHARS={total}")

if __name__ == "__main__":
    main()
