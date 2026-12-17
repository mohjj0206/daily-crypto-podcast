"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '穩定幣超車以太幣了！一顆一美元的 USDT，市值衝上第二名。'),
    ('+0%', '+12%', '十二月十六日，USDT 市值約一千七百一十五億美元，以太幣只剩一千六百五十五億，差了六十億。'),
    ('+0%', '+12%', '一個月前，以太幣還領先四百九十億。短短一個月，排名直接翻過來。'),
    ('+0%', '+12%', '重點是，USDT 自己也在縮水，市值比四月高點少了一百八十多億。'),
    ('+0%', '+12%', '所以不是錢衝進穩定幣，是以太幣跌得更快，七天跌了約百分之九。'),
    ('+0%', '+12%', '彭博策略師麥格隆警告，泰達下一步可能超車比特幣；但比特幣市值還有約八千八百億，距離還很遠。'),
    ('+0%', '+12%', '不過以太幣只要漲約百分之三，排名就可能再翻回來，這場第二名之爭還沒結束。'),
    ('+0%', '+12%', '喵的判斷：排名翻來翻去，先別被嚇到。長期持有、現貨分批、不開槓桿。'),
    ('+0%', '+12%', '你覺得以太幣搶得回第二名嗎？留言選邊，也點題想看哪個幣。每天兩則時事拆解，訂閱跟上，晚上還有一則！'),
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
