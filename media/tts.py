"""TTS 合成（Azure 台灣腔為主、Google 備援）、SSML 分段與片尾音訊準備。"""

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request


TTS_SSML_BYTE_LIMIT = 4500

# Daily 主影片與 Shorts 統一使用 1.16 倍 Google Cloud TTS 基準語速
#（2026-12-14 Mo 否決太慢：232 字/分鐘；修漏傳 profile 後 1.2 約 273，
# 再加停頓瘦身與情緒表拉開，目標 275–290 字/分鐘）。
# C 方案（2026-12-12）：情緒的語速起伏由逐句 SSML prosody 承擔，
# audioConfig 只給統一基準，不再依情緒加乘（見 EMOTION_SPEAKING_RATE_FACTOR）。
DAILY_TTS_PROFILE = {"speaking_rate": 1.16, "azure_rate_percent": 22}
# All channel programmes share the same host voices; Special Topic/Mini Story
# follow the Daily pace. Book Deep Dive overrides via TTS_RATE_PROFILE=book
# (set by scripts/book_deep_dive.py) for a slower listening pace.
CHANNEL_TTS_PROFILE = DAILY_TTS_PROFILE
BOOK_TTS_PROFILE = {"speaking_rate": 1.0, "azure_rate_percent": 8}

# Azure 台灣腔定版（Mo 2026-12-14 22:45 聽小樣定版「聲音 ok」）：
# 以太喵 HsiaoChen、比特汪 YunJhe。金鑰只在 GitHub Secrets
# AZURE_SPEECH_KEY / AZURE_SPEECH_REGION，絕不寫入 code。
# Azure 失敗/額度用完（429）自動切回 Google cmn-TW-Wavenet-A/B。
AZURE_VOICE_PROFILE = {
    "female": "zh-TW-HsiaoChenNeural",
    "male": "zh-TW-YunJheNeural",
}
_azure_disabled_reason = None
# Azure Free F0 上限 20 requests/60s；併發合成會打爆配額觸發 429。
# 全域節流：請求起始間隔至少 3.2 秒，429 時退避重試，仍失敗才切 Google。
_azure_request_lock = threading.Lock()
_azure_last_request_at = 0.0
# Azure 額度紀律（Mo 2026-12-15 00:08）：失敗上限/用量記帳，見
# media/azure_budget.py。連續失敗 2 次停用本集 Azure 切 Google；
# 429 單段最多重試 1 次；test_mode 預設不用 Azure。
try:
    from media import azure_budget as _azure_budget
except Exception:  # pragma: no cover - 直接以模組檔執行時
    import azure_budget as _azure_budget  # type: ignore
_azure_retry_policy = _azure_budget.RetryPolicy()
_azure_ledger = None
_azure_ledger_lock = threading.Lock()


def _get_azure_ledger():
    global _azure_ledger
    with _azure_ledger_lock:
        if _azure_ledger is None:
            _azure_ledger = _azure_budget.UsageLedger(
                os.environ.get("AZURE_USAGE_LEDGER",
                               "azure_usage.jsonl").strip()
                or "azure_usage.jsonl")
        return _azure_ledger

# 主持人語音設定：要換台灣語音只改這一個常數（再由 _resolve_voice_settings
# 讀取）。現行：女聲 cmn-TW-Wavenet-A（以太喵）、男聲 cmn-TW-Wavenet-B（比特汪），
# 備援 Standard-A/B。專案內已知的其他 cmn-TW 台灣國語選項只有男聲
# cmn-TW-Wavenet-C 與 cmn-TW-Neural2-A/B（見 scripts/tts_voice_audition.py）；
# Chirp 3 HD（Orus/Kore/Puck/Zephyr）官方列為 cmn-CN 中國普通話，不是台灣
# 口音，不列入可切換選項。除上述 Wavenet／Standard／Neural2 外，Google Cloud
# TTS 沒有其他台灣國語語音可換——不要編造不存在的語音 ID。
HOST_VOICE_PROFILE = {
    "language_code": "cmn-TW",
    "female": "cmn-TW-Wavenet-A",
    "male": "cmn-TW-Wavenet-B",
    "fallback_female": "cmn-TW-Standard-A",
    "fallback_male": "cmn-TW-Standard-B",
    "alternate_male": "cmn-TW-Wavenet-C",
    "alternate_female": "cmn-TW-Neural2-A",
    "alternate_male_neural2": "cmn-TW-Neural2-B",
}

