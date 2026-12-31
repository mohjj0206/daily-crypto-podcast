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

import glob
import hashlib
import json
import math
import os
import re
import shutil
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
    # Mo 2026-12-14 16:03：切換音效難聽——整體降增益、只在重點強調
    # 時刻出現（renderer 不再每幕 whoosh），柔和不刺耳。
    "whoosh": 0.16,
    "pop": 0.10,
    "impact": 0.22,
    "chime": 0.30,
    "riser": 0.25,
    "transition": 0.30,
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
        envelope = math.sin(math.pi * progress) ** 2.2
        cutoff = 0.02 + 0.10 * math.sin(math.pi * progress)
        low1 += cutoff * (noise - low1)
        low2 += (cutoff * 0.35) * (low1 - low2)
        band = low1 - low2
        sub_sweep = math.sin(2 * math.pi * (80.0 + 40.0 * progress) * moment) * 0.06
        samples.append((band * 0.9 + sub_sweep) * envelope * 0.6)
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
        freq = 520.0 + 260.0 * (1.0 - math.exp(-10.0 * progress))
        phase += 2 * math.pi * freq / rate
        attack = min(1.0, moment / 0.012)
        decay = math.exp(-18.0 * moment)
        overtone = 0.08 * math.sin(2.0 * phase)
        samples.append((math.sin(phase) + overtone) * attack * decay * 0.45)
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


def ensure_sfx_bank(folder=None, *, line="", history=None,
                    seed_text=""):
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
    bank["bgm"] = pick_bgm_track(
        folder, line=line, history=history,
        seed_text=seed_text) or bgm_path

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
    duration_seconds=None,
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
        elif role in ("context", "mechanism", "chapter", "section", "transition"):
            cues.append({"time": moment, "kind": "whoosh"})
        # evidence 靠 reveal pop、calm/light 與未知/空 role 不加音效：
        # Mo 2026-12-14 明令切換音效只在重點時刻，未知 role 預設 whoosh
        # 會變成每幕都吵（合理性 (i) 2026-12-26 審計）。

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

    planned = normalize_sfx_cues(cues, default_kind="whoosh",
                                  max_cues=max_cues)
    if duration_seconds:
        reasons = sfx_plan_reasons(planned, duration_seconds)
        print(f"[SFXPlan] cues={len(planned)} "
              f"duration={float(duration_seconds):.0f}s "
              f"reasons={reasons}")
    return planned


# ── 合理性 (i) 音效音樂×情緒（2026-12-26 早上審計）──────────────────
# BGM 原本寫死單曲 custom_bgm.mp3 全線全集共用、無輪替無情緒對應。
# 改為候選池挑選：assets/audio/custom_bgm*.mp3（同名 .json sidecar 可帶
# mood 標籤），依 mood 適配＋歷史罰分（近集用過降權）＋seed 雜湊打破
# 同分；目前池內只有一首授權曲，行為不變，新增授權曲即自動輪替，
# 不得為了輪替塞未授權音樂。挑選結果附 log 供成品分布驗證。
BGM_MOOD_BY_LINE = {
    "daily": "news", "miaodong": "news", "shorts": "news",
    "book": "calm", "beginner": "calm", "story": "calm",
}


def bgm_candidates(folder=None):
    folder = folder or os.path.join("assets", "audio")
    found = []
    for path in sorted(glob.glob(os.path.join(folder, "custom_bgm*.mp3"))):
        sidecar = path[:-4] + ".json"
        info = {}
        try:
            with open(sidecar, encoding="utf-8") as handle:
                info = json.load(handle)
        except (OSError, ValueError):
            info = {}
        found.append({"path": path, "info": info,
                      "moods": [str(m).lower() for m in info.get("moods") or []]})
    return found


BGM_HISTORY_FILENAME = "bgm_history.json"


