"""Natural, smoothed 30fps VTuber lip-sync with minimum-frame hold hysteresis.

Solves rapid/jittery mouth flapping by:
1. Computing short-window RMS energy per 30fps frame.
2. Smoothing the energy envelope with a 5-frame (~167ms) moving average.
3. Applying hysteresis thresholds when stepping between mouth states
   (0=closed, 1=slight, 2=wide, 3=O-shape).
4. Enforcing a minimum hold duration (default 4-5 frames, ~133-167ms) per mouth
   state so articulation matches natural human/Live2D conversational pacing.
"""

from __future__ import annotations

import numpy as np


def compute_smoothed_mouth_states(
    buf: np.ndarray,
    n_frames: int,
    sample_rate: int = 48000,
    fps: int = 30,
    min_hold_frames: int = 4,
    peak_hold_frames: int = 5,
    smooth_window: int = 5,
) -> tuple[list[int], list[float]]:
    """Return (mouth_states, normalized_rms) of length n_frames.

    mouth_states values:
      0 = closed (silence / breath pause)
      1 = slight open (soft consonant / transition)
      2 = wide open (active vowel / primary speech)
      3 = rounded O-shape (sustained energetic vowel peak)
    """
    if n_frames <= 0:
        return [], []

    spf = max(1, sample_rate // fps)
    raw_rms = np.zeros(n_frames, dtype=np.float32)
    buf_len = len(buf)
    for f in range(n_frames):
        s0 = f * spf
        s1 = min(buf_len, s0 + spf)
        if s1 > s0:
            seg = buf[s0:s1]
            raw_rms[f] = float(np.sqrt(np.mean(seg * seg)))

    # Smooth envelope across ~167ms (5 frames @ 30fps) so syllables flow naturally
    k = max(1, int(smooth_window))
    if k > 1 and n_frames >= k:
        kernel = np.hanning(k + 2)[1:-1].astype(np.float32)
        kernel /= kernel.sum()
        smooth_rms = np.convolve(raw_rms, kernel, mode="same")
    else:
        smooth_rms = raw_rms.copy()

    active = smooth_rms[smooth_rms > 0.010]
    peak = float(np.percentile(active, 92)) if len(active) > 5 else 0.14
    norm = np.clip(smooth_rms / max(peak, 0.035), 0.0, 1.35)

    states: list[int] = []
    cur_state = 0
    hold_count = min_hold_frames
    peak_cycle = 0

    for f in range(n_frames):
        v = float(norm[f])

        # Determine hysteresis-aware target state
        if cur_state == 0:
            if v >= 0.14:
                target = 1 if v < 0.48 else 2
            else:
                target = 0
        else:
            if v < 0.075:
                target = 0
            elif v < 0.34:
                target = 1
            elif v < 0.78:
                target = 2
            else:
                # Alternate expressive wide (2) and rounded O-shape (3) only on new holds
                target = 3 if (peak_cycle % 3 == 1) else 2

        required_hold = peak_hold_frames if cur_state in (2, 3) else min_hold_frames
        # Allow closing slightly faster on real silence (still >= 3 frames to avoid flicker)
        if target == 0 and cur_state != 0:
            required_hold = max(3, min_hold_frames - 1)

        if target != cur_state and hold_count >= required_hold:
            # Step smoothly through m1 when jumping directly 0 -> 2/3
            if cur_state == 0 and target >= 2:
                cur_state = 1
            else:
                cur_state = target
            if cur_state in (2, 3):
                peak_cycle += 1
            hold_count = 1
        else:
            hold_count += 1

        states.append(cur_state)

    rms_out = [round(min(1.0, float(x)), 3) for x in norm]
    return states, rms_out