# 情緒語速／停頓對照（只改 media/tts.py 的這組參數，不改語音 ID）：
# C 方案：audioConfig 語速一律是基準 1.2x，不再依情緒加乘，否則會與
# SSML 逐句 rate 雙重疊加（興奮句衝到 1.4x 以上）。情緒的語速起伏
# 全部由 scripts/voice_text.py 的 _EMOTION SSML rate 承擔；
# 興奮稍快、嚴肅與重大數據放慢；重大數據前後的短停頓由 SSML <break> 執行，
# 見 scripts/voice_text.py 的 _EMOTION break（data 190ms、serious 220ms）與
# 數字前 100ms 停頓。factor 乘上 audioConfig 基準語速（預設 1.16x）。
EMOTION_SPEAKING_RATE_FACTOR = {
    "excited": 1.0, "serious": 1.0, "data": 1.0, "analytical": 1.0, "debate": 1.0,
}
EMOTION_PAUSE_MS = {
    "excited": 70, "serious": 220, "data": 190, "analytical": 110, "debate": 80,
}


def detect_emotion(text):
    """回傳本段第一個情緒標籤（[excited]/[serious]/[data]/[analytical]/[debate]），無則 None。"""
    found = _EMOTION_TAG.findall(str(text or ""))
    return found[0] if found else None


def emotion_speaking_rate(text, base_rate=1.2):
    """audioConfig 語速一律是基準語速（C 方案）：情緒的語速起伏由逐句
    SSML prosody 承擔，這裡不再依情緒加乘，避免雙重疊加。"""
    try:
        base = float(base_rate)
    except (TypeError, ValueError):
        base = 1.2
    emotion = detect_emotion(text)
    factor = EMOTION_SPEAKING_RATE_FACTOR.get(emotion, 1.0) if emotion else 1.0
    return round(min(4.0, max(0.25, base * factor)), 3)
_EMOTION_TAG = re.compile(r"\[(excited|serious|data|analytical|debate)\]")


def _ssml_document(text, build_ssml_inner):
    return f"<speak>{build_ssml_inner(text)}</speak>"


def _split_tts_text(text, build_ssml_inner):
    """Google TTS 的 SSML 上限是 5000 bytes。超長口播先按標點切開。"""
    raw = str(text or "").strip()
    if not raw:
        return [raw]

    def fits(chunk):
        return len(_ssml_document(chunk, build_ssml_inner).encode("utf-8")) <= TTS_SSML_BYTE_LIMIT

    if fits(raw):
        return [raw]

    pieces = [part for part in re.split(r"(?<=[，。！？、；：…!?;\\n])", raw) if part]
    chunks = []
    buffer = ""
    active_emotion = None
    for piece in pieces or [raw]:
        markers = _EMOTION_TAG.findall(piece)
        if active_emotion and not markers:
            piece = f"[{active_emotion}]{piece}"
        candidate = f"{buffer}{piece}"
        if buffer and not fits(candidate):
            chunks.append(buffer)
            buffer = piece
        else:
            buffer = candidate
        if markers:
            active_emotion = markers[-1]
    if buffer:
        chunks.append(buffer)

    fitted = []
    for chunk in chunks:
        if fits(chunk):
            fitted.append(chunk)
            continue
        start = 0
        active_emotion = None
        while start < len(chunk):
            prefix = f"[{active_emotion}]" if active_emotion and not _EMOTION_TAG.match(chunk[start:]) else ""
            low, high, best = 1, len(chunk) - start, 1
            while low <= high:
                mid = (low + high) // 2
                if fits(prefix + chunk[start:start + mid]):
                    best = mid
                    low = mid + 1
                else:
                    high = mid - 1
            fragment = chunk[start:start + best]
            fitted.append(prefix + fragment)
            markers = _EMOTION_TAG.findall(fragment)
            if markers:
                active_emotion = markers[-1]
            start += best
    return [part.strip() for part in fitted if part.strip()] or [raw]


