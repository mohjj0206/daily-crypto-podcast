"""Azure TTS synth for BTC one-month outlook Shorts r2 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    # (pitch, rate, text)
    ("+6%", "+18%", "比特幣一個月後，上看六萬，還是下看兩萬六？大跌之後，名人全都表態了！"),
    ("+0%", "+14%", "先說現況。十二月初比特幣跌破五萬，低點約四萬零七百八十二，現在約四萬七千美元。"),
    ("-5%", "+8%", "看跌最兇的是圖表分析師 Peter Brandt，十二月四日警告災難正在醞釀，第一目標三萬八，悲觀跌破兩萬六。"),
    ("+0%", "+12%", "渣打銀行也下修了。Kendrick 十二月四日把年底目標從十萬砍到六萬，理由是人工智慧與量子威脅。"),
    ("+2%", "+14%", "但也有人說跌完了。Bitrue 十二月八日認為四萬零七百八十二就是底部，十二月區間四萬二到五萬二。"),
    ("+0%", "+14%", "大戶這邊，Saylor 十二月十一到十三日連續喊比特幣是安全的，還暗示再買入，不過買入消息待證實。"),
    ("-2%", "+4%", "所以往後一個月，上看五萬二到六萬，下看三萬八，極端情境兩萬六。這是推估，不是投資建議。"),
    ("+2%", "+12%", "喵的結論很簡單：不開槓桿、不追短線，長期持有、現貨分批，跌的時候照計畫買。"),
    ("+7%", "+20%", "你站哪一邊？六萬派還是兩萬六派？留言告訴喵，記得訂閱，我們下集見！"),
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
                "User-Agent": "btc-short-r2-azure",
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
