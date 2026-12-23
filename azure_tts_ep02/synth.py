"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '募資六千五百萬美元的二層網路要關門，錢還在裡面怎麼辦？'),
    ('+0%', '+12%', '以太坊二層Eclipse，十二月二十二日宣布逐步關閉，主網不再開發，叫用戶開始把資金移出。'),
    ('+0%', '+12%', '時間表記好：明年一月十五日關存款，二月十五日是開始提ETH的最後一天，台北時間晚上八點截止。'),
    ('+0%', '+12%', '二月二十八日領取截止，三月三十一日網路停止處理交易，留在裡面的資產，就不能再透過二層提走。'),
    ('+0%', '+12%', '提幣還要等二十四小時，最低零點零零二顆ETH；其他應用和橋，可能更早關，別拖到最後一天。'),
    ('+0%', '+12%', '它鎖倉高峰曾約四千八百九十萬美元，十二月二十二日只剩約三萬五千九百美元，跌了百分之九十九點九。'),
    ('+0%', '+12%', '今年關閉的加密協議已達一百一十一個。募資大、名氣大，都不保證網路永遠活著；錢放哪條鏈，就要盯那條鏈的公告。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。不常用的二層，別把錢忘在裡面。'),
    ('+0%', '+12%', '你錢包裡有沒有忘記的二層資產？留言點題下一條鏈。每天兩則避坑拆解，訂閱跟上，明天中午見！'),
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
                "User-Agent": "eclipse-short-azure",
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