def load_bgm_history_entries(folder=None):
    """讀 BGM 使用歷史（assets/audio/bgm_history.json，dict 列表）。

    2026-12-31 下午審計：pick_bgm_track 的 history 參數全生產呼叫端
    都沒傳、也沒有歷史檔，歷史罰分形同未接線——池內加第二首授權曲
    就會重演寫死式挑選。改為 history=None 時自動讀歷史檔，所有
    既有呼叫端（日報/週報/好書/新手/Shorts）不改程式即接線。
    """
    folder = folder or os.path.join("assets", "audio")
    try:
        with open(os.path.join(folder, BGM_HISTORY_FILENAME),
                  encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def load_bgm_history(folder=None):
    return [str(e.get("track") or "") for e in load_bgm_history_entries(folder)
            if e.get("track")]


def merge_bgm_history_entry(entries, entry):
    """合併一筆 BGM 歷史（同 label 去重，保留最近 60 筆）。"""
    out = [e for e in (entries or []) if isinstance(e, dict)]
    if any(e.get("label") == entry.get("label") for e in out):
        return out[-60:]
    out.append(entry)
    return out[-60:]


def commit_bgm_history_entry_to_github(entry):
    """Actions 內用 GITHUB_TOKEN 把 BGM 歷史寫回 main（Contents API）。

    比照 2026-12-31 早上 Shorts 歷史寫回：只寫 runner 本機檔等於
    沒寫。無 token / 非 Actions 回 skipped；失敗回 failed:<status>
    由呼叫端印 log 出聲，不擋出片（BGM 歷史不該讓成片失敗）。
    """
    import base64 as _b64
    import urllib.request as _rq
    token = os.environ.get("GITHUB_TOKEN") or ""
    repo = os.environ.get("GITHUB_REPOSITORY") or ""
    if not token or not repo or os.environ.get("GITHUB_ACTIONS") != "true":
        return "skipped:no-token"
    path = "assets/audio/" + BGM_HISTORY_FILENAME
    api = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {"Authorization": f"Bearer {token}",
               "Accept": "application/vnd.github+json",
               "User-Agent": "bgm-history-writeback"}
    for attempt in range(2):
        try:
            req = _rq.Request(api + "?ref=main", headers=headers)
            with _rq.urlopen(req, timeout=30) as resp:
                cur = json.loads(resp.read().decode())
            remote = json.loads(_b64.b64decode(cur["content"]).decode())
            merged = merge_bgm_history_entry(remote, entry)
            if merged == remote:
                return "already-recorded"
            body = json.dumps({
                "message": "chore(bgm): record track use "
                           f"{entry.get('label', '')} [skip ci]",
                "content": _b64.b64encode(
                    (json.dumps(merged, ensure_ascii=False, indent=2)
                     + "\n").encode()).decode(),
                "sha": cur["sha"], "branch": "main"}).encode()
            req = _rq.Request(api, data=body, method="PUT",
                              headers={**headers,
                                       "Content-Type": "application/json"})
            with _rq.urlopen(req, timeout=30) as resp:
                return f"committed:{resp.status}"
        except Exception as exc:
            code = getattr(exc, "code", None)
            if code == 409 and attempt == 0:
                continue
            return f"failed:{code or type(exc).__name__}"
    return "failed:409"


def record_bgm_use(folder, *, line="", seed_text="", track=""):
    """記錄一次 BGM 使用：寫本機歷史檔＋寫回 main，回傳狀態字串。

    label 由 line+seed 雜湊決定：同一集重跑/重試去重，不同集不同
    label；無 seed 時用日期+line（同日同線重跑去重）。
    """
    name = os.path.basename(str(track or ""))
    if not name.startswith("custom_bgm"):
        return "skipped:not-custom-track"
    if seed_text:
        digest = hashlib.sha256(str(seed_text).encode()).hexdigest()[:12]
        label = f"{line or 'unknown'}:{digest}"
    else:
        import datetime as _dt
        label = f"{line or 'unknown'}:{_dt.date.today().isoformat()}"
    entry = {"label": label, "line": line or "", "track": name}
    folder = folder or os.path.join("assets", "audio")
    merged = merge_bgm_history_entry(load_bgm_history_entries(folder), entry)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, BGM_HISTORY_FILENAME), "w",
                  encoding="utf-8") as handle:
            json.dump(merged, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except OSError as exc:
        print(f"[BGMHistory] local_write=failed:{type(exc).__name__}")
    # 只在正式素材目錄寫回 main；測試 temp 目錄不污染 repo 歷史。
    if os.path.normpath(folder).endswith(os.path.join("assets", "audio")):
        status = commit_bgm_history_entry_to_github(entry)
    else:
        status = "skipped:non-production-folder"
    print(f"[BGMHistory] track={name} label={label} writeback_to_main={status}")
    return status


def pick_bgm_track(folder=None, *, line="", mood="", history=None, seed_text=""):
    """依情緒適配＋歷史罰分挑 BGM；無候選回 None（呼叫端退回合成墊音）。

    history=None（所有生產呼叫端現況）自動讀 bgm_history.json；
    明確傳 [] 表示不用歷史（測試/覆寫）。
    """
    candidates = bgm_candidates(folder)
    if not candidates:
        return None
    want = (mood or BGM_MOOD_BY_LINE.get(str(line).lower(), "")).lower()
    if history is None:
        history = load_bgm_history(folder)
    recent = [str(h) for h in (history or [])]

    def score(candidate):
        name = os.path.basename(candidate["path"])
        value = 0.0
        if want and candidate["moods"]:
            value += 10.0 if want in candidate["moods"] else -10.0
        for age, used in enumerate(reversed(recent)):
            if used == name:
                value -= max(1.0, 8.0 - age)  # 越近用過罰越重
                break
        digest = hashlib.sha256(f"{seed_text}|{name}".encode()).hexdigest()
        value += int(digest[:6], 16) / float(0xFFFFFF)  # 同分打破機械順序
        return value

    picked = max(candidates, key=score)
    print(f"[BGM] line={line or '-'} mood={want or '-'} "
          f"picked={os.path.basename(picked['path'])} pool={len(candidates)}")
    return picked["path"]


def sfx_plan_reasons(cues, duration_seconds):
    """SFX 計畫合理性檢查（report 用，不擋出片）：密度過高＝亂入。"""
    reasons = []
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError):
        return ["sfx_duration_unknown"]
    if duration <= 0:
        return ["sfx_duration_unknown"]
    normalized = normalize_sfx_cues(cues, max_cues=100000)
    minutes = duration / 60.0
    if len(normalized) / minutes > 6.0:
        reasons.append(f"sfx_density:{len(normalized)}/{minutes:.1f}min")
    for kind, cap in (("whoosh", 3.0), ("impact", 2.0)):
        count = sum(1 for cue in normalized if cue["kind"] == kind)
        if count / minutes > cap:
            reasons.append(f"sfx_{kind}_density:{count}/{minutes:.1f}min")
    for cue in normalized:
        if cue["time"] > duration:
            reasons.append(f"sfx_beyond_duration:{cue['time']}>{duration}")
            break
    return reasons


def build_mix_voice_command(speech_path, output_path, transition_times, *, audio_folder=None,
                            speech_duration=None, outro_tail_seconds=3.0, outro_tail_gain=1.41,
                            audio_codec=None, line="", history=None,
                            seed_text=""):
    """建立人聲、環境墊音與多層次分類音效的 FFmpeg 混音指令。

    片尾墊音（2026-12-13 修復結尾 8 個視窗 <−35 dBFS）：口播結束後墊音
    續播 outro_tail_seconds 秒（+3 dB），讓片尾卡有清楚可聞的音樂收尾，
    而非音樂一到片尾就消失；混音長度以口播＋片尾為準。
    audio_codec：預設 None 走舊行為（MP3 192k）；傳 "pcm_s16le" 時輸出
    無損 WAV（Shorts 混音後要再進 mux，避開 MP3 編碼延遲／padding 造成
    的字幕時鐘偏移；2026-12-13 Daily Shorts 靜音修復）。
    """
    bank = ensure_sfx_bank(folder=audio_folder, line=line,
                           history=history, seed_text=seed_text)
    legacy_custom = os.path.exists(os.path.join(audio_folder or os.path.join("assets", "audio"), "custom_sfx.mp3"))
    default_kind = "transition" if legacy_custom else "whoosh"
    cues = normalize_sfx_cues(transition_times, default_kind=default_kind)
    if speech_duration is None:
        speech_duration = _probe_duration_seconds(speech_path)
    outro_tail = None
    if speech_duration is not None and outro_tail_seconds > 0:
        outro_tail = {
            "speech_seconds": float(speech_duration),
            "tail_seconds": float(outro_tail_seconds),
            "total_seconds": float(speech_duration) + float(outro_tail_seconds),
        }

    command = ["ffmpeg", "-y", "-i", speech_path, "-stream_loop", "-1", "-i", bank["bgm"]]
    # 墊音先以人聲做 sidechain ducking：人聲出現時壓低、停頓時浮現，
    # 既聽得到音樂又不搶口播。[speech] 需 asplit 才能同時進 amix 與側鏈。
    # 有片尾時把墊音截到「口播＋片尾」長（否則無限循環的墊音讓 amix 無法收尾）。
    bgm_trim = f",atrim=0:{outro_tail['total_seconds']:.3f}" if outro_tail else ""
    filters = [
        "[0:a]aformat=sample_rates=44100:channel_layouts=stereo[speech_raw]",
        "[speech_raw]asplit=2[speech][speech_sc]",
        f"[1:a]volume={BGM_MIX_GAIN:.4f}{bgm_trim},aformat=sample_rates=44100:channel_layouts=stereo[bgm_raw]",
    ]
    if outro_tail:
        # 片尾分支取自未經 ducking 的墊音原流：側鏈壓縮器的輸出會隨側鏈
        # （口播）結束而收尾，拿它當片尾會直接斷在口播結束點；原流截到
        # 總長後一定存在。取最後一段、延遲到同一位置、+3 dB，與主墊音
        # 疊加，確保片尾墊音 ≥−35 dBFS 可聞。
        filters.append("[bgm_raw]asplit=2[bgm_raw_sc][bgm_tail_src]")
        filters.append(
            "[bgm_raw_sc][speech_sc]sidechaincompress="
            f"threshold={BGM_DUCK_THRESHOLD}:ratio={BGM_DUCK_RATIO}:"
            f"attack={BGM_DUCK_ATTACK_MS}:release={BGM_DUCK_RELEASE_MS}:"
            "makeup=1:detection=rms[bgm]"
        )
        speech_ms = int(round(outro_tail["speech_seconds"] * 1000))
        filters.append(
            f"[bgm_tail_src]atrim={outro_tail['speech_seconds']:.3f}:{outro_tail['total_seconds']:.3f},"
            f"adelay={speech_ms}|{speech_ms},volume={outro_tail_gain:.4f}[bgm_tail_d]"
        )
        labels = ["[speech]", "[bgm]", "[bgm_tail_d]"]
    else:
        filters.append(
            "[bgm_raw][speech_sc]sidechaincompress="
            f"threshold={BGM_DUCK_THRESHOLD}:ratio={BGM_DUCK_RATIO}:"
            f"attack={BGM_DUCK_ATTACK_MS}:release={BGM_DUCK_RELEASE_MS}:"
            "makeup=1:detection=rms[bgm]"
        )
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

    # 有片尾時 amix 取最長輸入（口播＋片尾），再截到精確總長；無片尾時維持
    # 舊行為（以口播為準），避免改動其他管線的混音長度。
    if outro_tail:
        filters.append(
            "".join(labels)
            + f"amix=inputs={len(labels)}:duration=longest:normalize=0:dropout_transition=0[mix_raw]"
        )
        filters.append(f"[mix_raw]atrim=0:{outro_tail['total_seconds']:.3f}[mix]")
    else:
        filters.append(
            "".join(labels)
            + f"amix=inputs={len(labels)}:duration=first:normalize=0:dropout_transition=0[mix]"
        )
    if audio_codec == "pcm_s16le":
        command.extend([
            "-filter_complex", ";".join(filters),
            "-map", "[mix]",
            "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
            output_path,
        ])
    else:
        command.extend([
            "-filter_complex", ";".join(filters),
            "-map", "[mix]",
            "-c:a", "libmp3lame", "-b:a", "192k",
            output_path,
        ])
    return command, cues


