"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '沉睡多年的比特幣，四十五小時搬走七千五百二十二顆！被說已遺棄的錢包，突然全醒了？'),
    ('+0%', '+12%', '十二月十七到十八日，二十個沉睡地址，用二十四筆交易搬走約三點四四億美元的比特幣。'),
    ('+0%', '+12%', '更巧的是，其中十個地址，就在紐約一宗訴訟列出的三萬九千零六十九個地址裡。'),
    ('+0%', '+12%', '這十個訴訟地址搬走七千一百九十二點七顆，佔百分之九十五點六，其餘十個，合計只搬三百二十九點九顆。'),
    ('+0%', '+12%', '匿名原告主張，這些錢包已被遺棄，希望法院判定，他們能依遺失物規則取得所有權。'),
    ('+0%', '+12%', '但能簽出交易，代表私鑰還在某人手上，不等於遺棄；至於為什麼現在動，動機還沒人知道。'),
    ('+0%', '+12%', '追蹤顯示，資金多半分到新地址後暫時沒再動，目前還沒有證據證明，這是準備賣出。'),
    ('+0%', '+12%', '喵的立場不變：長期持有、現貨分批、不開槓桿。古早幣移動不等於賣壓，別被標題嚇到。'),
    ('+0%', '+12%', '你覺得這是故意證明錢包有人，還是單純換新錢包？留言點題想看哪件事。每天兩則時事拆解，訂閱跟上，明天中午見！'),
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
                "User-Agent": "dormant-btc-short-azure",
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
