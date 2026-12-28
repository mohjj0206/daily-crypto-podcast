"""逐句鎖定主播動作 + 素材視覺先驗閘門（全頻道通用，Mo 2026-12-28）。

來源：GROK BOT 防詐騙首集重做版作法，Mo 轉述並明令 copy 回主 repo
寫進程式、知道怎麼用（不是只存檔）：
1. 拔除「超過 6 秒就自動輪播不同動作」的程式邏輯。
2. 每句台詞鎖定單一對應內容與情緒的動作，說話者與情緒逐句鎖定，
   無縫 ping-pong 銜接（同一動作正放/倒放銜接，不跳動作）。
3. 嚴肅警告段不得出現歡呼/揮手/微笑動作；聆聽者不得配播報動作，
   說話者不得配閉嘴聆聽動作（對嘴不同步擋下）。
4. 素材視覺先驗：素材進時間軸前先驗證（來源、與台詞對位、
   人物遮擋、個人資訊遮罩），未驗證不得渲染。

用法（製作管線渲染前呼叫）：
    from media.host_line_lock import assert_line_locked, assert_materials_preverified
    assert_line_locked(lines)        # lines: 逐句 dict 清單
    assert_materials_preverified(materials)

每句 dict 欄位：speaker（以太喵/比特汪）、text、emotion、
clip_id、action、duration_sec、可選 segment_tone（serious/normal）、
listener_action（另一主持同段動作，可選）。
不合格 raise ValueError 擋交付/擋公開。
"""
from __future__ import annotations

# 禁止自動輪播：單句動作不得因時長被切換（舊邏輯 >6s 輪播，已拔除）
AUTO_CAROUSEL_FORBIDDEN = True
MAX_SINGLE_ACTION_SEC = 6.0  # 超過此長度仍鎖定同一動作、ping-pong 銜接

SERIOUS_EMOTIONS = frozenset({"serious", "warning", "stern", "嚴肅", "警告"})
CELEBRATORY_ACTIONS = frozenset({
    "cheer", "cheering", "wave", "waving", "smile_wave", "celebrate",
    "歡呼", "揮手", "微笑揮手",
})
LISTENING_ACTIONS = frozenset({
    "listening", "listen", "touch_headphone", "closed_mouth",
    "聆聽", "摸耳機", "閉嘴",
})
SPEAKING_ACTIONS = frozenset({
    "speaking", "talk", "talking", "presenting", "播報", "說話",
})


def _norm(v) -> str:
    return str(v or "").strip().lower()


def pingpong_plan(duration_sec: float, clip_duration_sec: float) -> list[dict]:
    """同一動作無縫 ping-pong 銜接計畫：正放→倒放→正放，不換動作。

    回傳 [{direction: forward|reverse, duration_sec}]，總長等於台詞長度。
    """
    if duration_sec <= 0 or clip_duration_sec <= 0:
        raise ValueError("ping-pong 時長必須為正")
    plan, remaining, forward = [], float(duration_sec), True
    while remaining > 1e-9:
        take = min(remaining, float(clip_duration_sec))
        plan.append({"direction": "forward" if forward else "reverse",
                     "duration_sec": round(take, 3)})
        remaining -= take
        forward = not forward
    return plan


def check_line_locked(lines: list[dict]) -> list[str]:
    """逐句鎖定檢查，回傳問題清單（空=通過）。"""
    problems: list[str] = []
    for i, line in enumerate(lines, 1):
        speaker = str(line.get("speaker") or "").strip()
        emotion = _norm(line.get("emotion"))
        action = _norm(line.get("action"))
        clip_id = str(line.get("clip_id") or "").strip()
        if not speaker:
            problems.append(f"第{i}句未鎖定說話者")
        if not emotion:
            problems.append(f"第{i}句未鎖定情緒")
        if not clip_id or not action:
            problems.append(f"第{i}句未鎖定單一動作（clip_id/action 缺）")
        # 禁自動輪播：一句只能一個動作，actions 清單 >1 即輪播
        actions = line.get("actions")
        if isinstance(actions, (list, tuple)) and len(actions) > 1:
            problems.append(f"第{i}句自動輪播多動作，禁止（逐句鎖定單一動作）")
        if line.get("auto_carousel") or line.get("auto_rotate"):
            problems.append(f"第{i}句啟用自動輪播，禁止")
        # 嚴肅段不得歡呼/揮手/微笑
        tone = _norm(line.get("segment_tone"))
        if (tone in SERIOUS_EMOTIONS or emotion in SERIOUS_EMOTIONS) \
                and action in CELEBRATORY_ACTIONS:
            problems.append(f"第{i}句嚴肅警告段出現歡呼/揮手動作，錯置")
        # 說話者不得配聆聽動作（對嘴不同步）
        if action in LISTENING_ACTIONS:
            problems.append(f"第{i}句說話者配聆聽動作，對嘴不同步")
        # 封鎖欺騙檔名 dog_solo_warn（微笑揮手，GROK 055909d manifest）
        if clip_id.endswith("dog_solo_warn.mp4") and emotion not in (
                "friendly_wave", "light_greeting"):
            problems.append(f"第{i}句 dog_solo_warn 封鎖：微笑揮手非嚴肅警告，改 dual_dog_talks_warn")
        # 聆聽者不得配播報/歡呼動作
        listener = _norm(line.get("listener_action"))
        if listener in SPEAKING_ACTIONS or listener in CELEBRATORY_ACTIONS:
            problems.append(f"第{i}句聆聽者動作錯置（播報/歡呼）")
    return problems


def assert_line_locked(lines: list[dict]) -> None:
    problems = check_line_locked(lines)
    if problems:
        raise ValueError("逐句鎖定不合格：" + "；".join(problems))


def check_materials_preverified(materials: list[dict]) -> list[str]:
    """素材視覺先驗：進時間軸前逐項驗證，未驗證擋渲染。"""
    problems: list[str] = []
    for i, m in enumerate(materials, 1):
        if not str(m.get("source") or "").strip():
            problems.append(f"素材{i}無來源，未先驗")
        if not m.get("visual_verified"):
            problems.append(f"素材{i}未做視覺先驗（visual_verified）")
        if not m.get("matches_narration"):
            problems.append(f"素材{i}未確認與台詞對位")
        if m.get("contains_personal_info") and not m.get("masked"):
            problems.append(f"素材{i}含個人資訊未遮罩")
        if m.get("fabricated"):
            problems.append(f"素材{i}為偽造素材，禁止")
    return problems


def assert_materials_preverified(materials: list[dict]) -> None:
    problems = check_materials_preverified(materials)
    if problems:
        raise ValueError("素材視覺先驗不合格：" + "；".join(problems))