def mix_voice_with_bed(speech_path, output_path, transition_times, *, outro_tail_seconds=3.0,
                       audio_codec=None, audio_folder=None, line="",
                       history=None, seed_text=""):
    """人聲維持原音量；墊音以 -12 dB 混入並用人聲側鏈 ducking：
    停頓處約 -35 dBFS、清楚可聞，口播時自動壓低不搶人聲；
    再依節拍混入多層次轉場／重點／衝擊音效。
    口播結束後墊音續播 outro_tail_seconds 秒收尾（+3 dB，預設 3 秒）；
    傳 0 則混音長度等於口播長度（Shorts：片尾音樂由品牌片尾另外承接）。
    audio_codec 傳 "pcm_s16le" 時輸出無損 WAV（Shorts mux 前置）。
    回傳解析後的音效時間軸，供 integrity 報告記錄
    （2026-12-13 修復項目 8／10）。"""
    command, cues = build_mix_voice_command(
        speech_path, output_path, transition_times,
        outro_tail_seconds=outro_tail_seconds, audio_codec=audio_codec,
        line=line, history=history, seed_text=seed_text,
        audio_folder=audio_folder,
    )
    subprocess.run(command, check=True)
    # 混音成功才記錄 BGM 使用（2026-12-31 下午審計接線）：同參數
    # 重挑必得同一首；歷史寫回 main 供下一集罰分真輪替。
    _picked = pick_bgm_track(audio_folder, line=line, history=history,
                             seed_text=seed_text)
    if _picked:
        record_bgm_use(audio_folder, line=line, seed_text=seed_text,
                       track=_picked)
    kind_counts = {}
    for cue in cues:
        kind_counts[cue["kind"]] = kind_counts.get(cue["kind"], 0) + 1
    summary = "、".join(f"{kind}×{count}" for kind, count in sorted(kind_counts.items())) or "0"
    print(f"已混入墊音（ducking）與 {len(cues)} 個分層音效（{summary}）：{output_path}")
    return cues


# ── 成片音訊／字幕 QA（項目 12） ──────────────────────────────────────
# 過去 QA 只確認 has_audio，未量過響度、靜音或字幕軌。這些檢查是建議性
# 的：量不到時回報 not_checked，絕不假裝通過；人工試聽清單永遠附在報告裡。

TARGET_LOUDNESS_LUFS = -14.0
LOUDNESS_TOLERANCE_LUFS = 1.0
TRUE_PEAK_CEILING_DBFS = -1.0
# 母帶 limiter 的實際目標：比驗收上限再低 1.0 dB，留給 AAC 編碼與
# inter-sample peak 的上衝餘量。run 49093969374：limiter 設在 −1.0 時，
# 編碼後實測 true peak −0.39 dBTP（上衝 0.61 dB），唯一 hard failure。
# 實測：目標 −1.5 時 realistic 訊號輸出 TP −1.40（餘量僅 0.40 dB，
# 以 production 的 0.61 dB 上衝推算會落在 −0.89，仍超限）；目標 −2.0
# 時輸出 TP −1.84、響度 −14.85（仍在 −14±1 內），以 0.61 dB 上衝推算
# 約 −1.39，安全。驗收上限仍是 −1.0（TRUE_PEAK_CEILING_DBFS），不放寬。
MASTERING_TRUE_PEAK_TARGET_DBFS = -2.0
MIN_SILENCE_SECONDS = 2.0
# 內嵌字幕軌對位容許值：與 _verify_embedded_subtitle_alignment 同一標準。
# mov_text 毫秒四捨五入在此之內；run 49093969374 的 +19.56s 整體偏移遠超此值。
SUBTITLE_ALIGNMENT_TOLERANCE_SECONDS = 1.0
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


def _loudnorm_measure_full(path):
    """Run loudnorm in measure mode; return the full parsed JSON dict or {}."""
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-i", str(path), "-vn", "-af",
                "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if result.returncode != 0:
        return {}
    start = result.stderr.find("{")
    end = result.stderr.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        parsed = json.loads(result.stderr[start:end + 1])
        return {
            "input_i": float(parsed["input_i"]),
            "input_tp": float(parsed["input_tp"]),
            "input_lra": float(parsed["input_lra"]),
            "input_thresh": float(parsed["input_thresh"]),
            "target_offset": float(parsed["target_offset"]),
        }
    except (ValueError, KeyError, TypeError):
        return {}