def _split_plain_tts_text(text, byte_limit=TTS_SSML_BYTE_LIMIT):
    """Split Google TTS plain-text input without exceeding the UTF-8 byte limit."""
    raw = str(text or "").strip()
    if not raw:
        return [raw]
    limit = max(256, int(byte_limit))
    if len(raw.encode("utf-8")) <= limit:
        return [raw]
    pieces = [part for part in re.split(r"(?<=[，。！？、；：…!?;\n])", raw) if part]
    chunks = []
    buffer = ""
    for piece in pieces or [raw]:
        if len(piece.encode("utf-8")) > limit:
            if buffer:
                chunks.append(buffer)
                buffer = ""
            fragment = ""
            for char in piece:
                if fragment and len((fragment + char).encode("utf-8")) > limit:
                    chunks.append(fragment)
                    fragment = char
                else:
                    fragment += char
            if fragment:
                chunks.append(fragment)
            continue
        if buffer and len((buffer + piece).encode("utf-8")) > limit:
            chunks.append(buffer)
            buffer = piece
        else:
            buffer += piece
    if buffer:
        chunks.append(buffer)
    return [chunk for chunk in chunks if chunk] or [raw]


def _resolve_voice_settings(role, voice_profile=None):
    profile = voice_profile if isinstance(voice_profile, dict) else {}
    primary = profile.get("primary_voices") or {}
    fallback = profile.get("fallback_voices") or {}
    pitch_by_role = profile.get("pitch_by_role") or {}
    input_format = str(profile.get("input_format") or "ssml").strip().lower()
    if input_format not in {"ssml", "text"}:
        raise ValueError(f"不支援的 Google TTS input_format：{input_format!r}")
    if os.environ.get("TTS_RATE_PROFILE", "").strip().lower() == "book":
        profile = {**profile, **BOOK_TTS_PROFILE}
    return {
        "primary_voice": primary.get(role) or HOST_VOICE_PROFILE["male" if role == "男" else "female"],
        "fallback_voice": fallback.get(role) or HOST_VOICE_PROFILE["fallback_male" if role == "男" else "fallback_female"],
        "azure_voice": AZURE_VOICE_PROFILE["male" if role == "男" else "female"],
        "azure_rate_percent": int(profile.get("azure_rate_percent", 18)),
        "pitch": float(pitch_by_role.get(role, -1.5 if role == "男" else 1.5)),
        "speaking_rate": float(profile.get("speaking_rate", 1.0)),
        "input_format": input_format,
        "timeout_seconds": max(5.0, float(profile.get("timeout_seconds", 30))),
    }


def _build_tts_input(text, input_format, build_ssml_inner):
    if input_format == "text":
        return {"text": text}
    return {"ssml": _ssml_document(text, build_ssml_inner)}


_SSML_PITCH_RE = re.compile(r'pitch="([+-]?\d+(?:\.\d+)?)st"')


def plan_chunk_seeds(chunks, build_ssml_inner, prev_pitch_st, uniform_audio_rate=False):
    """預先算好每個 TTS chunk 的起始音高狀態（跨 chunk 接續）。

    長對話切成多段 chunk 後，每段都是獨立的 TTS 請求；若每段都帶同一顆
    對話起始種子，第二段會從對話開頭的音高重算，chunk 邊界的跳變就不再
    受夾限。這個函數用 build_ssml_inner 本身做純探測（只讀 pitch 標記，
    不發請求），把上一段的結尾音高當下一段的種子串起來；單段對話
    只回傳 [prev_pitch_st]，行為與舊版完全一致。

    種子是 (prev, prev2) 二元組（第五輪：動量煞車需要連續三句狀態）；
    傳入單一浮點數時沿用舊語義（prev2 預設等於 prev）。回傳的種子與傳入
    的種子同形：二元組進、二元組出；浮點數進、浮點數出。
    """
    seeds = []
    if isinstance(prev_pitch_st, (tuple, list)):
        running = (None if prev_pitch_st[0] is None else float(prev_pitch_st[0]),
                   None if len(prev_pitch_st) < 2 or prev_pitch_st[1] is None
                   else float(prev_pitch_st[1]))
        tuple_seed = True
    else:
        running = None if prev_pitch_st is None else float(prev_pitch_st)
        tuple_seed = False
    for chunk in chunks or []:
        seeds.append(running)
        probe_ssml = build_ssml_inner(
            chunk, uniform_audio_rate=uniform_audio_rate, prev_pitch_st=running
        )
        found = _SSML_PITCH_RE.findall(probe_ssml or "")
        if found:
            if tuple_seed:
                last = float(found[-1])
                second_last = float(found[-2]) if len(found) >= 2 else (
                    running[0] if running[0] is not None else last
                )
                running = (last, second_last)
            else:
                running = float(found[-1])
    return seeds


