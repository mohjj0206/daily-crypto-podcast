"""量測一段口播音訊的音高起伏（F0 變異），作為播音是否平淡的客觀指標。

用法：
    python3 scripts/measure_narration_prosody.py <音訊檔或影片檔> [開始秒] [結束秒] [對話邊界 JSON]

方法：ffmpeg 取單聲道 16kHz，逐 50ms 幀做自相關估 F0（70–350 Hz，
中文口播的典型基頻範圍），只統計有聲幀（RMS 高於底噪），再以半音為單位
計算 F0 的標準差與 P10–P90 區間。平淡的播音 F0 標準差小（約 1.5–2.5 st），
有抑揚頓挫的播音明顯較大（約 3–5 st）。

驗收門檻（2026-12-13 新自然度準則）是相鄰句跳變 ≤3.0st：本工具另印出
「相鄰窗音高跳變（同性別）」的中位數／P90／最大值與超標比例，與驗收同一算法。

對話邊界 JSON（可選）：[[開始秒, 結束秒], ...] 的口播段邊界（絕對秒數，
例如從 daily_voice_delivery_audit.json 的段長累加）。給了才印「排除混合窗」
診斷行：一個 3 秒窗若橫跨對話邊界，窗內就混了男女兩把聲音，其中位數
不是任何一把聲音的音高——run 49108840641 實測 45 個超標對中有 38 個是
這種混合窗，14 個甚至在單一 SSML 音高內（零 SSML 變化）。診斷行只作
參考，不改變 headline 驗收數字；要不要把排除混合窗納入驗收標準，由
parent 決定。

這是驗收工具，不是渲染流程的一部分；迴圈用它比較新舊成品的音訊。
"""
import math
import subprocess
import sys

import numpy as np


def extract_mono_16k(path, start=0.0, end=None):
    command = ["ffmpeg", "-v", "error", "-i", path]
    if start:
        command += ["-ss", str(start)]
    if end:
        command += ["-t", str(end - start)]
    command += ["-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"]
    raw = subprocess.check_output(command)
    return np.frombuffer(raw, dtype=np.float32).copy()


def estimate_f0_track(samples, rate=16000, frame_s=0.05, hop_s=0.025):
    frame = int(frame_s * rate)
    hop = int(hop_s * rate)
    min_period = int(rate / 350)
    max_period = int(rate / 70)
    window = np.hanning(frame)
    f0_values = []
    rms_values = []
    for start in range(0, max(0, len(samples) - frame), hop):
        chunk = samples[start:start + frame] * window
        rms = float(np.sqrt(np.mean(chunk ** 2)) + 1e-9)
        rms_values.append(rms)
        if rms < 0.02:
            f0_values.append(0.0)
            continue
        corr = np.correlate(chunk, chunk, mode="full")[frame - 1:]
        corr[:min_period] = 0
        period = int(np.argmax(corr[min_period:max_period]) + min_period)
        peak = corr[period]
        if peak <= 0:
            f0_values.append(0.0)
            continue
        f0_values.append(rate / period)
    return np.array(f0_values), np.array(rms_values)


def adjacent_window_pitch_jumps(window_median_f0, window_genders, window_mixed=None):
    """相鄰窗中位數音高跳變（半音）：只算同性別相鄰對。

    驗收門檻（2026-12-13 新自然度準則）是相鄰句跳變 ≤3.0st；這裡用與
    驗收相同的 3 秒窗中位數 F0 估算——男女聲混算會把換人誤算成情緒起伏，
    所以先按窗中位數分群（<160 Hz 男聲、>160 Hz 女聲），只比同群相鄰窗。
    注意：窗中位數還包含 Wavenet 自身的句內起伏，SSML 側的跳變預算要
    留餘量（見 scripts/voice_text.py 的 MAX_ADJACENT_PITCH_JUMP_ST）。
    window_mixed（可選）：與窗等長的布林列，True 表示該窗橫跨對話邊界、
    窗內混了兩把聲音；給了就跳過涉及混合窗的相鄰對（診斷用，不改變預設
    驗收行為）。回傳同性別相鄰對的 |跳變|（半音）list，順序即時間順序。
    """
    jumps = []
    for index, ((f0_prev, gender_prev), (f0_cur, gender_cur)) in enumerate(zip(
        zip(window_median_f0, window_genders),
        zip(window_median_f0[1:], window_genders[1:]),
    )):
        if gender_prev != gender_cur or f0_prev <= 0 or f0_cur <= 0:
            continue
        if window_mixed is not None and (
            window_mixed[index] or window_mixed[index + 1]
        ):
            continue
        jumps.append(abs(12 * math.log2(f0_cur / f0_prev)))
    return jumps


