"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+0%', '+12%', '幣安切斷 KuCoin！你在兩邊之間轉帳，可能直接被扣住審查。'),
    ('+0%', '+12%', '十二月十八日，歐盟第二十二輪對俄制裁生效，十六家機構被列入交易禁令，KuCoin 也在名單上。'),
    ('+0%', '+12%', '幣安公告說，不再處理涉及這些平台的交易，直接轉、繞一圈間接轉，都不要。'),
    ('+0%', '+12%', '如果硬轉，資金可能被扣下做合規審查，錢包也可能被限制。唯一退場窗到明年一月七日，要先找客服。'),
    ('+0%', '+12%', 'Bybit 也跟進，把十六家放進受限名單，還明說全球平台都適用。'),
    ('+0%', '+12%', 'KuCoin 十二月十七日回應，禁令只影響歐盟用戶，非歐盟照常，也說會尋求複審。'),
    ('+0%', '+12%', '問題在幣安公告沒寫只限歐盟。台灣用戶自己帳戶互轉，也可能被攔，別拿真金白銀去試。'),
    ('+0%', '+12%', '喵的判斷：這不是資產凍結，是交易通道被切。長期持有、現貨分批、不開槓桿，幣放自己錢包更安心。'),
    ('+0%', '+12%', '你有在用 KuCoin 嗎？留言告訴喵，也點題想看哪件事。每天兩則時事拆解，訂閱跟上，晚上還有一則！'),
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
                "User-Agent": "kucoin-cut-short-azure",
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
