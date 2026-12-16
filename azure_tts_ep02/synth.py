"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '一百四十五萬顆以太幣，正在排隊離開質押！這是逃命，還是換倉？'),
    ('+0%', '+12%', '十二月十五日，退出隊列一百四十四萬六千七百九十五顆，進場只有三十三萬六千八百二十五顆，差了四倍多。'),
    ('+0%', '+12%', '換算約二十億美元。十一月三十日，隊列才三萬六千五百九十八顆，半個月膨脹近四十倍。'),
    ('+0%', '+12%', '為什麼這麼慢？網路每天最多處理五萬七千六百顆，新申請要等二十六天，再加約六天提領。'),
    ('+0%', '+12%', '注意，排隊不等於賣出。九成三是完整退出驗證者，來源以 Lido 和交易所為主，也可能只是換服務商。'),
    ('+0%', '+12%', '同時，還有四千四百五十萬顆在質押，佔供應量百分之三十六點四，退出隊列只佔質押量約百分之三點三。'),
    ('+0%', '+12%', '開發者十二月十五日在測試網試加速退出，速度可望變四倍，但主網還沒定日期，救不了現在這條隊。'),
    ('+0%', '+12%', '喵的判斷：這是信心變弱的訊號，不是明天就砸盤。立場一樣，長期持有、現貨分批、不開槓桿。'),
    ('+0%', '+12%', '你覺得這批以太幣解鎖後，會賣掉還是換地方質押？留言選邊。每天兩則時事拆解，訂閱跟上，晚上還有一則！'),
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
