"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '五億美元，二十四小時就爆掉！槓桿倉位被清算超過五億美元。'),
    ('+0%', '+12%', '十二月十七日，比特幣從四萬二千五百反彈到四萬五千三百，漲了約百分之六點六。'),
    ('+0%', '+12%', '最大一刀砍在空單：比特幣空單被清算二點四七億美元，被迫買回，價格被推上去。'),
    ('+0%', '+12%', '多單也沒逃掉，以太幣多單清算一點二六億美元，多空兩邊一起被洗。'),
    ('+0%', '+12%', '但大趨勢還沒翻：七天比特幣跌百分之十三，未平倉量也少了百分之十。'),
    ('+0%', '+12%', '交易所倒是流出四萬六千六百顆比特幣，七天連續淨流出，有人在默默搬走。'),
    ('+0%', '+12%', '交易商 QCP 直言，這波反彈還缺持續買盤；空單回補一結束，力道可能就沒了。'),
    ('+0%', '+12%', '喵的判斷：爆倉推的反彈不是反轉。長期持有、現貨分批、不開槓桿。'),
    ('+0%', '+12%', '你覺得這是真反彈，還是空單回補的假動作？留言選邊，也點題想看哪個幣。每天兩則時事拆解，訂閱跟上，明天中午見！'),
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
                "User-Agent": "eth-exit-short-azure",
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
