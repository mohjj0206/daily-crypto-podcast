import json, os, urllib.request, xml.sax.saxutils as xu
key=os.environ['AZURE_SPEECH_KEY']; region=os.environ.get('AZURE_SPEECH_REGION','eastasia')
lines=json.load(open('azure_tts_ep02/lines.json'))
os.makedirs('azure_tts_ep02/out',exist_ok=True)
for i,text in enumerate(lines):
    ssml=(f"<speak version='1.0' xml:lang='zh-TW'>"
          f"<voice name='zh-TW-HsiaoChenNeural'>"
          f"<prosody rate='+32%' pitch='+4%'>{xu.escape(text)}</prosody>"
          f"</voice></speak>")
    req=urllib.request.Request(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode('utf-8'),
        headers={'Ocp-Apim-Subscription-Key':key,
                 'Content-Type':'application/ssml+xml',
                 'X-Microsoft-OutputFormat':'audio-48khz-192kbitrate-mono-mp3',
                 'User-Agent':'miaodong-ep02-sample'})
    with urllib.request.urlopen(req,timeout=60) as r:
        data=r.read()
    open(f'azure_tts_ep02/out/L{i}.mp3','wb').write(data)
    print(i,len(data))