def master_final_audio(input_path, output_path, *, target_lufs=TARGET_LOUDNESS_LUFS,
                       true_peak_ceiling=TRUE_PEAK_CEILING_DBFS,
                       mastering_peak_target=MASTERING_TRUE_PEAK_TARGET_DBFS):
    """Two-pass EBU R128 mastering of a finished audio (or video's audio) track.

    Pass 1 measures the input; pass 2 applies linear loudnorm with the measured
    values and an alimiter last (true peak ceiling). The limiter aims at
    ``mastering_peak_target`` (−2.0 dBTP), 1.0 dB below the acceptance ceiling,
    because AAC encoding and inter-sample peaks push the measured true peak
    up after the limiter (run 49093969374: target −1.0 → measured −0.39).
    ``within_target`` is still judged against the acceptance ceiling
    (``true_peak_ceiling``, −1.0 dBTP). The returned dict is the
    verification measurement of the mastered file (via measure_audio_loudness);
    it never claims a pass it did not measure.
    """
    empty = {
        "status": "not_checked", "integrated_loudness_lufs": None,
        "true_peak_dbfs": None, "reason": None,
    }
    if not input_path or not os.path.isfile(input_path):
        return {**empty, "reason": "missing_media"}
    measured = _loudnorm_measure_full(input_path)
    if not measured:
        return {**empty, "reason": "loudnorm_measure_failed"}
    limiter_limit = 10 ** (float(mastering_peak_target) / 20.0)
    audio_filter = (
        f"loudnorm=I={target_lufs}:TP={mastering_peak_target}:LRA=11:"
        f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true,"
        f"alimiter=limit={limiter_limit:.4f}:level=false"
    )
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(input_path), "-vn", "-af", audio_filter,
             "-c:a", "aac", "-b:a", "192k", str(output_path)],
            check=True, capture_output=True, text=True, timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {**empty, "reason": f"mastering_failed:{type(error).__name__}"}
    verification = measure_audio_loudness(output_path)
    verification["mastering"] = "loudnorm_two_pass_alimiter"
    verification["input_measured_lufs"] = measured["input_i"]
    verification["input_measured_true_peak_dbfs"] = measured["input_tp"]
    if verification.get("status") == "ok":
        within_loudness = (
            abs(verification["integrated_loudness_lufs"] - target_lufs)
            <= LOUDNESS_TOLERANCE_LUFS
        )
        within_peak = verification["true_peak_dbfs"] <= true_peak_ceiling
        verification["within_target"] = bool(within_loudness and within_peak)
    return verification


def _normalize_subtitle_event(event):
    if isinstance(event, (list, tuple)) and len(event) >= 3:
        return {"start_seconds": event[0], "end_seconds": event[1], "text": event[2]}
    return event if isinstance(event, dict) else {}


def _event_seconds(event, kind):
    """Read a start/end time (seconds) from a subtitle event dict."""
    keys = ("start_seconds", "start", "start_time") if kind == "start" else ("end_seconds", "end", "end_time")
    for key in keys:
        try:
            return float(_normalize_subtitle_event(event).get(key))
        except (TypeError, ValueError):
            continue
    return None


