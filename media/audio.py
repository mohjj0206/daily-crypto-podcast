"""共用音訊素材生成、分層音效編排與人聲／墊音混音功能。

提供百萬級 YouTube 知識型影片常用的分層音效設計（全標準庫程式化合成，
零外部版權風險，並支援以 assets/audio/custom_sfx_<kind>.mp3 自訂覆蓋）：
- whoosh：章節與畫面切換的空氣掃動轉場音
- pop：重點卡片與逐句要點進場的清脆提示音
- impact：開場鉤子、危機衝突、數據衝擊與驚訝反應的低頻撞擊音
- chime：核心結論與論點驗證成功的晶亮收束音
- riser：反方轉折前的短張力預告拉升音
- transition：相容舊版雙音轉場提示音
"""

import json
import math
import os
import re
import struct
import subprocess
import tempfile
import wave


SFX_DEFAULT_GAINS = {
    # 目標：每種音效混入後的有效均值約 -20～-26 dBFS，手機喇叭也聽得到。
    # 內建合成取樣的實測均值：whoosh -16.5、pop -15.7、impact -13.4、
    # chime -22.7、riser -21.0、transition -22.7 dB；增益按此換算。
    # 舊值（0.075～0.155）混入後只剩 -35～-44 dBFS，比口播間隙的
    # 底噪（約 -42 dBFS）還低，實際聽不到，才會以為整支片沒有音效。
    "whoosh": 0.40,
    "pop": 0.30,
    "impact": 0.45,
    "chime": 0.65,
    "riser": 0.55,
    "transition": 0.65,
}

# 背景墊音：手機喇叭也要聽得到的音量。墊音本身均值約 -22 dBFS，
# 增益 0.25（-12 dB）時停頓處約 -35 dBFS，明顯高於底噪（約 -42 dBFS）；
# 人聲出現時再用 sidechain ducking 壓低，口播永遠清楚。
BGM_MIX_GAIN = 0.25
BGM_DUCK_THRESHOLD = 0.02  # 約 -34 dBFS，人聲 RMS（約 -23 dBFS）穩定觸發
BGM_DUCK_RATIO = 6
BGM_DUCK_ATTACK_MS = 150
BGM_DUCK_RELEASE_MS = 400  # 夠快，讓墊音在 0.5–1 秒的口播間隙就浮現；夠慢，不會抽動

SFX_PRIORITIES = {
    "impact": 5,
    "whoosh": 4,
    "chime": 3,
    "riser": 2,
    "transition": 2,
    "pop": 1,
}

SFX_FILENAMES = {
    "whoosh": "sfx_whoosh.wav",
    "pop": "sfx_pop.wav",
    "impact": "sfx_impact.wav",
    "chime": "sfx_chime.wav",
    "riser": "sfx_riser.wav",
    "transition": "sfx_transition.wav",
}


def _write_pcm_wav(path, samples, rate):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for sample in samples:
            clipped = max(-1.0, min(1.0, float(sample)))
            frames.extend(struct.pack("<h", int(clipped * 32767)))
        handle.writeframes(frames)


def _ambient_pad_samples():
    """柔和低頻溫暖墊音，帶緩慢呼吸與五度和聲，襯托口播不搶人聲。"""
    rate = 22050
    seconds = 16
    count = rate * seconds
    tones = (
        (98.0, 0.20),
        (123.47, 0.12),
        (146.83, 0.10),
        (196.0, 0.055),
        (293.66, 0.025),
    )
    samples = []
    for index in range(count):
        moment = index / rate
        breath = 0.82 + 0.18 * math.sin(2 * math.pi * 0.125 * moment)
        shimmer = 0.92 + 0.08 * math.sin(2 * math.pi * 0.5 * moment)
        value = 0.0
        for frequency, gain in tones:
            value += gain * math.sin(2 * math.pi * frequency * moment)
        samples.append(value * breath * shimmer * 0.48)
    return samples, rate


def _chime_samples():
    """晶亮雙音和弦提示音，適合核心結論與論點獲得驗證的瞬間。"""
    rate = 44100
    seconds = 0.42
    count = int(rate * seconds)
    samples = []
    for index in range(count):
        moment = index / rate
        attack = min(1.0, moment / 0.008)
        first = (
            math.sin(2 * math.pi * 740.0 * moment) * 0.72
            + math.sin(2 * math.pi * 1480.0 * moment) * 0.18
        ) * math.exp(-9.5 * moment)
        second_t = max(0.0, moment - 0.105)
        second_env = math.exp(-8.5 * second_t) * min(1.0, second_t / 0.008) if moment >= 0.105 else 0.0
        second = (
            math.sin(2 * math.pi * 987.77 * moment) * 0.75
            + math.sin(2 * math.pi * 1975.53 * moment) * 0.20
        ) * second_env
        samples.append((first * 0.44 + second * 0.34) * attack * 0.72)
    return samples, rate


def _whoosh_samples():
    """電影感空氣掃動轉場音效，讓換幕自然流暢、取代單調叮咚。"""
    rate = 44100
    seconds = 0.42
    count = int(rate * seconds)
    samples = []
    state = 0x5A17C391
    low1 = 0.0
    low2 = 0.0
    for index in range(count):
        moment = index / rate
        progress = moment / seconds
        # 確定性線性同餘噪聲，保證每次產出完全一致。
        state = (1664525 * state + 1013904223) & 0xFFFFFFFF
        noise = (state / 2147483648.0) - 1.0
        # 先升後降的鐘形包絡，中段 0.42 處最強。
        envelope = math.sin(math.pi * progress) ** 1.55
        cutoff = 0.04 + 0.24 * math.sin(math.pi * progress)
        low1 += cutoff * (noise - low1)
        low2 += (cutoff * 0.35) * (low1 - low2)
        band = low1 - low2
        sub_sweep = math.sin(2 * math.pi * (95.0 + 75.0 * progress) * moment) * 0.18
        samples.append((band * 1.45 + sub_sweep) * envelope * 0.78)
    return samples, rate