def windows_straddling_boundaries(window_starts, window_s=3.0, boundaries=None):
    """標出橫跨對話邊界的窗：窗 [t, t+window_s] 不完全落在單一段內即為混合窗。

    boundaries 是 [[開始秒, 結束秒], ...] 的口播段邊界（絕對秒數）。
    沒有 boundaries 時回傳全 False（不排除任何窗）。
    """
    if not boundaries:
        return [False] * len(window_starts)
    segments = [(float(a), float(b)) for a, b in boundaries if float(b) > float(a)]
    mixed = []
    for start in window_starts:
        end = float(start) + window_s
        inside_one = any(a <= start and end <= b for a, b in segments)
        mixed.append(not inside_one)
    return mixed


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    path = argv[1]
    start = float(argv[2]) if len(argv) > 2 else 0.0
    end = float(argv[3]) if len(argv) > 3 else None
    samples = extract_mono_16k(path, start, end)
    f0, rms = estimate_f0_track(samples)
    voiced = (f0 > 0) & (rms > 0.02)
    if voiced.sum() < 20:
        print("有聲幀不足，無法量測")
        return 1
    voiced_f0 = f0[voiced]
    median = float(np.median(voiced_f0))
    semitones = 12 * np.log2(voiced_f0 / median)
    # 關鍵指標：3 秒窗內的 F0 標準差（句內起伏）。整段混算會被男女主播
    # 的音高差（雙峰分布）與八度跳變污染，不能反映播音是否平淡。
    hop_s = 0.025
    window_frames = int(3.0 / hop_s)
    window_stds = []
    for begin in range(0, len(f0) - window_frames, window_frames // 2):
        seg = f0[begin:begin + window_frames]
        seg_voiced = seg[(seg > 0)]
        if len(seg_voiced) < 40:
            continue
        seg_med = float(np.median(seg_voiced))
        seg_st = 12 * np.log2(seg_voiced / seg_med)
        # 去掉八度跳變的離群值再算標準差
        seg_st = seg_st[np.abs(seg_st) < 9]
        if len(seg_st) >= 40:
            window_stds.append(float(np.std(seg_st)))
    print(f"檔案：{path}（{start}s–{end or '結尾'}）")
    print(f"有聲幀：{int(voiced.sum())} / {len(f0)}")
    print(f"F0 中位數：{median:.1f} Hz")
    print(f"句內 F0 標準差（3 秒窗平均）：{float(np.mean(window_stds)):.2f} 半音")
    print(f"句內 F0 標準差（3 秒窗中位數）：{float(np.median(window_stds)):.2f} 半音")
    # 句間對比：每 3 秒窗的平均音高（半音）再取標準差。播音平淡的主因
    # 不是句內沒起伏（Wavenet 本身就有微起伏），而是每句的平均音高與
    # 語速都一樣，聽起來沒有情緒段落。男女主播音高差約 9 個半音，必須
    # 先按音高分群（<160 Hz 男聲、>160 Hz 女聲），再在群內算對比，
    # 否則男女切換會被誤算成情緒起伏。
    groups = {"男聲": [], "女聲": []}
    window_median_f0 = []
    window_genders = []
    window_starts = []
    for begin in range(0, len(f0) - window_frames, window_frames // 2):
        seg = f0[begin:begin + window_frames]
        seg_voiced = seg[(seg > 0)]
        if len(seg_voiced) < 40:
            continue
        seg_med = float(np.median(seg_voiced))
        key = "男聲" if seg_med < 160 else "女聲"
        groups[key].append(12 * math.log2(seg_med / median))
        window_median_f0.append(seg_med)
        window_genders.append(key)
        window_starts.append(start + begin * hop_s)
    for key, values in groups.items():
        if len(values) >= 5:
            arr = np.array(values)
            print(f"句間平均音高標準差（{key}，{len(values)} 窗）："
                  f"{float(np.std(arr)):.2f} 半音，"
                  f"P10–P90：{float(np.percentile(arr, 10)):.2f} ～ "
                  f"{float(np.percentile(arr, 90)):.2f} 半音")
    # 驗收門檻（2026-12-13）：相鄰句跳變 ≤3.0st 且聽感自然；句間標準差
    # 只作參考。與上輪驗收同一算法：3 秒窗中位數、同性別相鄰對。
    jumps = adjacent_window_pitch_jumps(window_median_f0, window_genders)
    if jumps:
        arr = np.array(jumps)
        over = int((arr > 3.0).sum())
        print(f"相鄰窗音高跳變（同性別，{len(jumps)} 對）："
              f"中位數 {float(np.median(arr)):.2f} 半音，"
              f"P90 {float(np.percentile(arr, 90)):.2f} 半音，"
              f"最大 {float(np.max(arr)):.2f} 半音，"
              f"超過 3.0st：{over}（{100.0 * over / len(jumps):.1f}%）")
    else:
        print("相鄰窗音高跳變：同性別相鄰對不足，無法量測")
    # 診斷（可選）：給了對話邊界 JSON 才印——排除橫跨對話邊界的混合窗後
    # 的同一統計。混合窗的中位數混了兩把聲音，不是音高量測，不應計入。
    if len(argv) > 4:
        import json

        with open(argv[4], encoding="utf-8") as handle:
            boundaries_data = json.load(handle)
        boundaries = (
            boundaries_data.get("segments")
            if isinstance(boundaries_data, dict)
            else boundaries_data
        )
        mixed = windows_straddling_boundaries(window_starts, 3.0, boundaries)
        pure_jumps = adjacent_window_pitch_jumps(
            window_median_f0, window_genders, window_mixed=mixed
        )
        if pure_jumps:
            arr = np.array(pure_jumps)
            over = int((arr > 3.0).sum())
            print(f"相鄰窗音高跳變（排除混合窗，同性別，{len(pure_jumps)} 對，診斷）："
                  f"中位數 {float(np.median(arr)):.2f} 半音，"
                  f"P90 {float(np.percentile(arr, 90)):.2f} 半音，"
                  f"最大 {float(np.max(arr)):.2f} 半音，"
                  f"超過 3.0st：{over}（{100.0 * over / len(pure_jumps):.1f}%）")
        else:
            print("相鄰窗音高跳變（排除混合窗）：同性別相鄰對不足，無法量測")
    print(f"整段 F0 標準差（僅供參考，含男女聲差）：{float(np.std(semitones)):.2f} 半音")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
