"""量測一段口播音訊的音高起伏（F0 變異），作為播音是否平淡的客觀指標。

用法：
    python3 scripts/measure_narration_prosody.py <音訊檔或影片檔> [開始秒] [結束秒]

方法：ffmpeg 取單聲道 16kHz，逐 50ms 幀做自相關估 F0（70–350 Hz，
中文口播的典型基頻範圍），只統計有聲幀（RMS 高於底噪），再以半音為單位
計算 F0 的標準差與 P10–P90 區間。平淡的播音 F0 標準差小（約 1.5–2.5 st），
有抑揚頓挫的播音明顯較大（約 3–5 st）。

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


def split_window_medians_adaptive(medians):
    """把 3 秒窗的音高中位數用 1D 2-means 分成兩群（補充量測）。

    固定 160Hz 分群是驗收指標（不改），但男聲 Wavenet-B 的中位音高常落
    在 160Hz 附近，第四輪男聲窗只有 137、女聲窗 461，明顯失衡——大量男聲窗
    被誤歸女聲群，男聲標準差會被截斷低估。這個補充分群用資料本身的雙峰
    找分界，只用來判斷「D 方案是否真的有效、還是量測把改善吃掉了」，
    不取代 160Hz 的驗收數字。回傳 [(中心 Hz, 窗數, 句間標準差 st), ...]。
    """
    values = sorted(float(v) for v in medians if v and v > 0)
    if len(values) < 10:
        return []
    low = values[len(values) // 10]
    high = values[len(values) * 9 // 10]
    if high - low < 20:
        return []
    c_low, c_high = low, high
    for _ in range(50):
        group_low = [v for v in values if abs(v - c_low) <= abs(v - c_high)]
        group_high = [v for v in values if abs(v - c_low) > abs(v - c_high)]
        if not group_low or not group_high:
            return []
        new_low = sum(group_low) / len(group_low)
        new_high = sum(group_high) / len(group_high)
        if abs(new_low - c_low) < 0.01 and abs(new_high - c_high) < 0.01:
            c_low, c_high = new_low, new_high
            break
        c_low, c_high = new_low, new_high
    overall_median = float(np.median(values))
    out = []
    for center, group in ((c_low, group_low), (c_high, group_high)):
        if len(group) >= 5:
            arr = np.array([12 * math.log2(v / overall_median) for v in group])
            out.append((round(float(center), 1), len(group), round(float(np.std(arr)), 2)))
    return out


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
    for begin in range(0, len(f0) - window_frames, window_frames // 2):
        seg = f0[begin:begin + window_frames]
        seg_voiced = seg[(seg > 0)]
        if len(seg_voiced) < 40:
            continue
        seg_med = float(np.median(seg_voiced))
        key = "男聲" if seg_med < 160 else "女聲"
        groups[key].append(12 * math.log2(seg_med / median))
    for key, values in groups.items():
        if len(values) >= 5:
            arr = np.array(values)
            print(f"句間平均音高標準差（{key}，{len(values)} 窗）："
                  f"{float(np.std(arr)):.2f} 半音，"
                  f"P10–P90：{float(np.percentile(arr, 10)):.2f} ～ "
                  f"{float(np.percentile(arr, 90)):.2f} 半音")
    # 補充：資料驅動雙群分群（不取代上面 160Hz 的驗收數字）。
    window_medians = []
    for begin in range(0, len(f0) - window_frames, window_frames // 2):
        seg = f0[begin:begin + window_frames]
        seg_voiced = seg[(seg > 0)]
        if len(seg_voiced) >= 40:
            window_medians.append(float(np.median(seg_voiced)))
    for center, count, std in split_window_medians_adaptive(window_medians):
        print(f"句間平均音高標準差（自適應分群，中心 {center} Hz，{count} 窗）：{std:.2f} 半音")
    print(f"整段 F0 標準差（僅供參考，含男女聲差）：{float(np.std(semitones)):.2f} 半音")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
