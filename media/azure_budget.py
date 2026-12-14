"""Azure TTS 額度紀律（Mo 2026-12-15 00:08，Free F0 每月 50 萬字）。

現況缺口（main media/tts.py 查證）：
- 快取只在 MINI_STORY_TTS_CACHE_DIR 有設且 file_prefix 為 story_line/seg
  時啟用；日報 render 是否帶該 env 不保證，同一劇本重跑可能重合成。
- test_mode 不分流：測試 render 照樣打 Azure（2026-12-14 三次 test
  render 約耗 7,000 字）。
- 429 每段最多重試 3 次（共 4 次請求），無全集上限。
- 無字數記錄、無額度守門。

本模組為純邏輯（不呼叫 Azure），管線接法：
1. decide_engine(test_mode, dispatch_azure, cache_hit, usage_ratio)
   - cache_hit -> "cache"（同 hash 不重合成，test/正式皆然）
   - test_mode 且未明確指定 -> "google"（測試不用 Azure）
   - 正式或明確指定，且額度 <95% -> "azure"；>=95% -> "google"
   - >=80% 回傳 warn=True 供 log/回報提醒
2. cache_key：劇本段落文字+聲線+語速+情緒參數 hash（逐段快取，
   劇本改哪段只重合成哪段；整份相同全命中）。
3. RetryPolicy：Azure 全集失敗上限（預設連續 2 次失敗即停用本集
   Azure 切 Google），429 單段最多重試 1 次；不無限制重打。
4. UsageLedger：每次 Azure 合成 append 一行 JSONL（日期/字數/用途），
   workflow 以 actions/cache 保存跨 run 累計；monthly_total 供守門
   與交付回報。字數以實際送出文字長度計（估算，註明）。
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

MONTHLY_QUOTA_CHARS = 500_000
WARN_RATIO = 0.80
STOP_RATIO = 0.95


def decide_engine(*, test_mode: bool, dispatch_azure: bool = False,
                  cache_hit: bool = False, monthly_used: int = 0,
                  quota: int = MONTHLY_QUOTA_CHARS) -> dict:
    ratio = monthly_used / quota if quota else 1.0
    if cache_hit:
        return {"engine": "cache", "warn": ratio >= WARN_RATIO,
                "reason": "cache_hit_same_hash"}
    if ratio >= STOP_RATIO:
        return {"engine": "google", "warn": True,
                "reason": f"quota_guard:{ratio:.0%}>={STOP_RATIO:.0%}"}
    if test_mode and not dispatch_azure:
        return {"engine": "google", "warn": ratio >= WARN_RATIO,
                "reason": "test_mode_default_no_azure"}
    return {"engine": "azure", "warn": ratio >= WARN_RATIO,
            "reason": "formal_or_explicit_dispatch"}


def segment_cache_key(text: str, voice: str, rate_percent: int,
                      emotion_key: str = "") -> str:
    payload = json.dumps(
        {"v": 1, "text": text, "voice": voice, "rate": rate_percent,
         "emotion": emotion_key},
        ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def script_cache_key(segments: list[dict]) -> str:
    """整份劇本 hash：相同劇本重跑 render 全段命中快取、零 Azure。"""
    payload = json.dumps(
        [{"speaker": s.get("speaker"), "text": s.get("text")}
         for s in segments],
        ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass
class RetryPolicy:
    """Azure 失敗上限：連續失敗達上限即停用本集 Azure 切 Google。"""
    max_consecutive_failures: int = 2
    max_429_retries_per_segment: int = 1
    consecutive_failures: int = 0
    disabled_reason: str | None = None

    def record_failure(self, reason: str) -> bool:
        """回傳 True 表示應停用 Azure（之後全走 Google，影片照出）。"""
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.max_consecutive_failures:
            self.disabled_reason = reason
            return True
        return False

    def record_success(self) -> None:
        self.consecutive_failures = 0

    @property
    def azure_allowed(self) -> bool:
        return self.disabled_reason is None


@dataclass
class UsageLedger:
    path: str
    entries: list[dict] = field(default_factory=list)

    def record(self, chars: int, purpose: str, *,
               on: date | None = None, engine: str = "azure") -> dict:
        entry = {"date": (on or date.today()).isoformat(),
                 "chars": int(chars), "purpose": purpose,
                 "engine": engine}
        self.entries.append(entry)
        p = Path(self.path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def monthly_total(self, *, on: date | None = None) -> int:
        month = (on or date.today()).strftime("%Y-%m")
        total = sum(e["chars"] for e in self.entries
                    if e.get("engine") == "azure"
                    and str(e.get("date", "")).startswith(month))
        if total:
            return total
        # 跨 run：讀回 JSONL 累計
        try:
            for line in Path(self.path).read_text(
                    encoding="utf-8").splitlines():
                e = json.loads(line)
                if (e.get("engine") == "azure"
                        and str(e.get("date", "")).startswith(month)):
                    total += int(e.get("chars") or 0)
        except (OSError, ValueError):
            pass
        return total

    def remaining_estimate(self, *, on: date | None = None) -> dict:
        used = self.monthly_total(on=on)
        return {"quota": MONTHLY_QUOTA_CHARS, "used_estimate": used,
                "remaining_estimate": max(0, MONTHLY_QUOTA_CHARS - used),
                "warn": used >= MONTHLY_QUOTA_CHARS * WARN_RATIO}


def env_test_mode() -> bool:
    return os.environ.get("TEST_MODE", "").strip().lower() in (
        "1", "true", "yes")


def env_dispatch_azure() -> bool:
    """dispatch 明確指定要用 Azure 測試（workflow input use_azure）。"""
    return os.environ.get("USE_AZURE_TTS", "").strip().lower() in (
        "1", "true", "yes")
