"""Google Cloud TTS 合成、SSML 分段與片尾音訊準備。"""

import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.request


TTS_SSML_BYTE_LIMIT = 4500
_EMOTION_TAG = re.compile(r"\[(excited|serious|analytical|debate)\]")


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


def synth_audio_segment(item, file_prefix, normalize_long_term_terms, display_text, pronounce_for_tts, build_ssml_inner):
    tts_host = "".join(["https", "://", "texttospeech.", "googleapis.", "com"])
    tts_url = f"{tts_host}/v1/text:synthesize?key={os.environ['GOOGLE_TTS_KEY'].strip()}"

    idx, (role, txt) = item
    txt = normalize_long_term_terms(txt)
    display_line = display_text(txt)
    # 雙軌分離：字幕／簡報保留原始格式，僅 TTS 發音用臨時副本做數字轉換。
    tts_speak_text = pronounce_for_tts(txt)
    v_name = "cmn-TW-Wavenet-B" if role == "男" else "cmn-TW-Wavenet-A"
    fallback_voice = "cmn-TW-Standard-B" if role == "男" else "cmn-TW-Standard-A"
    pitch = -1.5 if role == "男" else 1.5
    chunks = _split_tts_text(tts_speak_text, build_ssml_inner)
    if len(chunks) > 1:
        print(f"口播第 {idx + 1} 句超過 TTS 5000 bytes，已切成 {len(chunks)} 段。")

    def request_tts(voice_name, spoken_text):
        payload_tts = json.dumps({
            "input": {"ssml": _ssml_document(spoken_text, build_ssml_inner)},
            "voice": {"languageCode": "cmn-TW", "name": voice_name},
            "audioConfig": {"audioEncoding": "MP3", "pitch": pitch, "speakingRate": 1.0},
        }).encode("utf-8")
        req = urllib.request.Request(
            tts_url,
            data=payload_tts,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))

    def synthesize_chunk(spoken_text):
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
    part_names = []
    for part_index, chunk in enumerate(chunks):
        part_name = fn if len(chunks) == 1 else f"{file_prefix}_{idx:04d}_p{part_index:02d}.mp3"
        response = synthesize_chunk(chunk)
        with open(part_name, "wb") as handle:
            handle.write(base64.b64decode(response["audioContent"]))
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
    return idx, fn, display_line, dur


def create_outro_audio(outro_duration, outro_pause):
    outro_source = next(
        (path for path in ("outro.mp3", "info.mp3") if os.path.exists(path)),
        None,
    )
    if outro_source:
        audio_filter = (
            f"volume=0.35,apad=whole_dur={outro_duration:g},"
            f"afade=t=in:st=0:d=1,"
            f"afade=t=out:st={outro_duration - 2.5:g}:d=2.5"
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