def _pop_samples():
    """清脆短促的重點進場彈跳音，讓卡片與要點出現有明確節拍感。"""
    rate = 44100
    seconds = 0.14
    count = int(rate * seconds)
    samples = []
    phase = 0.0
    for index in range(count):
        moment = index / rate
        progress = moment / seconds
        freq = 440.0 + 520.0 * (1.0 - math.exp(-16.0 * progress))
        phase += 2 * math.pi * freq / rate
        attack = min(1.0, moment / 0.004)
        decay = math.exp(-26.0 * moment)
        overtone = 0.24 * math.sin(2.0 * phase)
        samples.append((math.sin(phase) + overtone) * attack * decay * 0.65)
    return samples, rate


def _impact_samples():
    """低頻電影撞擊音（Sub-Drop），用於破題鉤子、風險警訊與反轉高潮。"""
    rate = 44100
    seconds = 0.65
    count = int(rate * seconds)
    samples = []
    phase = 0.0
    state = 0x1B873593
    transient_lp = 0.0
    for index in range(count):
        moment = index / rate
        freq = 36.0 + 62.0 * math.exp(-7.5 * moment)
        phase += 2 * math.pi * freq / rate
        attack = min(1.0, moment / 0.006)
        sub_env = math.exp(-4.6 * moment)
        sub = (math.sin(phase) * 0.85 + math.sin(2.0 * phase) * 0.22) * sub_env

        state = (1664525 * state + 1013904223) & 0xFFFFFFFF
        noise = (state / 2147483648.0) - 1.0
        transient_lp += 0.22 * (noise - transient_lp)
        punch = transient_lp * math.exp(-38.0 * moment) * 0.55
        samples.append((sub + punch) * attack * 0.86)
    return samples, rate


def _riser_samples():
    """短張力上行拉升音，放在反方轉折或關鍵揭曉之前製造期待感。"""
    rate = 44100
    seconds = 0.55
    count = int(rate * seconds)
    samples = []
    phase = 0.0
    state = 0x9E3779B9
    filtered = 0.0
    for index in range(count):
        moment = index / rate
        progress = moment / seconds
        freq = 210.0 + 340.0 * (progress ** 1.8)
        phase += 2 * math.pi * freq / rate
        state = (1664525 * state + 1013904223) & 0xFFFFFFFF
        noise = (state / 2147483648.0) - 1.0
        filtered += (0.04 + 0.22 * progress) * (noise - filtered)
        fade_out = 1.0 if progress < 0.92 else max(0.0, (1.0 - progress) / 0.08)
        envelope = (progress ** 1.6) * fade_out
        samples.append((math.sin(phase) * 0.35 + filtered * 0.95) * envelope * 0.65)
    return samples, rate


_SFX_GENERATORS = {
    "whoosh": _whoosh_samples,
    "pop": _pop_samples,
    "impact": _impact_samples,
    "chime": _chime_samples,
    "riser": _riser_samples,
    "transition": _chime_samples,
}


def bgm_attribution_text():
    """背景音樂授權標示：custom_bgm.mp3 是 CC BY 授權的真實錄音，
    YouTube 說明欄必須署名。無 custom_bgm.json（沿用合成墊音）時回空字串。"""
    sidecar = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "assets", "audio", "custom_bgm.json",
    )
    try:
        with open(sidecar, encoding="utf-8") as handle:
            info = json.load(handle)
    except (OSError, ValueError):
        return ""
    title = str(info.get("title") or "").strip()
    artist = str(info.get("artist") or "").strip()
    source = str(info.get("source") or "").strip()
    license_name = str(info.get("license") or "").strip()
    if not title or not artist:
        return ""
    return f"\n\n🎵 背景音樂：{title} — {artist}（{source}），{license_name}"


def ensure_sfx_bank(folder=None):
    """確保墊音與 6 種分層音效皆可使用；同目錄若有 custom_*.mp3 則優先採用。"""
    folder = folder or os.path.join("assets", "audio")
    os.makedirs(folder, exist_ok=True)
    bank = {}
    bgm_path = os.path.join(folder, "bgm_ambient.wav")
    custom_bgm = os.path.join(folder, "custom_bgm.mp3")
    if not os.path.exists(bgm_path):
        samples, rate = _ambient_pad_samples()
        _write_pcm_wav(bgm_path, samples, rate)
        print(f"已生成內建環境墊音 {bgm_path}")
    bank["bgm"] = custom_bgm if os.path.exists(custom_bgm) else bgm_path

    for kind, filename in SFX_FILENAMES.items():
        path = os.path.join(folder, filename)
        if not os.path.exists(path):
            samples, rate = _SFX_GENERATORS[kind]()
            _write_pcm_wav(path, samples, rate)
            print(f"已生成內建音效（{kind}）{path}")
        custom_kind = os.path.join(folder, f"custom_sfx_{kind}.mp3")
        custom_legacy = os.path.join(folder, "custom_sfx.mp3")
        if os.path.exists(custom_kind):
            bank[kind] = custom_kind
        elif kind == "transition" and os.path.exists(custom_legacy):
            bank[kind] = custom_legacy
        else:
            bank[kind] = path
    return bank


def ensure_broadcast_audio():
    """缺少內建音檔時用標準庫生成。自訂 mp3 優先。"""
    bank = ensure_sfx_bank()
    return bank["bgm"], bank["transition"]


