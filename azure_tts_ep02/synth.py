"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '六檔加密ETF一次關門，合計只剩約一千兩百九十萬美元？'),
    ('+0%', '+12%', '21Shares十二月二十三日宣布，關閉六檔美國上市加密ETF，理由只說例行檢討產品線。'),
    ('+0%', '+12%', '其中三檔是兩倍做多槓桿：HYPE、Sui、狗狗幣，管理費都是一點八九趴。'),
    ('+0%', '+12%', '最大一檔Canton，也只有約六百八十一萬美元；六檔加起來，規模小到撐不起貨架。'),
    ('+0%', '+12%', '時間記好：二零二七年一月四日最後交易，一月八日自動按淨值退現金。'),
    ('+0%', '+12%', '但一月四日收盤後到一月八日，想賣也賣不掉，只能等現金入帳。'),
    ('+0%', '+12%', '別誤會，這不是撤出加密市場：另一檔Sui現貨ETF不在名單，規模約一千五百七十五萬美元。'),
    ('+0%', '+12%', '槓桿ETF本來就不是長期持有工具。喵立場不變：現貨分批、不開槓桿。'),
    ('+0%', '+12%', '你會買兩倍槓桿ETF放長線嗎？留言點題下一檔產品。每天兩則產品避坑拆解，訂閱跟上，晚上見！'),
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
                "User-Agent": "etf-close-short-azure",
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