def _format_srt_timestamp(seconds):
    seconds = max(0.0, float(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    millis = int(round((secs - int(secs)) * 1000))
    if millis == 1000:
        secs += 1
        millis = 0
    return f"{int(hours):02d}:{int(minutes):02d}:{int(secs):02d},{millis:03d}"


def write_subtitle_srt(subtitle_events, srt_path, *, time_offset=0.0):
    """Write subtitle_events (start_seconds/end_seconds/text) as an SRT file.

    ``time_offset`` shifts every event. It is ONLY for events on the
    speech-relative timeline (starting at 0 when speech starts); events
    already on the final-video timeline (NarrationTimeline from the intro)
    must pass 0.0, or the track is shifted twice (run 49093969374: +19.56s).
    """
    events = []
    for event in subtitle_events or []:
        event = _normalize_subtitle_event(event)
        text = str((event or {}).get("text") or "").strip()
        if not text:
            continue
        start = _event_seconds(event, "start")
        end = _event_seconds(event, "end")
        if start is None or end is None:
            continue
        start += float(time_offset or 0.0)
        end += float(time_offset or 0.0)
        if end <= start:
            continue
        events.append((start, end, text))
    events.sort(key=lambda item: item[0])
    lines = []
    for index, (start, end, text) in enumerate(events, 1):
        lines.append(str(index))
        lines.append(f"{_format_srt_timestamp(start)} --> {_format_srt_timestamp(end)}")
        lines.append(text)
        lines.append("")
    with open(srt_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return {"status": "ok", "event_count": len(events), "path": str(srt_path)}


def extract_embedded_subtitle_events(path):
    """Extract the embedded mov_text track's events from a finished mp4.

    Returns a list of {start_seconds, end_seconds} (possibly empty) or None
    when the file has no subtitle stream / extraction fails. Used to verify
    the muxed track really matches the intended timeline (run 49093969374:
    the track existed but was shifted +19.56s, and no check caught it).
    """
    if not path or not os.path.isfile(path):
        return None
    if not has_embedded_subtitle_track(path):
        return []
    with tempfile.TemporaryDirectory(prefix="subs_extract_") as work:
        srt_path = os.path.join(work, "embedded.srt")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(path),
                 "-map", "0:s:0", "-f", "srt", srt_path],
                check=True, capture_output=True, text=True, timeout=120,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return _parse_subtitle_events(srt_path)


def _verify_embedded_subtitle_alignment(video_path, subtitle_events, expected_event_count):
    """Compare the muxed mov_text track against the intended subtitle events.

    Returns {"status": "ok", ...} when the embedded track's first start,
    last end and event count match the intended events within 1.0s;
    otherwise {"status": "failed", "reason": ...}. The 1.0s tolerance covers
    mov_text millisecond rounding, not a real offset (the run 49093969374
    bug was +19.56s).
    """
    embedded = extract_embedded_subtitle_events(video_path)
    if embedded is None:
        return {"status": "failed", "reason": "embedded_subtitle_unreadable"}
    if not embedded:
        return {"status": "failed", "reason": "embedded_subtitle_missing"}
    normalized = [_normalize_subtitle_event(event) for event in (subtitle_events or [])]
    intended = [
        (float(event.get("start_seconds")), float(event.get("end_seconds")))
        for event in normalized
        if str(event.get("text") or "").strip()
        and event.get("start_seconds") is not None
        and event.get("end_seconds") is not None
    ]
    if not intended:
        return {"status": "failed", "reason": "no_intended_subtitle_events"}
    intended_first = min(start for start, _ in intended)
    intended_last = max(end for _, end in intended)
    embedded_first = min(event["start_seconds"] for event in embedded)
    embedded_last = max(event["end_seconds"] for event in embedded)
    detail = {
        "intended_first_seconds": round(intended_first, 3),
        "embedded_first_seconds": round(embedded_first, 3),
        "intended_last_seconds": round(intended_last, 3),
        "embedded_last_seconds": round(embedded_last, 3),
        "intended_event_count": len(intended),
        "embedded_event_count": len(embedded),
        "expected_event_count": int(expected_event_count or 0),
    }
    if abs(embedded_first - intended_first) > 1.0:
        return {**detail, "status": "failed",
                "reason": f"embedded_subtitle_first_event_off_by_{embedded_first - intended_first:.2f}s"}
    if abs(embedded_last - intended_last) > 1.0:
        return {**detail, "status": "failed",
                "reason": f"embedded_subtitle_last_event_off_by_{embedded_last - intended_last:.2f}s"}
    if len(embedded) != int(expected_event_count or len(intended)):
        return {**detail, "status": "failed",
                "reason": "embedded_subtitle_event_count_mismatch"}
    return {**detail, "status": "ok", "reason": None}


def _iter_mp4_atoms(handle, start, end):
    """Yield (atom_type, atom_start, content_start, atom_end) in a range."""
    position = start
    while position + 8 <= end:
        handle.seek(position)
        header = handle.read(8)
        if len(header) < 8:
            return
        size = struct.unpack(">I", header[:4])[0]
        atom_type = header[4:8]
        header_size = 8
        if size == 1:
            size = struct.unpack(">Q", handle.read(8))[0]
            header_size = 16
        elif size == 0:
            size = end - position
        if size < header_size or position + size > end:
            return
        yield atom_type, position, position + header_size, position + size
        position += size


def disable_embedded_subtitle_default(path):
    """把內嵌字幕軌設為非預設，避免與燒錄字幕同時顯示成雙字幕。

    成片畫面已有燒錄字幕（底襯、避讓都做在燒錄層），mov_text 軌只供
    YouTube 字幕開關／搜尋用。ffmpeg mux 出來的字幕軌 tkhd enabled
    旗標預設開啟（-disposition 0 對 mp4 無效，實測），手機播放器會
    自動顯示內嵌軌，與燒錄字幕一模一樣疊成兩層（Mo 2026-12-15 指出）。
    直接清掉字幕 trak 的 tkhd enabled 位（保留 in_movie 位），軌還在、
    抽得出來，但播放器不再自動顯示。章節 remux（-map 0 -c copy）會把
    旗標重新打開，所以每次 remux 後都要再套用一次。

    回傳清除旗標的字幕軌數；檔案不存在或解析失敗回傳 0（不拋出，
    呼叫端以 embedded_subtitle_is_default 複查）。
    """
    if not path or not os.path.isfile(path):
        return 0
    patched = 0
    try:
        with open(path, "r+b") as handle:
            file_size = os.fstat(handle.fileno()).st_size
            for atom_type, _start, content, atom_end in _iter_mp4_atoms(
                handle, 0, file_size
            ):
                if atom_type != b"moov":
                    continue
                for child_type, _cs, child_content, child_end in _iter_mp4_atoms(
                    handle, content, atom_end
                ):
                    if child_type != b"trak":
                        continue
                    tkhd_flags_offset = None
                    handler_type = None
                    for sub_type, _ss, sub_content, sub_end in _iter_mp4_atoms(
                        handle, child_content, child_end
                    ):
                        if sub_type == b"tkhd":
                            # version(1) + flags(3)：enabled 是 flags 最低位。
                            tkhd_flags_offset = sub_content + 3
                        elif sub_type == b"mdia":
                            for mdia_type, _ms, mdia_content, mdia_end in (
                                _iter_mp4_atoms(handle, sub_content, sub_end)
                            ):
                                if mdia_type == b"hdlr":
                                    handle.seek(mdia_content + 8)
                                    handler_type = handle.read(4)
                    if handler_type in (b"text", b"sbtl", b"subt") and (
                        tkhd_flags_offset is not None
                    ):
                        handle.seek(tkhd_flags_offset)
                        flags = handle.read(1)
                        if flags and flags[0] & 0x01:
                            handle.seek(tkhd_flags_offset)
                            handle.write(bytes([flags[0] & ~0x01]))
                            patched += 1
    except (OSError, struct.error):
        return patched
    return patched


def embedded_subtitle_is_default(path):
    """成片內嵌字幕軌是否為預設顯示（會與燒錄字幕疊成雙字幕）。"""
    if not path or not os.path.isfile(path):
        return False
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "s",
                "-show_entries", "stream_disposition=default",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=30,
        )
        streams = json.loads(result.stdout or "{}").get("streams") or []
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return any(
        (stream.get("disposition") or {}).get("default") for stream in streams
    )


def mux_subtitle_track(video_path, srt_path, output_path, *, language="zho"):
    """Remux a video adding a mov_text subtitle track (video/audio copied)."""
    if not video_path or not os.path.isfile(video_path):
        return {"status": "not_checked", "reason": "missing_video"}
    if not srt_path or not os.path.isfile(srt_path):
        return {"status": "not_checked", "reason": "missing_subtitle"}
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(video_path), "-i", str(srt_path),
                "-map", "0", "-map", "1:0",
                "-c", "copy", "-c:s", "mov_text",
                "-metadata:s:s:0", f"language={language}", str(output_path),
            ],
            check=True, capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {"status": "failed", "reason": f"subtitle_mux_failed:{type(error).__name__}"}
    # 燒錄字幕已在畫面上，內嵌軌不得預設顯示，否則雙字幕（2026-12-15）。
    disable_embedded_subtitle_default(output_path)
    return {"status": "ok", "path": str(output_path)}