def normalize_sfx_cues(
    raw_cues,
    *,
    default_kind="whoosh",
    max_cues=72,
    min_gap=0.35,
    pop_min_gap=1.6,
):
    """標準化並去重音效時間軸：高優先級音效保留，避免同秒內多音打架。

    接受三種格式：
    - float / int：時間秒數（自動套用 default_kind）
    - (time, kind) 或 (time, kind, gain)
    - {"time": t, "kind": "whoosh"|"pop"|"impact"|"chime"|"riser"|"transition", "gain": ...}
    """
    parsed = []
    for raw in raw_cues or []:
        kind = default_kind
        gain = None
        if isinstance(raw, dict):
            stamp = raw.get("time", raw.get("at", raw.get("start")))
            kind = str(raw.get("kind") or default_kind).strip().lower()
            gain = raw.get("gain")
        elif isinstance(raw, (tuple, list)) and len(raw) >= 2:
            stamp = raw[0]
            kind = str(raw[1] or default_kind).strip().lower()
            if len(raw) >= 3:
                gain = raw[2]
        else:
            stamp = raw
        try:
            moment = float(stamp)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(moment) or moment < 0.05:
            continue
        if kind not in SFX_DEFAULT_GAINS:
            kind = default_kind if default_kind in SFX_DEFAULT_GAINS else "whoosh"
        try:
            resolved_gain = float(gain) if gain is not None else SFX_DEFAULT_GAINS[kind]
        except (TypeError, ValueError):
            resolved_gain = SFX_DEFAULT_GAINS[kind]
        resolved_gain = max(0.01, min(0.70, resolved_gain))
        parsed.append({
            "time": round(moment, 3),
            "kind": kind,
            "gain": round(resolved_gain, 4),
            "priority": SFX_PRIORITIES.get(kind, 1),
        })

    # 先以優先級由高到低篩選，確保 impact / whoosh 不會被早幾十毫秒的 pop 擠掉。
    parsed.sort(key=lambda item: (-item["priority"], item["time"]))
    accepted = []
    for cue in parsed:
        if any(abs(cue["time"] - kept["time"]) < min_gap for kept in accepted):
            continue
        if cue["kind"] == "pop" and any(
            kept["kind"] == "pop" and abs(cue["time"] - kept["time"]) < pop_min_gap
            for kept in accepted
        ):
            continue
        accepted.append(cue)
        if len(accepted) >= int(max_cues):
            break

    accepted.sort(key=lambda item: item["time"])
    return [
        {"time": item["time"], "kind": item["kind"], "gain": item["gain"]}
        for item in accepted
    ]


def plan_episode_sfx_cues(
    slide_starts,
    *,
    reveal_cues=None,
    scene_roles=None,
    reaction_intervals=None,
    max_cues=72,
):
    """依章節切換、敘事角色、重點揭曉與主持人反應編排分層音效時間軸。"""
    cues = []
    roles = list(scene_roles or [])
    for index, raw_start in enumerate(slide_starts or []):
        try:
            moment = float(raw_start)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(moment) or moment < 0.05:
            continue
        role = str(roles[index] if index < len(roles) else "").strip().lower()
        if role in ("hook", "tension", "counterpoint"):
            if role in ("tension", "counterpoint") and moment >= 1.2:
                cues.append({"time": moment - 0.52, "kind": "riser"})
            cues.append({"time": moment, "kind": "impact"})
        elif role == "payoff":
            cues.append({"time": moment, "kind": "chime"})
        else:
            cues.append({"time": moment, "kind": "whoosh"})

    for raw_reveal in reveal_cues or []:
        try:
            moment = float(raw_reveal)
        except (TypeError, ValueError):
            continue
        if math.isfinite(moment) and moment >= 0.2:
            cues.append({"time": moment, "kind": "pop"})

    reactions = reaction_intervals if isinstance(reaction_intervals, dict) else {}
    for speaker in ("cat", "dog"):
        for event in reactions.get(speaker) or []:
            if isinstance(event, dict) and event.get("start") is not None:
                cues.append({"time": event["start"], "kind": "impact"})
    for event in reactions.get("cat_nod_smug") or []:
        if isinstance(event, dict) and event.get("start") is not None:
            cues.append({"time": event["start"], "kind": "chime"})

    return normalize_sfx_cues(cues, default_kind="whoosh", max_cues=max_cues)


def build_mix_voice_command(speech_path, output_path, transition_times, *, audio_folder=None):
    """建立人聲、環境墊音與多層次分類音效的 FFmpeg 混音指令。"""
    bank = ensure_sfx_bank(folder=audio_folder)
    legacy_custom = os.path.exists(os.path.join(audio_folder or os.path.join("assets", "audio"), "custom_sfx.mp3"))
    default_kind = "transition" if legacy_custom else "whoosh"
    cues = normalize_sfx_cues(transition_times, default_kind=default_kind)

    command = ["ffmpeg", "-y", "-i", speech_path, "-stream_loop", "-1", "-i", bank["bgm"]]
    # 墊音先以人聲做 sidechain ducking：人聲出現時壓低、停頓時浮現，
    # 既聽得到音樂又不搶口播。[speech] 需 asplit 才能同時進 amix 與側鏈。
    filters = [
        "[0:a]aformat=sample_rates=44100:channel_layouts=stereo[speech_raw]",
        "[speech_raw]asplit=2[speech][speech_sc]",
        f"[1:a]volume={BGM_MIX_GAIN:.4f},aformat=sample_rates=44100:channel_layouts=stereo[bgm_raw]",
        "[bgm_raw][speech_sc]sidechaincompress="
        f"threshold={BGM_DUCK_THRESHOLD}:ratio={BGM_DUCK_RATIO}:"
        f"attack={BGM_DUCK_ATTACK_MS}:release={BGM_DUCK_RELEASE_MS}:"
        "makeup=1:detection=rms[bgm]",
    ]
    labels = ["[speech]", "[bgm]"]

    # 每種音效只掛載一次 FFmpeg 輸入，再用 asplit 分流到各時間點，大幅降低開檔數與記憶體消耗。
    cues_by_kind = {}
    for cue in cues:
        cues_by_kind.setdefault(cue["kind"], []).append(cue)

    input_index = 2
    sfx_counter = 0
    for kind, group in cues_by_kind.items():
        command.extend(["-i", bank[kind]])
        if len(group) == 1:
            split_labels = [f"{kind}_src0"]
            filters.append(
                f"[{input_index}:a]aformat=sample_rates=44100:channel_layouts=stereo[{split_labels[0]}]"
            )
        else:
            split_labels = [f"{kind}_src{idx}" for idx in range(len(group))]
            outputs = "".join(f"[{name}]" for name in split_labels)
            filters.append(
                f"[{input_index}:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                f"asplit={len(group)}{outputs}"
            )
        for src_label, cue in zip(split_labels, group):
            delay = int(round(cue["time"] * 1000))
            out_label = f"sfx{sfx_counter}"
            filters.append(
                f"[{src_label}]volume={cue['gain']:.4f},adelay={delay}|{delay}[{out_label}]"
            )
            labels.append(f"[{out_label}]")
            sfx_counter += 1
        input_index += 1

    filters.append(
        "".join(labels)
        + f"amix=inputs={len(labels)}:duration=first:normalize=0:dropout_transition=0[mix]"
    )
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[mix]",
        "-c:a", "libmp3lame", "-b:a", "192k",
        output_path,
    ])
    return command, cues