def _tts_cache_key(role, spoken_text, chunks, settings, prev_pitch_st,
                   engine_hash, voice_text_hash):
    """TTS 快取鍵。prev_pitch_st 必須入鍵：同一句話在不同對話位置帶不同
    起始音高時，舊鍵（version 2，不含種子）會誤命中別處的舊音檔，讓新的
    夾限／情緒表對重複句完全失效。改鍵後舊快取自然失效（安全方向：只會
    多合成一次，不會誤用）。"""
    return hashlib.sha256(json.dumps({
        "version": 3, "role": role, "spoken_text": spoken_text,
        "chunks": chunks, "settings": settings,
        "prev_pitch_st": prev_pitch_st,
        "engine": engine_hash,
        "voice_text": voice_text_hash,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def write_voice_delivery_audit(report_path, pipeline, dialogues, results, voice_profile=None, infer_emotion=None):
    """Persist per-segment voice, emotion and measured audio-duration evidence."""
    from collections import Counter

    profile = voice_profile if isinstance(voice_profile, dict) else {}
    result_by_index = {}
    for row in results or []:
        if not isinstance(row, (tuple, list)) or len(row) < 4:
            continue
        try:
            result_by_index[int(row[0])] = {
                "audio_file": str(row[1] or ""),
                "duration_seconds": round(float(row[3]), 3),
            }
        except (TypeError, ValueError):
            continue

    segments = []
    for index, dialogue in enumerate(dialogues or []):
        if not isinstance(dialogue, (tuple, list)) or len(dialogue) < 2:
            continue
        role, text = str(dialogue[0] or ""), str(dialogue[1] or "")
        settings = _resolve_voice_settings(role, profile)
        audio = result_by_index.get(index, {})
        emotion = infer_emotion(text) if callable(infer_emotion) else "unclassified"
        segments.append({
            "segment": index + 1,
            "speaker": role,
            "emotion": emotion,
            "text": text,
            "configured_primary_voice": settings["primary_voice"],
            "configured_fallback_voice": settings["fallback_voice"],
            "duration_seconds": audio.get("duration_seconds"),
            "audio_file": audio.get("audio_file"),
        })

    durations = [
        item["duration_seconds"] for item in segments
        if isinstance(item.get("duration_seconds"), (int, float))
        and item["duration_seconds"] > 0
    ]
    report = {
        "schema_version": 1,
        "pipeline": str(pipeline),
        "tts_engine": "Azure AI Speech zh-TW (HsiaoChen/YunJhe), Google cmn-TW fallback" if os.environ.get("AZURE_SPEECH_KEY", "").strip() else "Google Cloud Text-to-Speech",
        "speaking_rate": float(profile.get("speaking_rate", 1.0)),
        "uniform_audio_rate": bool(profile.get("uniform_audio_rate", False)),
        "input_format": str(profile.get("input_format") or "ssml"),
        "emotion_control": "SSML prosody pitch+rate per clause, clause pauses and emphasis; audioConfig base rate uniform 1.2x",
        "emotion_counts": dict(Counter(item["emotion"] for item in segments)),
        "speaker_counts": dict(Counter(item["speaker"] for item in segments)),
        "segment_count": len(segments),
        "measured_audio_duration_seconds": round(sum(durations), 3),
        "segments_with_measured_duration": len(durations),
        "segments_missing_duration": len(segments) - len(durations),
        "segments": segments,
    }
    directory = os.path.dirname(str(report_path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as report_file:
        json.dump(report, report_file, ensure_ascii=False, indent=2)
        report_file.write("\n")
    print("[Voice Delivery] " + json.dumps({
        "pipeline": report["pipeline"],
        "speaking_rate": report["speaking_rate"],
        "emotion_counts": report["emotion_counts"],
        "segments": report["segment_count"],
        "measured_audio_duration_seconds": report["measured_audio_duration_seconds"],
        "report": str(report_path),
    }, ensure_ascii=False))
    return report

def synth_audio_segment(item, file_prefix, normalize_long_term_terms, display_text, pronounce_for_tts, build_ssml_inner, voice_profile=None, prev_pitch_st=None):
    tts_host = "".join(["https", "://", "texttospeech.", "googleapis.", "com"])
    tts_url = f"{tts_host}/v1/text:synthesize?key={os.environ.get('GOOGLE_TTS_KEY', '').strip()}"

    idx, (role, txt) = item
    txt = normalize_long_term_terms(txt)
    display_line = display_text(txt)
    # 雙軌分離：字幕／簡報保留原始格式，僅 TTS 發音用臨時副本做數字轉換。
    tts_speak_text = pronounce_for_tts(txt)
    profile = voice_profile if isinstance(voice_profile, dict) else {}
    # 跨對話夾限：本句對話的第一個子句繼承上一句對話的結尾音高（由呼叫端
    # 用 plan_dialogue_pitches 預先算好），否則平行合成時每句對話的夾限
    # 都從 None 重置，相鄰句跳變可達 8.41st（2026-12-13 重測）。
    # 種子放在可變 cell 裡：長對話切成多段 chunk 時，每段合成前改帶
    # plan_chunk_seeds 算好的接續種子（見下方 parts 迴圈），不是每段
    # 都重用對話起始種子。
    seed_cell = [prev_pitch_st]
    def _seeded_ssml_builder(value, uniform_audio_rate=False):
        return build_ssml_inner(
            value, uniform_audio_rate=uniform_audio_rate, prev_pitch_st=seed_cell[0],
        )
    ssml_builder = (
        (lambda value: _seeded_ssml_builder(value, uniform_audio_rate=True))
        if profile.get("uniform_audio_rate") else _seeded_ssml_builder
    )
    settings = _resolve_voice_settings(role, profile)
    v_name = settings["primary_voice"]
    fallback_voice = settings["fallback_voice"]
    pitch = settings["pitch"]
    # audioConfig 語速一律是基準 1.2x（C 方案）；情緒的語速與音高起伏
    # 由逐句 SSML prosody 承擔。語音 ID 不變，停頓仍由 SSML <break>
    #（voice_text.build_ssml_inner）執行。
    speaking_rate = emotion_speaking_rate(tts_speak_text, settings["speaking_rate"])
    input_format = settings["input_format"]
    timeout_seconds = settings["timeout_seconds"]
    chunks = (
        _split_plain_tts_text(tts_speak_text, profile.get("byte_limit", TTS_SSML_BYTE_LIMIT))
        if input_format == "text" else _split_tts_text(tts_speak_text, ssml_builder)
    )
    if len(chunks) > 1:
        print(f"口播第 {idx + 1} 句超過 TTS 輸入上限，已切成 {len(chunks)} 段。")

    def request_tts(voice_name, spoken_text):
        tts_input = _build_tts_input(spoken_text, input_format, ssml_builder)
        payload_tts = json.dumps({
            "input": tts_input,
            "voice": {"languageCode": "cmn-TW", "name": voice_name},
            "audioConfig": {"audioEncoding": "MP3", "pitch": pitch, "speakingRate": speaking_rate},
        }).encode("utf-8")
        req = urllib.request.Request(
            tts_url,
            data=payload_tts,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return json.loads(urllib.request.urlopen(req, timeout=timeout_seconds).read().decode("utf-8"))

    def request_azure(spoken_text):
        global _azure_disabled_reason
        key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
        region = os.environ.get("AZURE_SPEECH_REGION", "eastasia").strip() or "eastasia"
        if not key or _azure_disabled_reason:
            return None
        # 額度紀律：test_mode 預設不用 Azure（快取/Google），正式或
        # dispatch 明確 use_azure 才用；用量 >=95% 自動切 Google。
        _ledger = _get_azure_ledger()
        _decision = _azure_budget.decide_engine(
            test_mode=_azure_budget.env_test_mode(),
            dispatch_azure=_azure_budget.env_dispatch_azure(),
            monthly_used=_ledger.monthly_total())
        if _decision["engine"] != "azure":
            print(f"[TTS provider] azure skipped ({_decision['reason']}); "
                  f"google voice={v_name} segment={idx + 1}")
            return None
        if _decision["warn"]:
            print("[TTS provider] WARNING azure monthly usage >=80% "
                  f"of {_azure_budget.MONTHLY_QUOTA_CHARS} chars")
        rate = settings["azure_rate_percent"]
        inner = ssml_builder(spoken_text) if input_format == "ssml" else None
        if inner:
            # Google SSML rate="94%" means 0.94x; Azure reads a bare percent
            # as a relative increase (+94%), which nearly doubles the pace.
            # Convert to signed relative percent for Azure.
            inner = re.sub(
                r'rate="(\d+(?:\.\d+)?)%"',
                lambda m: f'rate="{float(m.group(1)) - 100:+.0f}%"',
                inner,
            )
        if inner is None:
            import html as _html
            inner = _html.escape(spoken_text, quote=False)
        ssml = (
            "<speak version='1.0' xml:lang='zh-TW'>"
            f"<voice name='{settings['azure_voice']}'>"
            f"<prosody rate='{rate:+d}%'>{inner}</prosody>"
            "</voice></speak>"
        )
        req = urllib.request.Request(
            f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=ssml.encode("utf-8"), method="POST",
            headers={
                "Ocp-Apim-Subscription-Key": key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
                "User-Agent": "daily-crypto-podcast",
            },
        )
        global _azure_last_request_at
        last_error = None
        for attempt in range(2):  # 429 單段最多重試 1 次（額度紀律）
            try:
                with _azure_request_lock:
                    wait = 3.2 - (time.monotonic() - _azure_last_request_at)
                    if wait > 0:
                        time.sleep(wait)
                    _azure_last_request_at = time.monotonic()
                with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
                    audio = response.read()
                if not audio:
                    raise RuntimeError("Azure TTS returned empty audio")
                print(f"[TTS provider] azure voice={settings['azure_voice']} rate={rate:+d}% segment={idx + 1}")
                _azure_retry_policy.record_success()
                try:
                    _get_azure_ledger().record(
                        len(spoken_text),
                        "test" if _azure_budget.env_test_mode() else "formal")
                except OSError:
                    pass
                return {"audioContent": base64.b64encode(audio).decode("ascii")}
            except urllib.error.HTTPError as error:
                last_error = error
                if error.code == 429 and attempt < 1:
                    backoff = 15
                    print(f"[TTS provider] azure 429 rate limit; retry 1/1 after {backoff}s segment={idx + 1}")
                    time.sleep(backoff)
                    continue
                break
            except Exception as error:
                last_error = error
                break
        error = last_error
        code = getattr(error, "code", None)
        reason = f"HTTP {code}" if code else type(error).__name__
        # 連續失敗達上限（2 次）才停用本集 Azure；單次失敗只切本段，
        # 避免一次抖動整集失去台灣腔。影片照出、不卡住。
        if _azure_retry_policy.record_failure(reason):
            _azure_disabled_reason = reason
            print(f"[TTS provider] azure disabled for this episode "
                  f"({_azure_disabled_reason}, consecutive failures "
                  f"{_azure_retry_policy.consecutive_failures}); "
                  "falling back to Google for remaining segments")
        else:
            print(f"[TTS provider] azure failed ({reason}); google for "
                  f"segment={idx + 1}, azure retry next segment")
        return None

    def synthesize_chunk(spoken_text):
        azure_result = request_azure(spoken_text)
        if azure_result is not None:
            _engine_used[0] = "azure"
            return azure_result
        _engine_used[0] = "google"
        print(f"[TTS provider] google voice={v_name} segment={idx + 1}")
        try:
            return request_tts(v_name, spoken_text)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8", errors="replace")
            try:
                error_message = json.loads(error_body).get("error", {}).get("message", error_body)
            except json.JSONDecodeError:
                error_message = error_body
            error_text = str(error_message).lower()
            unsupported_voice = e.code in (400, 404) and "voice" in error_text and any(
                phrase in error_text
                for phrase in ("not supported", "unsupported", "not available", "unavailable", "does not exist", "not valid", "invalid")
            )
            if not unsupported_voice:
                print(f"Google TTS API error ({e.code}) for voice '{v_name}': {error_message}")
                raise
            print(f"Google TTS voice '{v_name}' is unavailable; retrying with '{fallback_voice}'.")
            return request_tts(fallback_voice, spoken_text)

    fn = f"{file_prefix}_{idx:04d}.mp3"
    # 逐段 hash 快取一律啟用（額度紀律）：同一句重跑不重合成。
    # 快取鍵分引擎——test_mode 的 Google 音檔不可冒充正式 Azure 音檔，
    # 但正式 Azure 快取在 test render 可直接重用（零額度、聲音一致）。
    cache_root = (os.environ.get("TTS_CACHE_DIR", "").strip()
                  or os.environ.get("MINI_STORY_TTS_CACHE_DIR", "").strip()
                  or ".tts_cache")
    cache_path = None
    _engine_used = [None]
    if True:  # 所有管線逐段快取（額度紀律）
        voice_text_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "scripts",
            "voice_text.py",
        )
        voice_text_hash = (
            hashlib.sha256(open(voice_text_path, "rb").read()).hexdigest()
            if os.path.isfile(voice_text_path) else ""
        )
        # engine_hash 用穩定版本字串，不用 tts.py 檔案 hash——改程式
        # 不應讓全部快取失效重燒額度；聲線/語速已在 settings 入鍵。
        def _key_for(engine):
            return _tts_cache_key(
                role, tts_speak_text, chunks, settings, prev_pitch_st,
                f"azure-budget-v1:{engine}", voice_text_hash)
        os.makedirs(cache_root, exist_ok=True)
        # 優先重用 Azure 快取（零額度）。正式 render（決策 azure）不可
        # 誤用 test_mode 留下的 Google 快取，否則正式片失去台灣腔；
        # test render 則任何快取都可重用（零額度）。
        _want_azure = _azure_budget.decide_engine(
            test_mode=_azure_budget.env_test_mode(),
            dispatch_azure=_azure_budget.env_dispatch_azure(),
            monthly_used=_get_azure_ledger().monthly_total()
        )["engine"] == "azure" and bool(
            os.environ.get("AZURE_SPEECH_KEY", "").strip())
        for _eng in (("azure",) if _want_azure else ("azure", "google")):
            _cand = os.path.join(cache_root, _key_for(_eng) + ".mp3")
            if os.path.isfile(_cand) and os.path.getsize(_cand) > 0:
                cache_path = _cand
                _engine_used[0] = _eng
                break
        if cache_path is None:
            # 未命中：依額度決策決定本次合成引擎，鍵先占位，合成後
            # 以實際引擎鍵保存（synthesize_chunk 會回填 _engine_used）
            cache_path = os.path.join(cache_root, _key_for("pending") + ".mp3")
        if _engine_used[0] and os.path.isfile(cache_path) and os.path.getsize(cache_path) > 0:
            shutil.copy2(cache_path, fn)
            try:
                cached_duration = float(subprocess.check_output([
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", fn,
                ], stderr=subprocess.DEVNULL).decode().strip())
                if cached_duration > 0:
                    print(f"[Production TTS Cache] 命中第 {idx + 1} 段（{cached_duration:.2f}s）。")
                    return idx, fn, display_line, cached_duration
            except Exception:
                pass
            try:
                os.remove(cache_path)
            except OSError:
                pass
    part_names = []
    # 每段 chunk 合成前帶入自己的接續種子（plan_chunk_seeds 預先算好）；
    # 單段對話時 chunk_seeds == [prev_pitch_st]，與舊行為完全一致。
    # 純文字 input_format 不走 SSML，不需要探測。
    chunk_seeds = (
        plan_chunk_seeds(
            chunks, build_ssml_inner, prev_pitch_st,
            uniform_audio_rate=bool(profile.get("uniform_audio_rate")),
        )
        if input_format != "text" else [prev_pitch_st] * len(chunks)
    )
    for part_index, chunk in enumerate(chunks):
        seed_cell[0] = chunk_seeds[part_index]
        part_name = fn if len(chunks) == 1 else f"{file_prefix}_{idx:04d}_p{part_index:02d}.mp3"
        response = synthesize_chunk(chunk)
        with open(part_name, "wb") as handle:
            handle.write(base64.b64decode(response["audioContent"], validate=True))
        part_names.append(part_name)
    if len(part_names) > 1:
        list_name = f"{file_prefix}_{idx:04d}_parts.txt"
        with open(list_name, "w", encoding="utf-8") as handle:
            for part_name in part_names:
                handle.write(f"file '{part_name}'\n")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_name, "-c", "copy", fn],
            check=True,
        )
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", fn]).decode().strip())
    if cache_path and dur > 0 and _engine_used[0] in ("azure", "google"):
        # 以實際引擎鍵保存；pending 占位鍵不寫入
        _final = os.path.join(
            cache_root, _key_for(_engine_used[0]) + ".mp3")
        if os.path.abspath(_final) != os.path.abspath(cache_path):
            temporary_cache = _final + ".tmp"
            shutil.copy2(fn, temporary_cache)
            os.replace(temporary_cache, _final)
            print(f"[Production TTS Cache] 已保存第 {idx + 1} 段語音快取"
                  f"（{_engine_used[0]}）。")
    return idx, fn, display_line, dur


def create_outro_audio(outro_duration, outro_pause):
    outro_source = next(
        (path for path in ("outro.mp3", "info.mp3") if os.path.exists(path)),
        None,
    )
    if outro_source:
        fade_out_duration = min(2.0, float(outro_duration))
        fade_out_start = max(0.0, float(outro_duration) - fade_out_duration)
        audio_filter = (
            f"volume=0.35,apad=whole_dur={outro_duration:g},"
            f"afade=t=in:st=0:d=1,"
            f"afade=t=out:st={fade_out_start:g}:d={fade_out_duration:g}"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", outro_source, "-t", f"{outro_duration:g}",
                "-af", audio_filter, "-ar", "24000", "-ac", "1",
                "-c:a", "libmp3lame", "-b:a", "64k", "outro_music.mp3",
            ],
            check=True,
        )
    else:
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-t", f"{outro_duration:g}", "-ar", "24000", "-ac", "1",
                "-c:a", "libmp3lame", "-b:a", "64k", "outro_music.mp3",
            ],
            check=True,
        )
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", f"{outro_pause:g}", "-ar", "24000", "-ac", "1",
            "-c:a", "libmp3lame", "-b:a", "64k", "outro_pause.mp3",
        ],
        check=True,
    )


