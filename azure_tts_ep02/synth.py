"""Azure TTS synth for ETH upgrade trial Shorts 2026-12-15 (9 lines, HsiaoChen).
Per-line SSML prosody + graded breaks. Run in GitHub Actions where
AZURE_SPEECH_KEY / AZURE_SPEECH_REGION secrets exist. No key in code.
Lines mirror azure_tts_ep02/lines.json.
"""
import glob, json, os, urllib.request, xml.sax.saxutils as xu

LINES = [
    ('+6%', '+18%', '硬體錢包也出事？十一萬客戶的姓名住址，全被看光了！'),
    ('+0%', '+14%', '十二月十四日，Trezor 證實，物流夥伴 Skladon 資料外洩，影響十一萬四千一百三十三名客戶。'),
    ('+2%', '+14%', '其中一萬零一百六十九人是今年十一月到十二月下單，其餘約十萬四千筆，多半是二零二一年的舊訂單。'),
    ('-5%', '+10%', '外洩的是姓名、電話、住址、信箱和買了哪一款錢包。詐騙集團已經照著資料，寄出釣魚簡訊。'),
    ('+0%', '+12%', '好消息是，助記詞、PIN 碼和密碼短語都沒外洩，Trezor 和物流商本來就不保存這些。'),
    ('-2%', '+12%', '真正危險的是，對方知道你有幣、住哪裡，假客服一通電話，就可能騙你交出助記詞。'),
    ('-2%', '+8%', '記住，Trezor 不會打電話、不會傳簡訊，更不會要你的助記詞。收到就刪，不要點連結。'),
    ('+2%', '+12%', '冷錢包鎖得住幣，鎖不住訂單資料。長期持有、現貨分批，安全也要分層守。'),
    ('+7%', '+20%', '你買冷錢包會用真名真住址嗎？留言告訴喵。每天兩則時事拆解，訂閱跟上，晚上還有一則！'),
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
                "User-Agent": "trezor-short-azure",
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