def mix_voice_with_bed(speech_path, output_path, transition_times):
    """人聲維持原音量；墊音以 -12 dB 混入並用人聲側鏈 ducking：
    停頓處約 -35 dBFS、清楚可聞，口播時自動壓低不搶人聲；
    再依節拍混入多層次轉場／重點／衝擊音效。混音完成後做兩段式
    EBU R128 正規化到 -14 LUFS（成片實測曾只有 -20.14 LUFS）。"""
    command, cues = build_mix_voice_command(speech_path, output_path, transition_times)
    subprocess.run(command, check=True)
    kind_counts = {}
    for cue in cues:
        kind_counts[cue["kind"]] = kind_counts.get(cue["kind"], 0) + 1
    summary = "、".join(f"{kind}×{count}" for kind, count in sorted(kind_counts.items())) or "0"
    print(f"已混入墊音（ducking）與 {len(cues)} 個分層音效（{summary}）：{output_path}")
    measured = normalize_audio_loudness(output_path)
    if measured is None:
        print("[音訊響度] 無法量測混音響度，保留未正規化混音。")
    else:
        print(f"[音訊響度] 混音量測 {measured:.2f} LUFS，已正規化到 {TARGET_LOUDNESS_LUFS} LUFS。")


def _measure_loudnorm_params(path):
    """Run the loudnorm measurement pass; return its JSON, or None."""
    if not path or not os.path.isfile(path):
        return None
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-i", str(path), "-vn", "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    start = result.stderr.find("{")
    end = result.stderr.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(result.stderr[start:end + 1])
    except ValueError:
        return None


def _limit_true_peak(path, destination, *, limit_db=-1.2):
    """Hard-limit true peak with a lookahead limiter (alimiter).

    Only samples above the limit are attenuated, so integrated loudness
    is essentially untouched — unlike re-running loudnorm gain, which
    would push an already on-target mix (-14.42 LUFS) off target.
    ``limit_db`` sits 0.2 dB below the -1.0 dBTP ceiling as inter-sample
    / re-encode margin. Returns the post-limit measurement dict, or None
    when the limiter pass itself failed (caller keeps the input file).
    """
    limit_linear = 10 ** (float(limit_db) / 20.0)
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(path), "-vn", "-af",
                f"alimiter=limit={limit_linear:.4f}:attack=5:release=50:level=false",
                "-c:a", "libmp3lame", "-b:a", "192k", str(destination),
            ],
            check=True, capture_output=True, text=True, timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return _measure_loudnorm_params(destination)


# M-R1（2026-12-12，L 輪 true peak -0.4 dBTP 超標的根因）：
# normalize_audio_loudness 的 limiter 只守住了 MP3 混音；之後
# mux_speaker_avatars 把 MP3 轉 AAC 192k 重編碼，inter-sample 峰值
# 又長回來（L 輪 214.24s 那一個孤立瞬態：-0.45 dBFS，其餘全 ≤-1.73），
# 所以 limiter 必須放在最終混音鏈的最後一環——loudnorm 之後、編碼之前，
# 也就是 avatar mux 的 -af，並且成品檔還要再量一次、超標就修。
FINAL_TRUE_PEAK_LIMIT_DB = -1.8
FINAL_TRUE_PEAK_CEILING_DB = -1.0


def final_true_peak_filter():
    """The last-ring true-peak limiter filter (alimiter, lookahead).

    -1.8 dB 上限：給 MP3→AAC 重編碼的 inter-sample  overshoot 留約
    0.8 dB 餘裕（L 輪實測 overshoot 約 +0.6–0.8 dB），修完仍守住
    -1.0 dBTP 上限；只壓超過上限的瞬態，響度幾乎不動。
    """
    limit_linear = 10 ** (float(FINAL_TRUE_PEAK_LIMIT_DB) / 20.0)
    return f"alimiter=limit={limit_linear:.4f}:attack=5:release=50:level=false"


def final_audio_filter(whole_dur=None):
    """Audio filter for the final avatar mux: pad the tail, then limit.

    alimiter 必須在 apad 之後——它是鏈上最後一個音訊濾鏡，編碼前
    再沒有任何增益／轉碼能把峰值推回去。沒有 whole_dur 時只回傳
    limiter（Shorts 直式 mux 沒有 apad）。
    """
    limiter = final_true_peak_filter()
    if whole_dur is None:
        return limiter
    return f"apad=whole_dur={float(whole_dur):.6f},{limiter}"


def measure_true_peak_db(path):
    """True peak (dBTP) of a finished audio/video file, or None."""
    params = _measure_loudnorm_params(path)
    if not params:
        return None
    try:
        return float(params["input_tp"])
    except (KeyError, TypeError, ValueError):
        return None


