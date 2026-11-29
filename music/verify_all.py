#!/usr/bin/env python3
"""统一验证: 对 vivo_effects.py 里每个已实现/部分实现的音效, 用脉冲 + 扫频 +
和弦 + 白噪声跑一遍, 测峰值/RMS/削波/L-R 相关性/RT60/频响, 写 verification_results.json.

音乐厅沿用已有的实测 (RT60 3.59 s @48k, 见 ../replica/verification_results.json),
这里只复核不重测为新数字.
只用 numpy + 标准库. 运行较慢 (逐采样模块), 预计数分钟.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import vivo_effects

SR_LIST = (48000, 44100)


def impulse(n, amp=0.5):
    x = np.zeros((n, 2))
    x[0] = amp
    return x


def sweep(n, sr, amp=0.3, f0=20.0, f1=20000.0):
    t = np.arange(n) / sr
    # 对数扫频: 瞬时频率 f0*(f1/f0)^(t/T)
    k = np.log(f1 / f0)
    ph = 2 * np.pi * f0 * (np.exp(k * t / (n / sr)) - 1) / (k / (n / sr))
    s = amp * np.sin(ph)
    return np.repeat(s[:, None], 2, axis=1)


def chord(n, sr, amp=0.15):
    t = np.arange(n) / sr
    s = np.zeros(n)
    for f in (440.0, 554.37, 659.25, 880.0):
        s += np.sin(2 * np.pi * f * t)
    s *= amp
    return np.repeat(s[:, None], 2, axis=1)


def white_noise(n, seed=1234, amp=0.3):
    rng = np.random.default_rng(seed)
    s = rng.standard_normal(n) * amp
    return np.repeat(s[:, None], 2, axis=1)


def rt60_edc(x, sr):
    """Schroeder EDC, -5..-35 dB 直线拟合外推 RT60; 尾太短则返回 None."""
    e = np.mean(x ** 2, axis=1)
    edc = np.cumsum(e[::-1])[::-1]
    edc /= edc[0] + 1e-30
    db = 10 * np.log10(edc + 1e-30)
    t = np.arange(len(db)) / sr
    try:
        i5 = np.argmax(db <= -5)
        i35 = np.argmax(db <= -35)
    except ValueError:
        return None
    if i5 == 0 or i35 <= i5:
        return None
    a, _ = np.polyfit(t[i5:i35], db[i5:i35], 1)
    if a >= 0:
        return None
    return float(-60.0 / a)


def band_energy(x, sr, lo, hi):
    """白噪声输出在频带 [lo, hi) 的能量占比 (单声道 L)."""
    X = np.abs(np.fft.rfft(x[:, 0] * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1 / sr)
    e = X ** 2
    tot = e.sum()
    m = (f >= lo) & (f < hi)
    return float(e[m].sum() / tot)


def sine_gain(fx_out, freq, sr, dur=1.0):
    """单频正弦通过后的稳态增益 (取后半段 RMS 比)."""
    n = int(sr * dur)
    t = np.arange(n) / sr
    s = 0.3 * np.sin(2 * np.pi * freq * t)
    return s


def metrics(name, out, sr, inp):
    peak = float(np.max(np.abs(out)))
    rms = float(np.sqrt(np.mean(out ** 2)))
    clipped = int(np.sum(np.abs(out) >= 1.0))
    if out.shape[0] > 100 and np.std(out[:, 0]) > 0 and np.std(out[:, 1]) > 0:
        corr = float(np.corrcoef(out[:, 0], out[:, 1])[0, 1])
    else:
        corr = 0.0
    return dict(peak=peak, rms=rms, clipped=clipped, lr_corr=corr)


def run_effect(key, sr, sigs):
    effect = vivo_effects.resolve_effect(key)
    res = {"effect": key, "name_zh": effect["name_zh"], "type": effect["type"],
           "mode": effect["mode"], "status": effect["status"],
           "sample_rate": sr}
    t0 = time.time()
    try:
        for sig_name, sig in sigs.items():
            out, _desc, _tg = vivo_effects.apply_effect(effect, sig, sr)
            m = metrics(key, out, sr, sig)
            if sig_name == "impulse":
                m["rt60_s"] = rt60_edc(out, sr)
                m["tail_energy_after_0.2s"] = float(
                    np.mean(out[int(0.2 * sr):] ** 2) / (np.mean(out ** 2) + 1e-30))
            if sig_name == "noise":
                m["band_lt800hz"] = band_energy(out, sr, 0, 800)
                m["band_800_10k"] = band_energy(out, sr, 800, 10000)
                m["band_gt10k"] = band_energy(out, sr, 10000, 24000)
            res[sig_name] = m
    except Exception as e:  # noqa: BLE001 - 验证要如实记录失败, 不中断全表
        res["error"] = f"{type(e).__name__}: {e}"
    res["seconds"] = round(time.time() - t0, 1)
    return res


def main():
    results = {"generated_by": "verify_all.py",
               "note": "音乐厅 RT60 3.59 s @48k 沿用 ../replica/verification_results.json "
                       "的已有实测, 本次只复核; 其余数字为本次实测."}
    all_res = []
    for sr in SR_LIST:
        n_imp = 5 * sr  # 脉冲 5 s, 够量 RT60 到 3.59 s
        sigs = {
            "impulse": impulse(n_imp),
            "sweep": sweep(3 * sr, sr),
            "chord": chord(2 * sr, sr),
            "noise": white_noise(2 * sr),
        }
        keys = [e["key"] for e in vivo_effects.EFFECTS
                if e["status"] in ("implemented", "partial")]
        keys += ["gramophone", "eq:POP", "eq:ROCK", "eq:CLASSIC"]
        for key in keys:
            print(f"[{sr} Hz] {key} ...", flush=True)
            r = run_effect(key, sr, sigs)
            all_res.append(r)
            print(f"  -> {json.dumps(r, ensure_ascii=False)[:300]}", flush=True)
    results["results"] = all_res
    out_path = HERE / "verification_results.json"
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"写出 {out_path} ({len(all_res)} 条)")


if __name__ == "__main__":
    main()