def synthesize_segments(items, synthesize_one, *, max_workers=5, context="TTS"):
    """Run the shared TTS worker pool and return validated, index-ordered segments.

    The callback owns programme-specific voice profiles and text normalization;
    concurrency, result ordering, and duration validation are common to every show.
    """
    import math
    from concurrent.futures import ThreadPoolExecutor

    queued = list(items or [])
    if not queued:
        return []
    workers = max(1, min(int(max_workers), len(queued)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(synthesize_one, queued))
    try:
        results.sort(key=lambda item: int(item[0]))
    except (TypeError, ValueError, IndexError) as error:
        raise RuntimeError(f"[{context}] TTS returned a malformed segment index.") from error
    indexes = []
    for item in results:
        if not isinstance(item, (tuple, list)) or len(item) < 4:
            raise RuntimeError(f"[{context}] TTS returned an incomplete segment result: {item!r}")
        try:
            index = int(item[0])
            duration = float(item[3])
        except (TypeError, ValueError, IndexError) as error:
            raise RuntimeError(f"[{context}] TTS returned invalid segment metadata: {item!r}") from error
        if not math.isfinite(duration) or duration <= 0:
            raise RuntimeError(f"[{context}] TTS segment {index} has invalid duration: {duration!r}")
        if not str(item[1] or "").strip():
            raise RuntimeError(f"[{context}] TTS segment {index} has no audio filename.")
        indexes.append(index)
    if len(indexes) != len(set(indexes)):
        raise RuntimeError(f"[{context}] TTS returned duplicate segment indexes: {indexes}")
    if len(results) != len(queued):
        raise RuntimeError(f"[{context}] TTS segment count mismatch: expected {len(queued)}, got {len(results)}.")
    return results