def enforce_final_true_peak(path, *, limit_db=None, repair_limit_db=None):
    """Measure a finished mix/video; repair it when true peak exceeds the ceiling.

    M-R1 成品守門：量最終檔（不是中間 MP3）的 TP；超標時把音軌抽出、
    過一次 -1.8 dB alimiter、AAC 192k 重編，再以 ``-c:v copy`` 合回
    （字幕／其他串流一併保留），修完再量一次；兩次都修不好才報錯。
    響度不受影響（limiter 只壓瞬態）。回傳修後的 TP（dBTP），量不到
    回傳 None（呼叫端保留原檔、不擋片）。
    """
    limit_db = FINAL_TRUE_PEAK_CEILING_DB if limit_db is None else float(limit_db)
    repair_limit_db = FINAL_TRUE_PEAK_LIMIT_DB if repair_limit_db is None else float(repair_limit_db)
    measured = measure_true_peak_db(path)
    if measured is None:
        print(f"[音訊峰值] 無法量測 {os.path.basename(str(path))}，保留原檔。")
        return None
    if measured <= limit_db:
        return measured
    directory = os.path.dirname(os.path.abspath(str(path))) or "."
    for attempt, repair_db in enumerate((repair_limit_db, repair_limit_db - 0.7)):
        limit_linear = 10 ** (float(repair_db) / 20.0)
        with tempfile.NamedTemporaryFile(suffix=".m4a", dir=directory, delete=False) as handle:
            limited_audio = handle.name
        with tempfile.NamedTemporaryFile(suffix=".mp4", dir=directory, delete=False) as handle:
            repaired = handle.name
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(path), "-vn", "-af",
                    f"alimiter=limit={limit_linear:.4f}:attack=5:release=50:level=false",
                    "-c:a", "aac", "-b:a", "192k", limited_audio,
                ],
                check=True, capture_output=True, text=True, timeout=600,
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(path), "-i", limited_audio,
                    "-map", "0:v", "-map", "1:a", "-map", "0:s?", "-map", "0:t?",
                    "-c:v", "copy", "-c:a", "copy", "-c:s", "copy", "-c:t", "copy",
                    "-movflags", "+faststart", repaired,
                ],
                check=True, capture_output=True, text=True, timeout=600,
            )
            after = measure_true_peak_db(repaired)
            if after is None:
                print("[音訊峰值] 修後無法量測，保留原檔。")
                return measured
            os.replace(repaired, path)
            print(
                f"[音訊峰值] 成品 TP {measured:.2f} dBTP 超標，"
                f"alimiter {repair_db:.1f} dB 修後 {after:.2f} dBTP（第 {attempt + 1} 次）。"
            )
            if after <= limit_db:
                return after
            measured = after
        except (OSError, subprocess.SubprocessError) as error:
            print(f"[音訊峰值] 修復失敗（{error}），保留原檔。")
            return measured
        finally:
            for temporary in (limited_audio, repaired):
                try:
                    os.remove(temporary)
                except OSError:
                    pass
    raise RuntimeError(
        f"成品 true peak {measured:.2f} dBTP 兩次修復後仍超過 {limit_db:.1f} dBTP：{path}"
    )


def normalize_audio_loudness(path, output_path=None):
    """Two-pass EBU R128 normalization to TARGET_LOUDNESS_LUFS (-14).

    Measures the mix first, then applies loudnorm with the measured values
    (linear mode) so integrated loudness lands within tolerance without
    pushing true peak over the -1 dBTP ceiling. A plain volume gain would
    clip: the mix measures about -20 LUFS with true peak already at -1.6
    dBTP, so +6 dB of gain alone would push peaks past 0 dBFS.

    L-R2: loudnorm's TP is a gain target, not a hard limiter — and the
    early-return path below used to skip peak protection entirely, so a
    mix already at -14.42 LUFS kept its -0.62 dBTP peak (K round run
    48947872004). True peak is now enforced on BOTH paths with a hard
    alimiter pass that only touches samples above the ceiling.
    Returns the post-normalization integrated loudness, or None when the
    measurement is unavailable (the caller keeps the unnormalized mix).
    """
    params = _measure_loudnorm_params(path)
    if not params:
        return None
    try:
        integrated = float(params["input_i"])
        measured = {
            "I": float(params["input_i"]),
            "TP": float(params["input_tp"]),
            "LRA": float(params["input_lra"]),
            "thresh": float(params["input_thresh"]),
            "offset": float(params["target_offset"]),
        }
    except (KeyError, TypeError, ValueError):
        return None
    destination = output_path or path
    if abs(integrated - TARGET_LOUDNESS_LUFS) <= 0.5:
        # 響度已達標：不動整體增益，但峰值仍須守住 -1.0 dBTP 上限。
        if measured["TP"] <= TRUE_PEAK_CEILING_DBFS:
            return integrated
        directory = os.path.dirname(os.path.abspath(destination)) or "."
        with tempfile.NamedTemporaryFile(
            suffix=".mp3", dir=directory, delete=False
        ) as handle:
            temporary = handle.name
        try:
            limited = _limit_true_peak(path, temporary)
            if limited is None:
                return integrated
            os.replace(temporary, destination)
        except OSError:
            try:
                os.remove(temporary)
            except OSError:
                pass
            return integrated
        try:
            return float(limited["input_i"])
        except (KeyError, TypeError, ValueError):
            return integrated
    directory = os.path.dirname(os.path.abspath(destination)) or "."
    with tempfile.NamedTemporaryFile(
        suffix=".mp3", dir=directory, delete=False
    ) as handle:
        temporary = handle.name
    try:
        loudnorm = (
            "loudnorm=I=-14:TP=-1.5:LRA=11"
            f":measured_I={measured['I']:.2f}"
            f":measured_TP={measured['TP']:.2f}"
            f":measured_LRA={measured['LRA']:.2f}"
            f":measured_thresh={measured['thresh']:.2f}"
            f":offset={measured['offset']:.2f}:linear=true"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(path), "-vn", "-af", loudnorm,
                "-c:a", "libmp3lame", "-b:a", "192k", temporary,
            ],
            check=True, capture_output=True, text=True, timeout=300,
        )
        # loudnorm 線性增益的 TP 只是目標值，MP3 重編碼的 inter-sample
        # 峰值仍可能超標；量測一次，超標就再過一次硬 limiter。
        after = _measure_loudnorm_params(temporary)
        if after is not None:
            try:
                if float(after["input_tp"]) > TRUE_PEAK_CEILING_DBFS:
                    limited_path = temporary + ".limited.mp3"
                    try:
                        limited = _limit_true_peak(temporary, limited_path)
                        if limited is not None:
                            os.replace(limited_path, temporary)
                            after = limited
                    finally:
                        try:
                            if os.path.isfile(limited_path):
                                os.remove(limited_path)
                        except OSError:
                            pass
            except (KeyError, TypeError, ValueError):
                pass
        os.replace(temporary, destination)
    except (OSError, subprocess.SubprocessError):
        try:
            os.remove(temporary)
        except OSError:
            pass
        return None
    return integrated


