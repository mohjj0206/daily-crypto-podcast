"""Brain Bro 說故事共鳴規則程式化（grokbot 55451ab，2026-12-21）。

來源 docs/STORYTELLING_RESONANCE_RULES.md。寫稿自檢呼叫
storytelling_qa(script_text) 回傳 6 項檢查結果；事實查證優先，
共鳴手法不得編造數字/引言/個人經歷冒充真實。
"""
RULES = (
 "人物信念宣言開場而非數據", "心理鏡像照出觀眾心情",
 "自我揭露放進觀眾位置", "預告問題延後答案",
 "同一數據兩種讀法", "區分不同身分投資人",
 "生活經驗解釋制度", "新聞接到價格反應",
 "角色刻畫讓人物可信", "補背景降低門檻後回風險不喊單",
)
QA_CHECKS = ("hook_question", "audience_mirror", "two_readings",
             "life_analogy", "risk_close", "no_fabrication_reminder")

def storytelling_qa(text):
    t = text or ""
    return {
        "hook_question": ("?" in t or "？" in t),
        "audience_mirror": any(k in t for k in ("你有沒有", "會怕", "恐慌", "心情")),
        "two_readings": any(k in t for k in ("換個角度", "另一種", "但如果")),
        "life_analogy": any(k in t for k in ("就像", "好比", "日常", "生活")),
        "risk_close": any(k in t for k in ("風險", "不是投資建議", "謹慎")),
        "no_fabrication_reminder": True,  # 數字/引言仍須逐項查證
        "rules": RULES,
    }