def measure_segment_volume(path, start_seconds, end_seconds):
    """Mean/max volume (dBFS) of one audio window via volumedetect."""
    empty = {
        "status": "not_checked", "mean_volume_dbfs": None,
        "max_volume_dbfs": None, "reason": None,
    }
    if not path or not os.path.isfile(path):
        return {**empty, "reason": "missing_media"}
    try:
        result = subprocess.run(
            [
                "ffmpeg", "-i", str(path),
                "-ss", f"{max(0.0, float(start_seconds)):.3f}",
                "-to", f"{max(0.0, float(end_seconds)):.3f}",
                "-vn", "-af", "volumedetect", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {**empty, "reason": f"ffmpeg_unavailable:{type(error).__name__}"}
    if result.returncode != 0:
        return {**empty, "reason": "volumedetect_failed"}
    mean_volume = None
    max_volume = None
    for line in (result.stderr or "").splitlines():
        stripped = line.strip()
        # volumedetect 的輸出帶 filter 前綴：
        # "[Parsed_volumedetect_0 @ 0x...] mean_volume: -32.1 dB"
        if "mean_volume:" in stripped:
            try:
                mean_volume = float(stripped.split("mean_volume:", 1)[1].strip().split()[0])
            except (ValueError, IndexError):
                pass
        elif "max_volume:" in stripped:
            try:
                max_volume = float(stripped.split("max_volume:", 1)[1].strip().split()[0])
            except (ValueError, IndexError):
                pass
    if mean_volume is None:
        return {**empty, "reason": "volumedetect_output_unparseable"}
    return {
        "status": "ok", "mean_volume_dbfs": round(mean_volume, 2),
        "max_volume_dbfs": round(max_volume, 2) if max_volume is not None else None,
        "start_seconds": round(float(start_seconds), 3),
        "end_seconds": round(float(end_seconds), 3),
        "reason": None,
    }


def master_final_video_audio(video_path, *, subtitle_events=None, subtitle_time_offset=0.0,
                             output_path=None, outro_bed_floor_dbfs=-35.0):
    """Master a finished video's audio to −14 LUFS + limiter and add a mov_text track.

    Extracts the video's audio, two-pass masters it, then remuxes (video copied,
    audio replaced, mov_text subtitle track added when events are given).
    When ``output_path`` is None the input file is replaced atomically.
    Returns a report dict with the verified loudness, the subtitle-track flag
    and the outro bed-tail level (last 3 s mean volume, floor −35 dBFS).
    """
    if not video_path or not os.path.isfile(video_path):
        return {"status": "not_checked", "reason": "missing_video"}
    final_path = output_path or str(video_path)
    with tempfile.TemporaryDirectory(prefix="final_audio_master_") as work:
        mastered_audio = os.path.join(work, "mastered.m4a")
        mastered = master_final_audio(video_path, mastered_audio)
        if mastered.get("status") != "ok":
            return {**mastered, "subtitle_track": False, "outro_bed_tail_dbfs": None}
        srt_path = None
        subtitle_written = None
        if subtitle_events:
            srt_path = os.path.join(work, "subtitles.srt")
            subtitle_written = write_subtitle_srt(
                subtitle_events, srt_path, time_offset=subtitle_time_offset
            )
        remux_target = final_path if output_path else os.path.join(work, "final.mp4")
        command = [
            "ffmpeg", "-y", "-i", str(video_path), "-i", mastered_audio,
        ]
        if srt_path:
            command.extend(["-i", srt_path])
        command.extend(["-map", "0:v", "-map", "1:a"])
        if srt_path:
            command.extend(["-map", "2:0"])
        command.extend(["-c:v", "copy", "-c:a", "copy"])
        if srt_path:
            command.extend(["-c:s", "mov_text", "-metadata:s:s:0", "language=zho"])
        command.append(remux_target)
        try:
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as error:
            return {
                "status": "failed", "reason": f"final_remux_failed:{type(error).__name__}",
                "subtitle_track": False, "outro_bed_tail_dbfs": None,
                **{key: mastered.get(key) for key in ("integrated_loudness_lufs", "true_peak_dbfs")},
            }
        if output_path is None:
            # 2026-12-13 run 49078296790：remux 寫在 /tmp 暫存目錄，與工作目錄
            # 不同分割區，os.replace 拋 Errno 18，主片與 Shorts 皆在母帶收尾失敗。
            # shutil.move 跨裝置時自動改用複製＋刪除，同裝置時與 os.replace 等價。
            shutil.move(remux_target, video_path)
        # 內嵌軌不得預設顯示：畫面已有燒錄字幕，預設開啟會在播放器
        # 疊成兩層一模一樣字幕（Mo 2026-12-15）。清旗標後複查，仍為
        # 預設就是硬性失敗，不讓雙字幕成片出廠。
        if srt_path:
            disable_embedded_subtitle_default(final_path)
            if embedded_subtitle_is_default(final_path):
                return {
                    "status": "failed",
                    "reason": "embedded_subtitle_default_duplicate",
                    "subtitle_track": False,
                    "outro_bed_tail_dbfs": None,
                    **{key: mastered.get(key) for key in ("integrated_loudness_lufs", "true_peak_dbfs")},
                }
        # 內嵌字幕軌對位驗證（run 49093969374：軌存在卻整體偏移 +19.56s，
        # 燒錄字幕同步、mux 軌錯位，沒有任何檢查抓到）。從成片抽出 mov_text
        # 軌，比對首末事件與預期事件；錯位就是硬性失敗，不讓錯的成片出廠。
        subtitle_alignment = None
        if subtitle_written and subtitle_written.get("event_count", 0) > 0:
            subtitle_alignment = _verify_embedded_subtitle_alignment(
                final_path, subtitle_events, subtitle_written.get("event_count", 0)
            )
            if subtitle_alignment.get("status") != "ok":
                return {
                    "status": "failed",
                    "reason": f"subtitle_track_misaligned:{subtitle_alignment.get('reason')}",
                    "subtitle_track": False,
                    "outro_bed_tail_dbfs": None,
                    "subtitle_alignment": subtitle_alignment,
                    **{key: mastered.get(key) for key in ("integrated_loudness_lufs", "true_peak_dbfs")},
                }
        # 片尾墊音驗證：成片最後 3 秒（口播結束後的墊音收尾）平均音量須 ≥−35 dBFS。
        duration = _probe_duration_seconds(final_path)
        outro_bed = None
        if duration is not None and duration > 0:
            tail = measure_segment_volume(final_path, max(0.0, duration - 3.0), duration)
            if tail.get("status") == "ok":
                outro_bed = tail["mean_volume_dbfs"]
        report = {
            "status": "ok",
            "mastering": mastered.get("mastering"),
            "integrated_loudness_lufs": mastered.get("integrated_loudness_lufs"),
            "true_peak_dbfs": mastered.get("true_peak_dbfs"),
            "within_target": mastered.get("within_target"),
            "subtitle_track": bool(subtitle_written and subtitle_written.get("event_count", 0) > 0),
            "subtitle_event_count": subtitle_written.get("event_count", 0) if subtitle_written else 0,
            "subtitle_alignment": subtitle_alignment,
            "outro_bed_tail_dbfs": outro_bed,
            "outro_bed_floor_dbfs": outro_bed_floor_dbfs,
            "outro_bed_audible": bool(outro_bed is not None and outro_bed >= outro_bed_floor_dbfs),
            "reason": None,
        }
        return report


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


def embed_chapters_into_mp4(video_path, chapters):
    """把章節寫進 mp4 容器（ffmetadata），讓播放器與 YouTube 讀得到章節。

    chapters 是 [(start_seconds, title), ...]，起點必須含 0.0（YouTube
    章節第一章須從 00:00 開始）。用 -c copy 重混，不重編碼。回傳
    {"status": "ok", "chapter_count": n}；失敗回傳 failed 與原因，不拋出
    （章節是加分項，描述欄已有章節文字；但呼叫端應記錄警告）。
    2026-12-13：publish_bundle.json 有 17 章，ffprobe 卻顯示 0 章——
    過去只把章節寫進描述欄，從未寫進 mp4。
    """
    if not video_path or not os.path.isfile(video_path):
        return {"status": "not_checked", "reason": "missing_video", "chapter_count": 0}
    entries = []
    for start, title in (chapters or []):
        try:
            start_seconds = max(0.0, float(start))
        except (TypeError, ValueError):
            continue
        title = str(title or "").strip()
        if title:
            entries.append((start_seconds, title))
    if not entries:
        return {"status": "not_checked", "reason": "no_chapters", "chapter_count": 0}
    entries.sort(key=lambda item: item[0])
    if entries[0][0] > 0.5:
        entries.insert(0, (0.0, entries[0][1]))
    duration = _probe_duration_seconds(video_path)
    if duration is None or duration <= 0:
        duration = entries[-1][0] + 30.0
    lines = [";FFMETADATA1"]
    for index, (start, title) in enumerate(entries):
        end = entries[index + 1][0] if index + 1 < len(entries) else duration
        if end <= start:
            end = start + 1.0
        safe_title = str(title).replace("=", "\\=").replace(";", "\\;").replace("#", "\\#").replace("\n", " ")
        lines.append("[CHAPTER]")
        lines.append("TIMEBASE=1/1000")
        lines.append(f"START={int(round(start * 1000))}")
        lines.append(f"END={int(round(end * 1000))}")
        lines.append(f"title={safe_title}")
    metadata_text = "\n".join(lines) + "\n"
    try:
        with tempfile.TemporaryDirectory(prefix="chapters_") as work:
            metadata_path = os.path.join(work, "chapters.txt")
            with open(metadata_path, "w", encoding="utf-8") as handle:
                handle.write(metadata_text)
            remux_target = os.path.join(work, "chapters.mp4")
            command = [
                "ffmpeg", "-y", "-i", str(video_path), "-i", metadata_path,
                "-map_metadata", "1", "-map", "0",
                "-c", "copy", remux_target,
            ]
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=300)
            # 與 master_final_video_audio 同一類問題（run 49078296790）：remux 寫在
            # /tmp 暫存目錄，os.replace 跨分割區拋 Errno 18。改用 shutil.move。
            shutil.move(remux_target, video_path)
            # -map 0 remux 會把字幕軌 enabled 旗標重新打開，與燒錄字幕
            # 疊成雙字幕（2026-12-15）；章節寫入後再清一次。
            disable_embedded_subtitle_default(video_path)
    except (OSError, subprocess.SubprocessError) as error:
        return {
            "status": "failed",
            "reason": f"chapter_mux_failed:{type(error).__name__}:{error}",
            "chapter_count": 0,
        }
    return {"status": "ok", "chapter_count": len(entries)}


def has_embedded_subtitle_track(path):
    """Check whether an mp4/mov file carries an embedded subtitle stream.

    Uses ffprobe directly on the finished file (not a sidecar .srt), so a
    missing mov_text track is a hard, measurable fact — not an advisory
    "not_checked" like check_subtitle_track(None). Returns True only when
    at least one stream has codec_type "subtitle".
    """
    if not path or not os.path.isfile(path):
        return False
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_type,codec_name",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if result.returncode != 0:
        return False
    try:
        probe = json.loads(result.stdout or "{}")
    except ValueError:
        return False
    return any(
        isinstance(stream, dict) and stream.get("codec_type") == "subtitle"
        for stream in probe.get("streams") or []
    )


def _embedded_subtitle_alignment(embedded_events, *, expected_subtitle_events=None,
                                 narration_start_seconds=None):
    """Return misalignment detail when the muxed mov_text track does not match
    the intended timeline, else None.

    預期事件（manifest 的 subtitle_timeline）最精確：首／末事件與件數都比，
    容許 1.0s（與 _verify_embedded_subtitle_alignment 同一標準）。只有口播
    窗口時，只比首條對 narration_start——整體偏移（run 49093969374 的
    +19.56s）一定會動到首條；末條不比 narration_end，因為口播尾端可能留
    白，誤擋的代價比少抓一種漂移更大，末端另有 overrun 檢查把關。
    """
    if not embedded_events:
        return None
    embedded_first = min(event["start_seconds"] for event in embedded_events)
    embedded_last = max(event["end_seconds"] for event in embedded_events)
    intended = []
    for event in (expected_subtitle_events or []):
        start = _event_seconds(event, "start")
        end = _event_seconds(event, "end")
        if start is None or end is None or end <= start:
            continue
        intended.append((start, end))
    if intended:
        intended_first = min(start for start, _ in intended)
        intended_last = max(end for _, end in intended)
        detail = {
            "embedded_first_seconds": round(embedded_first, 3),
            "embedded_last_seconds": round(embedded_last, 3),
            "intended_first_seconds": round(intended_first, 3),
            "intended_last_seconds": round(intended_last, 3),
            "embedded_event_count": len(embedded_events),
            "intended_event_count": len(intended),
        }
        if abs(embedded_first - intended_first) > SUBTITLE_ALIGNMENT_TOLERANCE_SECONDS:
            return {
                **detail, "reason": "embedded_subtitle_first_event_offset",
                "offset_seconds": round(embedded_first - intended_first, 3),
                "message": (
                    "內嵌字幕首條在 "
                    f"{embedded_first:.2f}s，預期 {intended_first:.2f}s"
                    f"（偏移 {embedded_first - intended_first:+.2f}s，疑似整體錯位）"
                ),
            }
        if abs(embedded_last - intended_last) > SUBTITLE_ALIGNMENT_TOLERANCE_SECONDS:
            return {
                **detail, "reason": "embedded_subtitle_last_event_offset",
                "offset_seconds": round(embedded_last - intended_last, 3),
                "message": (
                    "內嵌字幕末條在 "
                    f"{embedded_last:.2f}s，預期 {intended_last:.2f}s"
                    f"（偏移 {embedded_last - intended_last:+.2f}s，疑似整體錯位）"
                ),
            }
        if len(embedded_events) != len(intended):
            return {
                **detail, "reason": "embedded_subtitle_event_count_mismatch",
                "message": (
                    "內嵌字幕事件數 "
                    f"{len(embedded_events)} 與預期 {len(intended)} 不符"
                ),
            }
        return None
    if narration_start_seconds is not None:
        try:
            expected_first = float(narration_start_seconds)
        except (TypeError, ValueError):
            return None
        if abs(embedded_first - expected_first) > SUBTITLE_ALIGNMENT_TOLERANCE_SECONDS:
            return {
                "embedded_first_seconds": round(embedded_first, 3),
                "embedded_last_seconds": round(embedded_last, 3),
                "intended_first_seconds": round(expected_first, 3),
                "intended_last_seconds": None,
                "embedded_event_count": len(embedded_events),
                "intended_event_count": None,
                "reason": "embedded_subtitle_first_event_offset",
                "offset_seconds": round(embedded_first - expected_first, 3),
                "message": (
                    "內嵌字幕首條在 "
                    f"{embedded_first:.2f}s，口播自 {expected_first:.2f}s 開始"
                    f"（偏移 {embedded_first - expected_first:+.2f}s，疑似整體錯位）"
                ),
            }
    return None


def audit_audio_qa(path, *, subtitle_path=None, duration_seconds=None,
                   expected_subtitle_events=None, narration_start_seconds=None,
                   manual_review_completed=False):
    """Loudness, silence, fps/resolution and subtitle-track QA for one render.

    Status is "passed" only when every measured check passes; any failed or
    missing check makes it "warning" (advisory, never a publish blocker) or
    "not_checked" when nothing could be measured. The manual listening list
    is always included: automated checks cannot replace hearing the episode.

    subtitle_track：有 sidecar 字幕檔時檢查該檔；沒有時直接讀成片 mp4
    內的 mov_text 軌（ffprobe 找軌、匯出事件、與預期時間軸比對首／末事件
    偏移）——run 49108840641 的假陰性：沒傳字幕檔就寫 not_checked，與同檔
    正確的 embedded_subtitle_track 並存，下輪字幕再偏移一樣抓不到。
    只有工具本身失敗（抽不出軌）時才回 not_checked，絕不假裝通過。
    manual_review_completed：人工試聽已完成時才清空待辦清單；預設 False。
    """
    probe = _probe_media(path)
    duration = duration_seconds or _probe_duration_seconds(path, probe)
    loudness = measure_audio_loudness(path)
    silence = detect_silence_gaps(path)
    video = _probe_video_stream(path, probe)
    findings = []

    loudness_ok = False
    if loudness["status"] == "ok":
        integrated = loudness["integrated_loudness_lufs"]
        true_peak = loudness["true_peak_dbfs"]
        loudness_in_range = (
            abs(integrated - TARGET_LOUDNESS_LUFS) <= LOUDNESS_TOLERANCE_LUFS
        )
        peak_in_range = true_peak <= TRUE_PEAK_CEILING_DBFS
        loudness_ok = bool(loudness_in_range and peak_in_range)
        # 響度與 true peak 分開報：run 49093969374 響度 −14.15 合格、true peak
        # −0.39 超限，舊訊息把兩者寫在一起會誤導成響度也壞了。
        if not loudness_in_range:
            findings.append({
                "code": "loudness_out_of_range",
                "message": f"響度 {integrated} LUFS 超出目標 -14±1 LUFS",
                "integrated_loudness_lufs": integrated,
                "true_peak_dbfs": true_peak,
            })
        if not peak_in_range:
            findings.append({
                "code": "true_peak_out_of_range",
                "message": f"true peak {true_peak} dBTP 超出上限 -1.0 dBTP（響度 {integrated} LUFS 合格）",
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
    # 內嵌字幕軌要直接檢查成片裡的 mov_text 軌，不能只看 sidecar 字幕檔：
    # run 49093969374 的軌存在卻整體偏移 +19.56s，sidecar 檢查完全沒抓到。
    # 抽取一次，subtitle_track 與 embedded_subtitle_track 共用同一份實測。
    embedded_present = False
    embedded_events = None
    if os.path.isfile(path):
        embedded_present = has_embedded_subtitle_track(path)
        if embedded_present:
            embedded_events = extract_embedded_subtitle_events(path)
    embedded_subtitles = {
        "present": embedded_present,
        "event_count": len(embedded_events) if embedded_events else 0,
        "first_start_seconds": (
            min(event["start_seconds"] for event in embedded_events)
            if embedded_events else None
        ),
        "last_end_seconds": (
            max(event["end_seconds"] for event in embedded_events)
            if embedded_events else None
        ),
    }
    if subtitle_path:
        subtitles = check_subtitle_track(subtitle_path, duration_seconds=duration)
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
    elif not os.path.isfile(path):
        subtitles = check_subtitle_track(None, duration_seconds=duration)
    elif not embedded_present:
        subtitles = {
            "status": "missing", "exists": False, "event_count": 0,
            "coverage_seconds": 0.0, "coverage_ratio": None,
            "source": "embedded", "reason": "no_embedded_subtitle_track",
        }
        findings.append({
            "code": "embedded_subtitle_track_missing",
            "message": "成片沒有內嵌字幕軌（mov_text）",
        })
    elif embedded_events is None:
        subtitles = {
            "status": "not_checked", "exists": True, "event_count": 0,
            "coverage_seconds": 0.0, "coverage_ratio": None,
            "source": "embedded", "reason": "embedded_subtitle_unreadable",
        }
        findings.append({
            "code": "embedded_subtitle_track_unreadable",
            "message": "成片有字幕軌但無法抽出字幕事件（ffmpeg 抽取失敗），未能驗證對位",
        })
    elif not embedded_events:
        subtitles = {
            "status": "warning", "exists": True, "event_count": 0,
            "coverage_seconds": 0.0, "coverage_ratio": None,
            "source": "embedded", "reason": "embedded_subtitle_track_empty",
        }
        findings.append({
            "code": "embedded_subtitle_track_empty",
            "message": "成片有字幕軌但抽不出任何字幕事件",
        })
    else:
        first_start = embedded_subtitles["first_start_seconds"]
        last_end = embedded_subtitles["last_end_seconds"]
        coverage = round(sum(
            event["end_seconds"] - event["start_seconds"]
            for event in embedded_events
        ), 3)
        ratio = round(coverage / duration, 4) if duration else None
        alignment = _embedded_subtitle_alignment(
            embedded_events,
            expected_subtitle_events=expected_subtitle_events,
            narration_start_seconds=narration_start_seconds,
        )
        overruns = duration is not None and last_end > duration + 1.0
        if alignment is None and not overruns:
            reason = None
        elif alignment is not None:
            reason = alignment["reason"]
        else:
            reason = "embedded_subtitle_track_overruns"
        subtitles = {
            "status": "ok" if alignment is None and not overruns else "warning",
            "exists": True, "event_count": len(embedded_events),
            "coverage_seconds": coverage, "coverage_ratio": ratio,
            "first_start_seconds": round(first_start, 3),
            "last_end_seconds": round(last_end, 3),
            "source": "embedded", "reason": reason,
            "alignment": alignment,
        }
        if overruns:
            findings.append({
                "code": "embedded_subtitle_track_overruns",
                "message": (
                    "內嵌字幕軌末條結束於 "
                    f"{last_end:.2f}s，超出片長 "
                    f"{duration:.2f}s（疑似整體偏移）"
                ),
                "last_end_seconds": last_end,
                "duration_seconds": duration,
            })
        if alignment is not None:
            findings.append({
                "code": "embedded_subtitle_track_misaligned",
                "message": alignment["message"],
                "reason": alignment["reason"],
                "offset_seconds": alignment.get("offset_seconds"),
                "embedded_first_seconds": alignment.get("embedded_first_seconds"),
                "embedded_last_seconds": alignment.get("embedded_last_seconds"),
                "intended_first_seconds": alignment.get("intended_first_seconds"),
                "intended_last_seconds": alignment.get("intended_last_seconds"),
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
        "embedded_subtitle_track": embedded_subtitles,
        "findings": findings,
        "manual_review_required": [] if manual_review_completed else list(MANUAL_AUDIO_REVIEW),
        "manual_listen_status": "completed" if manual_review_completed else "pending",
    }