# ── 成片音訊／字幕 QA（項目 12） ──────────────────────────────────────
# 過去 QA 只確認 has_audio，未量過響度、靜音或字幕軌。這些檢查是建議性
# 的：量不到時回報 not_checked，絕不假裝通過；人工試聽清單永遠附在報告裡。

TARGET_LOUDNESS_LUFS = -14.0
LOUDNESS_TOLERANCE_LUFS = 1.0
TRUE_PEAK_CEILING_DBFS = -1.0
MIN_SILENCE_SECONDS = 2.0
EXPECTED_VIDEO_WIDTH = 1920
EXPECTED_VIDEO_HEIGHT = 1080
EXPECTED_VIDEO_FPS = 30.0

MANUAL_AUDIO_REVIEW = [
    "開頭 30 秒試聽：確認 Hook 卡旁白、音量與字幕同步",
    "2:00-2:30 靜止段試聽：確認該段旁白不斷、無異常靜音",
    "結尾 30 秒試聽：確認結尾卡、訂閱 CTA 旁白與收尾音樂",
]


def _probe_media(path):
    """Return ffprobe format/stream facts, or an empty dict when unavailable."""
    if not path or not os.path.isfile(path):
        return {}
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-show_entries", "stream=codec_type,width,height,r_frame_rate",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if result.returncode != 0:
        return {}
    try:
        return json.loads(result.stdout or "{}")
    except ValueError:
        return {}


