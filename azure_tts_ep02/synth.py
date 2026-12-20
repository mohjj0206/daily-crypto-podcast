"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '歷史十五次全都再跌！比特幣漲回四萬七，他卻說別急著進場。'),
    ('+0%', '+12%', '十二月十九日，CryptoQuant創辦人Ki Young Ju發文：比特幣可能要等宏觀市場觸底，才有持續反彈。'),
    ('+0%', '+12%', '他的理由是，過去六個月，標普五百指數有百分之五十五的交易日收跌。'),
    ('+0%', '+12%', '自一九五零年以來，類似情況出現十五次，之後美股每次都再跌，觸底時間中位數約十週。'),
    ('+0%', '+12%', '他說不用急著進場，他打算到明年二月前，逐步分批建立長期倉位。'),
    ('+0%', '+12%', '注意，這是他引用的歷史統計，不是保證比特幣一定再跌，他也沒有給價格目標。'),
    ('+0%', '+12%', '十二月二十日上午，比特幣約四萬六千九百八十二美元，單日還漲百分之一點七八，反彈和風險可以同時存在。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。別人的時間表，不是你的買賣訊號。'),
    ('+0%', '+12%', '你覺得這次會是第十六次再跌，還是歷史例外？留言點題想看哪件事。每天兩則時事拆解，訂閱跟上，晚上還有一則！'),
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
                "User-Agent": "ki-young-ju-short-azure",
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
