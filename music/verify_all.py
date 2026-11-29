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


def test_dynamics():
    """v0.2.0 新增: 压缩器 + 平滑音量专项测试 (见 music/dynamics.py)。
    返回 dict, 全部用断言式数值记录 (不只打印 pass/fail)。"""
    import dynamics as dyn
    res = {}
    sr = 48000
    t = np.arange(sr) / sr

    # 1. 前视延迟: 脉冲应在 1920 采样处出现
    x = np.zeros((sr, 2))
    x[0] = 0.5
    y = dyn.Compressor(volume_q13=0x2000).process(x)
    idx = int(np.argmax(np.abs(y[:, 0]) > 1e-6))
    res["delay_impulse_at"] = idx
    res["delay_expected"] = dyn.DRC_DELAY

    # 2. 限幅: mode 5 体积 (0x2000) 下满幅正弦, 稳态峰值应被压到约 0.91
    s = 0.99 * np.sin(2 * np.pi * 440 * t)
    xin = np.repeat(s[:, None], 2, axis=1)
    y5 = dyn.Compressor(volume_q13=0x2000).process(xin)
    res["limiter_mode5_fullscale_peak"] = float(np.max(np.abs(y5[sr // 2:])))
    # 3. mode 4 (0x1980) 满幅正弦: 限幅分支走不到, 峰值 ~0.99*0.797
    y4 = dyn.Compressor(volume_q13=0x1980).process(xin)
    res["no_limiter_mode4_fullscale_peak"] = float(np.max(np.abs(y4[sr // 2:])))
    # 4. 小信号直通: 1e-5 正弦 (均值 > 2, 门开), 稳态比值 ~1.0
    s = 1e-5 * np.sin(2 * np.pi * 440 * t)
    xin = np.repeat(s[:, None], 2, axis=1)
    yq = dyn.Compressor(volume_q13=0x2000).process(xin)
    res["small_signal_ratio"] = float(np.max(np.abs(yq[sr // 2:]))) / 1e-5
    # 5. 门: 均值 < 2 的极小信号 (-110 dBFS 量级) 被压 (整数死区, 见 dynamics.py)
    s = 1e-6 * np.sin(2 * np.pi * 440 * t)
    xin = np.repeat(s[:, None], 2, axis=1)
    yg = dyn.Compressor(volume_q13=0x2000).process(xin)
    res["gate_tiny_signal_ratio"] = float(np.max(np.abs(yg[sr // 2:]))) / 1e-6
    # 6. 增益恢复: 大信号爆音后接静音, 再接中信号, 增益应回到音量值
    burst = np.concatenate([
        0.9 * np.sin(2 * np.pi * 440 * t[:sr // 2]),
        np.zeros(sr // 4),
        0.3 * np.sin(2 * np.pi * 440 * t[:sr // 4]),
    ])
    xin = np.repeat(burst[:, None], 2, axis=1)
    yb = dyn.Compressor(volume_q13=0x1980).process(xin)
    tail = yb[int(0.9 * sr):]
    res["recovery_tail_peak"] = float(np.max(np.abs(tail)))
    res["recovery_tail_expected"] = 0.3 * 0x1980 / 8192
    # 7. 平滑音量淡入: 常数 0.5, 首采样 0, 约 2000 采样后到稳态
    xin24 = (np.full((sr, 2), 0.5) * (1 << 23)).astype(np.int32)
    ol, orr = dyn._process_stereo(dyn.SmoothVolume(), xin24[:, 0], xin24[:, 1])
    o = ol.astype(np.float64) / (1 << 23)
    res["smooth_first_sample"] = float(o[0])
    res["smooth_at_100"] = float(o[100])
    res["smooth_at_2000"] = float(o[2000])
    # 8. 平滑音量切换: on_parameter_change 后淡出再淡入 (状态机 6->5->4->3->2)
    sv = dyn.SmoothVolume()
    sv.cur = 8192  # 假设已稳态
    sv.on_parameter_change()
    res["switch_state_after_trigger"] = sv.state
    res["switch_target_after_trigger"] = sv.target
    for _ in range(4):  # 4 块: 6->5->4->3->2, 到 2 时恢复目标音量
        sv.tick_block()
    res["switch_state_after_4_blocks"] = sv.state
    res["switch_target_after_4_blocks"] = sv.target
    # 9. 全链路对照: 音乐厅 dynamics 开/关的峰值 (开不应无故变大)
    sig = chord(2 * sr, sr)
    eff = vivo_effects.resolve_effect("音乐厅")
    out_on, _, _ = vivo_effects.apply_effect(eff, sig, sr, dynamics=True, smooth=True)
    out_off, _, _ = vivo_effects.apply_effect(eff, sig, sr, dynamics=False)
    res["hall_peak_dynamics_on"] = float(np.max(np.abs(out_on)))
    res["hall_peak_dynamics_off"] = float(np.max(np.abs(out_off)))
    res["hall_rms_dynamics_on"] = float(np.sqrt(np.mean(out_on ** 2)))
    res["hall_rms_dynamics_off"] = float(np.sqrt(np.mean(out_off ** 2)))
    eff_ktv = vivo_effects.resolve_effect("KTV")
    out_ktv, _, _ = vivo_effects.apply_effect(eff_ktv, sig, sr, dynamics=True, smooth=True)
    res["ktv_peak_dynamics_on"] = float(np.max(np.abs(out_ktv)))
    res["ktv_clipped_dynamics_on"] = int(np.sum(np.abs(out_ktv) >= 1.0))
    return res


def main():
    results = {"generated_by": "verify_all.py",
               "note": "音乐厅 RT60 3.59 s @48k 沿用 ../replica/verification_results.json "
                       "的已有实测, 本次只复核; 其余数字为本次实测."
                       "v0.2.0 起链路默认过压缩器 + 平滑音量 (见 dynamics.py), "
                       "32 条音效数字为 dynamics 开的实测。"}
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

    # --- v0.2.0: 压缩器 + 平滑音量专项 ---
    print("=== dynamics (v0.2.0) ===", flush=True)
    dyn_res = test_dynamics()
    checks = {
        "delay_ok": dyn_res["delay_impulse_at"] == dyn_res["delay_expected"],
        "limiter_ok": 0.88 < dyn_res["limiter_mode5_fullscale_peak"] < 0.93,
        "no_limiter_ok": 0.77 < dyn_res["no_limiter_mode4_fullscale_peak"] < 0.81,
        "small_signal_ok": 0.95 < dyn_res["small_signal_ratio"] < 1.05,
        "gate_ok": dyn_res["gate_tiny_signal_ratio"] < 0.5,
        "recovery_ok": abs(dyn_res["recovery_tail_peak"]
                           - dyn_res["recovery_tail_expected"]) < 0.02,
        "fade_ok": (dyn_res["smooth_first_sample"] == 0.0
                    and 0.2 < dyn_res["smooth_at_100"] < 0.35
                    and 0.49 < dyn_res["smooth_at_2000"] <= 0.5),
        "switch_ok": (dyn_res["switch_state_after_trigger"] == 6
                      and dyn_res["switch_target_after_trigger"] == 0
                      and dyn_res["switch_state_after_4_blocks"] == 2
                      and dyn_res["switch_target_after_4_blocks"] == 0x2000),
        "hall_peak_ok": dyn_res["hall_peak_dynamics_on"] <= dyn_res["hall_peak_dynamics_off"] * 1.02,
    }
    dyn_res["checks"] = checks
    dyn_res["all_ok"] = all(checks.values())
    results["dynamics"] = dyn_res
    for k, v in dyn_res.items():
        print(f"  {k}: {v}", flush=True)
    print(f"  dynamics checks: {sum(checks.values())}/{len(checks)}", flush=True)

    out_path = HERE / "verification_results.json"
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"写出 {out_path} ({len(all_res)} 条)")
    if not dyn_res["all_ok"]:
        print("注意: dynamics 专项有未通过项, 见上面 checks")
        sys.exit(1)


if __name__ == "__main__":
    main()