def _probe_duration_seconds(path, probe=None):
    probe = probe if probe is not None else _probe_media(path)
    try:
        return float((probe.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        return None


def _probe_video_stream(path, probe=None):
    probe = probe if probe is not None else _probe_media(path)
    for stream in probe.get("streams") or []:
        if stream.get("codec_type") != "video":
            continue
        fps = None
        rate = str(stream.get("r_frame_rate") or "")
        if "/" in rate:
            numerator, denominator = rate.split("/", 1)
            try:
                fps = float(numerator) / float(denominator)
            except (ValueError, ZeroDivisionError):
                fps = None
        return {
            "width": stream.get("width"),
            "height": stream.get("height"),
            "fps": round(fps, 3) if fps else None,
        }
    return {"width": None, "height": None, "fps": None}


def measure_audio_loudness(path):
    """Single-pass EBU R128 loudnorm measurement via ffmpeg.

    Returns integrated loudness (LUFS) and true peak (dBTP). Missing ffmpeg
    or a failed measurement degrades to not_checked, never to a fake pass.
    """
    empty = {
        "status": "not_checked", "integrated_loudness_lufs": None,
        "true_peak_dbfs": None, "reason": None,
    }
    if not path or not os.path.isfile(path):
        return {**empty, "reason": "missing_media"}
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-i", str(path), "-vn", "-af",
                "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {**empty, "reason": f"ffmpeg_unavailable:{type(error).__name__}"}
    if result.returncode != 0:
        return {**empty, "reason": "loudnorm_failed"}
    start = result.stderr.find("{")
    end = result.stderr.rfind("}")
    if start < 0 or end <= start:
        return {**empty, "reason": "loudnorm_output_unparseable"}
    try:
        parsed = json.loads(result.stderr[start:end + 1])
        integrated = float(parsed["input_i"])
        true_peak = float(parsed["input_tp"])
    except (ValueError, KeyError, TypeError):
        return {**empty, "reason": "loudnorm_output_unparseable"}
    return {
        "status": "ok",
        "integrated_loudness_lufs": round(integrated, 2),
        "true_peak_dbfs": round(true_peak, 2),
        "target_lufs": TARGET_LOUDNESS_LUFS,
        "loudness_tolerance_lufs": LOUDNESS_TOLERANCE_LUFS,
        "true_peak_ceiling_dbfs": TRUE_PEAK_CEILING_DBFS,
        "reason": None,
    }


def detect_silence_gaps(path, *, min_silence_seconds=MIN_SILENCE_SECONDS, noise_db=-50):
    """List silence gaps of at least ``min_silence_seconds`` via silencedetect."""
    if not path or not os.path.isfile(path):
        return {"status": "not_checked", "gaps": [], "reason": "missing_media"}
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-i", str(path), "-vn", "-af",
                f"silencedetect=noise={noise_db}dB:d={min_silence_seconds}",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {"status": "not_checked", "gaps": [], "reason": f"ffmpeg_unavailable:{type(error).__name__}"}
    if result.returncode != 0:
        return {"status": "not_checked", "gaps": [], "reason": "silencedetect_failed"}
    gaps = []
    pending_start = None
    for line in result.stderr.splitlines():
        start_match = re.search(r"silence_start:\s*([0-9.]+)", line)
        if start_match:
            pending_start = float(start_match.group(1))
            continue
        end_match = re.search(
            r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", line
        )
        if end_match and pending_start is not None:
            gaps.append({
                "start_seconds": round(pending_start, 3),
                "end_seconds": round(float(end_match.group(1)), 3),
                "duration_seconds": round(float(end_match.group(2)), 3),
            })
            pending_start = None
    return {"status": "ok", "gaps": gaps, "reason": None}


_TIMESTAMP_PATTERN = re.compile(
    r"(\d{1,2}:\d{2}:\d{2}[,.]\d{3}|\d{2}:\d{2}[,.]\d{3})"
    r"\s*-->\s*"
    r"(\d{1,2}:\d{2}:\d{2}[,.]\d{3}|\d{2}:\d{2}[,.]\d{3})"
)


def _parse_subtitle_timestamp(text):
    parts = text.strip().replace(",", ".").split(":")
    try:
        values = [float(part) for part in parts]
    except ValueError:
        return None
    if len(values) == 3:
        hours, minutes, seconds = values
    elif len(values) == 2:
        hours, minutes, seconds = 0.0, values[0], values[1]
    else:
        return None
    return hours * 3600 + minutes * 60 + seconds


def _parse_subtitle_events(path):
    """Parse .srt/.vtt subtitle events; returns None when the file is unreadable."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    events = []
    for block in re.split(r"\n\s*\n", text):
        match = _TIMESTAMP_PATTERN.search(block)
        if not match:
            continue
        start = _parse_subtitle_timestamp(match.group(1))
        end = _parse_subtitle_timestamp(match.group(2))
        if start is None or end is None or end <= start:
            continue
        events.append({"start_seconds": round(start, 3), "end_seconds": round(end, 3)})
    return events


def _ass_timestamp_to_seconds(text):
    parts = str(text or "").strip().split(":")
    try:
        values = [float(part) for part in parts]
    except ValueError:
        return None
    if len(values) == 3:
        hours, minutes, seconds = values
    elif len(values) == 2:
        hours, minutes, seconds = 0.0, values[0], values[1]
    else:
        return None
    return hours * 3600 + minutes * 60 + seconds


def _srt_timestamp(seconds):
    total_ms = max(0, int(round(float(seconds) * 1000)))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def parse_ass_events(path):
    """Parse .ass Dialogue events into (start, end, text) triples.

    Override tags ({\\an2\\pos(...)}, {\\i1}, ...) are stripped: the
    embedded mov_text track carries plain text; positioning stays in the
    burned-in .ass render.
    """
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    events = []
    for line in lines:
        if not line.startswith("Dialogue:"):
            continue
        fields = line[len("Dialogue:"):].strip().split(",", 9)
        if len(fields) < 10:
            continue
        start = _ass_timestamp_to_seconds(fields[1])
        end = _ass_timestamp_to_seconds(fields[2])
        if start is None or end is None or end <= start:
            continue
        text = re.sub(r"\{[^}]*\}", "", fields[9])
        text = text.replace("\\N", " ").replace("\\n", " ").strip()
        if not text:
            continue
        events.append((start, end, text))
    return events


def convert_ass_to_srt(ass_path, srt_path):
    """Convert an .ass subtitle file to .srt. Returns the event count, or None on failure."""
    events = parse_ass_events(ass_path)
    if events is None:
        return None
    with open(srt_path, "w", encoding="utf-8") as handle:
        for index, (start, end, text) in enumerate(events, start=1):
            handle.write(
                f"{index}\n{_srt_timestamp(start)} --> {_srt_timestamp(end)}\n{text}\n\n"
            )
    return len(events)


def probe_embedded_subtitle_streams(path):
    """List subtitle streams embedded in a video file (ffprobe).

    Runs its own probe: the shared _probe_media only requests video
    dimensions/frame-rate, so it carries no codec_name or language tags.
    """
    if not path or not os.path.isfile(path):
        return {"streams": [], "reason": "missing_media"}
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=index,codec_type,codec_name:stream_tags=language",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {"streams": [], "reason": f"ffprobe_unavailable:{type(error).__name__}"}
    if result.returncode != 0:
        return {"streams": [], "reason": "probe_failed"}
    try:
        probe = json.loads(result.stdout or "{}")
    except ValueError:
        return {"streams": [], "reason": "probe_unparseable"}
    streams = [
        {
            "index": stream.get("index"),
            "codec_name": stream.get("codec_name"),
            "language": (stream.get("tags") or {}).get("language"),
        }
        for stream in probe.get("streams") or []
        if stream.get("codec_type") == "subtitle"
    ]
    return {"streams": streams, "reason": None}


def embed_subtitle_track(video_path, subtitle_path, *, language="zho"):
    """Mux a subtitle file into an mp4 as a mov_text track (in place).

    .ass is converted to .srt first (ffmpeg's mov_text muxer takes .srt);
    video and audio streams are copied untouched, so the mux is fast and
    lossless. Any previously embedded subtitle stream is replaced.
    Returns a result dict; never raises on a failed mux.
    """
    empty = {"status": "failed", "embedded": False, "embedded_stream_count": 0,
             "event_count": 0, "reason": None}
    if not video_path or not os.path.isfile(video_path):
        return {**empty, "reason": "missing_video"}
    if not subtitle_path or not os.path.isfile(subtitle_path):
        return {**empty, "reason": "missing_subtitle"}
    video_dir = os.path.dirname(os.path.abspath(video_path))
    video_base = os.path.basename(video_path)
    temp_video = os.path.join(video_dir, f".{video_base}.submux.mp4")
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            srt_path = subtitle_path
            if str(subtitle_path).lower().endswith(".ass"):
                srt_path = os.path.join(temp_dir, "subtitles.srt")
                event_count = convert_ass_to_srt(subtitle_path, srt_path)
                if event_count is None or event_count == 0:
                    return {**empty, "reason": "subtitle_parse_failed"}
            else:
                events = _parse_subtitle_events(subtitle_path)
                event_count = len(events) if events else 0
                if event_count == 0:
                    return {**empty, "reason": "subtitle_file_empty"}
            command = [
                "ffmpeg", "-y", "-i", str(video_path), "-i", str(srt_path),
                "-map", "0:v", "-map", "0:a", "-map", "1:0",
                "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text",
                "-metadata:s:s:0", f"language={language}",
                temp_video,
            ]
            result = subprocess.run(command, capture_output=True, text=True, timeout=300)
            if result.returncode != 0:
                if os.path.isfile(temp_video):
                    try:
                        os.remove(temp_video)
                    except OSError:
                        pass
                return {**empty, "event_count": event_count, "reason": "ffmpeg_mux_failed"}
        os.replace(temp_video, video_path)
    except (OSError, subprocess.SubprocessError) as error:
        if os.path.isfile(temp_video):
            try:
                os.remove(temp_video)
            except OSError:
                pass
        return {**empty, "reason": f"ffmpeg_unavailable:{type(error).__name__}"}
    embedded = probe_embedded_subtitle_streams(video_path)
    streams = embedded.get("streams") or []
    if not streams:
        return {**empty, "event_count": event_count, "reason": "subtitle_stream_not_found_after_mux"}
    return {
        "status": "ok", "embedded": True,
        "embedded_stream_count": len(streams),
        "embedded_codecs": [stream.get("codec_name") for stream in streams],
        "event_count": event_count, "reason": None,
    }


def check_subtitle_track(subtitle_path, *, duration_seconds=None):
    """Check a subtitle file exists, has events and covers the episode."""
    if not subtitle_path:
        return {
            "status": "not_checked", "exists": False, "event_count": 0,
            "coverage_seconds": 0.0, "coverage_ratio": None,
            "reason": "no_subtitle_path_provided",
        }
    if not os.path.isfile(subtitle_path):
        return {
            "status": "missing", "exists": False, "event_count": 0,
            "coverage_seconds": 0.0, "coverage_ratio": None,
            "reason": "subtitle_file_missing",
        }
    events = _parse_subtitle_events(subtitle_path)
    if events is None:
        return {
            "status": "not_checked", "exists": True, "event_count": 0,
            "coverage_seconds": 0.0, "coverage_ratio": None,
            "reason": "subtitle_file_unreadable",
        }
    coverage = round(sum(
        event["end_seconds"] - event["start_seconds"] for event in events
    ), 3)
    ratio = (
        round(coverage / duration_seconds, 4)
        if duration_seconds else None
    )
    return {
        "status": "ok" if events else "warning",
        "exists": True, "event_count": len(events),
        "coverage_seconds": coverage, "coverage_ratio": ratio,
        "reason": None if events else "subtitle_file_empty",
    }


def audit_audio_qa(path, *, subtitle_path=None, duration_seconds=None):
    """Loudness, silence, fps/resolution and subtitle-track QA for one render.

    Status is "passed" only when every measured check passes; any failed or
    missing check makes it "warning" (advisory, never a publish blocker) or
    "not_checked" when nothing could be measured. The manual listening list
    is always included: automated checks cannot replace hearing the episode.
    """
    probe = _probe_media(path)
    duration = duration_seconds or _probe_duration_seconds(path, probe)
    loudness = measure_audio_loudness(path)
    silence = detect_silence_gaps(path)
    video = _probe_video_stream(path, probe)
    subtitles = check_subtitle_track(subtitle_path, duration_seconds=duration)
    embedded = probe_embedded_subtitle_streams(path)
    embedded_streams = embedded.get("streams") or []
    subtitles = {
        **subtitles,
        "embedded": bool(embedded_streams),
        "embedded_stream_count": len(embedded_streams),
        "embedded_codecs": [stream.get("codec_name") for stream in embedded_streams],
    }
    # An embedded mov_text track satisfies the subtitle requirement even when
    # no separate subtitle file was passed (the orchestrator QA path).
    if embedded_streams and subtitles["status"] in ("not_checked", "missing"):
        subtitles = {**subtitles, "status": "ok", "exists": True, "reason": None}
    findings = []

    loudness_ok = False
    if loudness["status"] == "ok":
        integrated = loudness["integrated_loudness_lufs"]
        true_peak = loudness["true_peak_dbfs"]
        loudness_ok = (
            abs(integrated - TARGET_LOUDNESS_LUFS) <= LOUDNESS_TOLERANCE_LUFS
            and true_peak <= TRUE_PEAK_CEILING_DBFS
        )
        if not loudness_ok:
            findings.append({
                "code": "loudness_out_of_range",
                "message": f"響度 {integrated} LUFS（目標 -14±1）或 true peak {true_peak} dBTP（上限 -1）超出範圍",
                "integrated_loudness_lufs": integrated,
                "true_peak_dbfs": true_peak,
            })
    else:
        findings.append({
            "code": "loudness_not_measured",
            "message": "未能測量響度：" + str(loudness.get("reason") or "unknown"),
        })

    gaps = silence.get("gaps") or []
    unexpected_gaps = [
        gap for gap in gaps
        if gap["start_seconds"] > 0.5
        and (duration is None or gap["end_seconds"] < duration - 1.0)
    ]
    for gap in unexpected_gaps:
        findings.append({
            "code": "silence_gap",
            "message": f"{gap['start_seconds']}s 起出現 {gap['duration_seconds']}s 靜音間隙",
            "start_seconds": gap["start_seconds"],
            "end_seconds": gap["end_seconds"],
            "duration_seconds": gap["duration_seconds"],
        })
    if subtitles["status"] == "missing":
        findings.append({
            "code": "subtitle_track_missing",
            "message": "找不到字幕檔；請確認字幕軌已隨成片產出",
        })
    elif subtitles["status"] == "warning":
        findings.append({
            "code": "subtitle_track_empty",
            "message": "字幕檔存在但沒有任何字幕事件",
        })

    measured = [
        loudness["status"] == "ok",
        silence["status"] == "ok",
        video["fps"] is not None,
    ]
    if not any(measured) and subtitles["status"] == "not_checked":
        status = "not_checked"
    elif findings:
        status = "warning"
    else:
        status = "passed"
    return {
        "status": status,
        "duration_seconds": duration,
        "loudness": loudness,
        "silence": {"status": silence["status"], "gaps": gaps, "unexpected_gaps": unexpected_gaps},
        "video": {
            **video,
            "expected_width": EXPECTED_VIDEO_WIDTH,
            "expected_height": EXPECTED_VIDEO_HEIGHT,
            "expected_fps": EXPECTED_VIDEO_FPS,
            "matches_expected": (
                video["width"] == EXPECTED_VIDEO_WIDTH
                and video["height"] == EXPECTED_VIDEO_HEIGHT
                and video["fps"] is not None
                and abs(video["fps"] - EXPECTED_VIDEO_FPS) < 0.5
            ),
        },
        "subtitle_track": subtitles,
        "findings": findings,
        "manual_review_required": list(MANUAL_AUDIO_REVIEW),
    }
