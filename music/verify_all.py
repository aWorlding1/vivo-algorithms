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


def test_vinyl_gramophone():
    """v0.4.0 新增: 黑胶链路核查 (见 music/gramophone.py 模块头)。

    静态结论: 黑胶唱片 (type 102) 走 lofi (mode 8), gramophone_process
    是导出但零调用的死代码 (交叉引用六路全阴性)。这里用数值核对两点:
    (1) 统一入口里黑胶的 builder/param_string 确实是 lofi / "102;8;0;8";
    (2) 两条链在同一和弦上的输出确实不同 (lofi = 带限 + 噪声,
    gramophone = 过载 + 1 kHz 带通), 即它们是两条可区分的链,
    而黑胶用的是其中 lofi 那条。
    """
    import gramophone as gram_mod
    res = {}
    vinyl = vivo_effects.resolve_effect("黑胶唱片")
    res["vinyl_builder"] = vinyl["builder"]
    res["vinyl_param_string"] = vinyl["param_string"]
    res["vinyl_mode"] = vinyl["mode"]
    desc = gram_mod.Gramophone().describe()
    res["gramophone_vinyl_uses_gramophone"] = desc["vinyl_uses_gramophone"]
    res["gramophone_vinyl_chain"] = desc["vinyl_chain"]
    sr = 48000
    sig = chord(2 * sr, sr)
    out_v, _, _ = vivo_effects.apply_effect(vinyl, sig, sr, dynamics=False)
    out_g = gram_mod.Gramophone().process(sig)
    res["vinyl_chord_peak"] = float(np.max(np.abs(out_v)))
    res["vinyl_chord_rms"] = float(np.sqrt(np.mean(out_v ** 2)))
    res["gramophone_chord_peak"] = float(np.max(np.abs(out_g)))
    res["gramophone_chord_rms"] = float(np.sqrt(np.mean(out_g ** 2)))
    res["chains_max_abs_diff"] = float(np.max(np.abs(out_v - out_g)))
    # lofi 签名: 和弦基频 440-880 Hz 在 800 Hz-10 kHz 带通外, 应被大幅衰减;
    # gramophone 的过载 ×4 + 1 kHz 带通则把和弦顶到接近削波。
    res["vinyl_attenuates_chord"] = res["vinyl_chord_peak"] < 0.45
    checks = {
        "builder_is_lofi": res["vinyl_builder"] == "lofi",
        "param_string_ok": res["vinyl_param_string"] == "102;8;0;8",
        "mode_is_8": res["vinyl_mode"] == 8,
        "gramophone_dead_code": res["gramophone_vinyl_uses_gramophone"] is False,
        "chains_differ": res["chains_max_abs_diff"] > 0.1,
        "vinyl_attenuates_chord": bool(res["vinyl_attenuates_chord"]),
        "gramophone_louder": res["gramophone_chord_peak"] > res["vinyl_chord_peak"],
    }
    res["checks"] = checks
    res["all_ok"] = all(checks.values())
    return res


def test_graphic_eq_192k():
    """v0.4.0 新增: 192k 图示 EQ 推导表核查 (见 gen_graphic_eq_192k.py)。

    (1) 同一公式重算 44.1k/48k/96k 三张原表, 须与 .so 提取的表逐字相同
    (4650/4650 个 int32 系数); (2) 192k 块在 JSON 里且标注 derived;
    (3) 192k 块过 extract_graphic_eq.self_check (±15 dB 行在定义频率处,
    0 dB 行 0 dB, 容差 0.05 dB); (4) POP 在 192k 下的正弦稳态增益与
    48k 同量级; (5) 与手机原生行为的差别量化: native 在 192k 时实际用
    48k 表, 推导表是"正确的 192k 实现", 两者输出应不同 (记录 max|diff|)。
    """
    import eq as eq_mod
    import extract_graphic_eq as ex_mod
    import gen_graphic_eq_192k as gen_mod
    res = {}
    tables = eq_mod.load_graphic_eq_tables()
    regen = {}
    for sr in (44100, 48000, 96000):
        gen = gen_mod.table(sr)
        ref = tables["blocks"][str(sr)]["bands"]
        exact = sum(1 for b in range(10) for r in range(31) for c in range(5)
                    if gen[b][r][c] == ref[b][r][c])
        regen[str(sr)] = exact
    res["regen_exact_44100"] = regen["44100"]
    res["regen_exact_48000"] = regen["48000"]
    res["regen_exact_96000"] = regen["96000"]
    res["regen_total_exact"] = sum(regen.values())
    res["regen_total"] = 4650
    res["has_192k_block"] = "192000" in tables["blocks"]
    res["derived_note_present"] = "192000" in tables.get("derived_blocks", {})
    res["file_offset_192k_is_null"] = tables.get("file_offsets", {}).get("192000") is None
    # 192k 自检 (容差 0.05 dB, 与 extract_graphic_eq.self_check 同规则)
    fails = ex_mod.self_check({"blocks": {"192000": tables["blocks"]["192000"]}})
    res["self_check_failures_192k"] = fails
    # 段 0 在 DC 处的偏差 (f0 极低 + 192k 量化敏感, 见 gen 脚本注)
    b0 = tables["blocks"]["192000"]["bands"][0]
    res["band0_dc_db_plus15"] = round(ex_mod._hz_gain_db(b0[30], 192000, 0.0), 4)
    res["band0_dc_db_minus15"] = round(ex_mod._hz_gain_db(b0[0], 192000, 0.0), 4)
    # POP 正弦稳态增益: 192k 推导表 vs 48k 原表 (同方法, 应同量级)
    gains = {}
    for sr in (192000, 48000):
        for f in (1000.0, 8000.0, 125.0):
            n = sr
            t = np.arange(n) / sr
            s = 0.3 * np.sin(2 * np.pi * f * t)
            sig = np.repeat(s[:, None], 2, axis=1)
            y = eq_mod.graphic_eq_for_preset("POP", sample_rate=sr).process(sig)
            steady = y[int(0.5 * sr):, 0]
            gains[f"{sr}_{int(f)}Hz"] = round(
                float(np.sqrt(np.mean(steady ** 2)) / 0.3 * np.sqrt(2)), 4)
    res["sine_gains"] = gains
    res["sine_gain_ratios_192k_vs_48k"] = {
        f"{int(f)}Hz": round(gains[f"192000_{int(f)}Hz"] / gains[f"48000_{int(f)}Hz"], 4)
        for f in (1000.0, 8000.0, 125.0)}
    eq192 = eq_mod.graphic_eq_for_preset("POP", sample_rate=192000)
    res["table_source_192k"] = eq192.describe()["table_source"]
    # 与原生行为的差别: 192k 下用 48k 表 (手机实际做法) vs 推导表
    tables_native = json.loads(json.dumps(tables))
    tables_native["blocks"]["192000"] = tables_native["blocks"]["48000"]
    eq_native = eq_mod.GraphicEQ(sample_rate=192000, preset="POP",
                                 tables=tables_native)
    sr = 192000
    sig = chord(int(1.5 * sr), sr)
    out_derived = eq192.process(sig)
    out_native = eq_native.process(sig)
    res["derived_vs_native48k_max_abs_diff"] = float(
        np.max(np.abs(out_derived - out_native)))
    res["derived_vs_native48k_peak"] = (float(np.max(np.abs(out_derived))),
                                        float(np.max(np.abs(out_native))))
    checks = {
        "regen_exact": res["regen_total_exact"] == 4650,
        "has_192k_block": bool(res["has_192k_block"]),
        "derived_marked": bool(res["derived_note_present"])
                           and res["file_offset_192k_is_null"],
        "self_check_ok": res["self_check_failures_192k"] == [],
        "band0_dc_within_tol": (abs(res["band0_dc_db_plus15"] - 15.0) <= 0.05
                                and abs(res["band0_dc_db_minus15"] + 15.0) <= 0.05),
        "sine_gains_same_order": all(
            0.8 < res["sine_gain_ratios_192k_vs_48k"][k] < 1.25
            for k in res["sine_gain_ratios_192k_vs_48k"]),
        "derived_differs_from_native": res["derived_vs_native48k_max_abs_diff"] > 0.01,
    }
    res["checks"] = checks
    res["all_ok"] = all(checks.values())
    return res


def test_peq_overlay_fallback():
    """v0.5.0 新增: 96k/192k 参量 EQ 叠加 fallback 核查。

    静态结论 (Ghidra): update_parameter (0x1273f0) 在 mode ∉ {3,5} 且
    acdb[1] ∈ 1..22 时, 启用 PEQ (status=1) 并把 gain/系数从
    0x134aec + sr_type*0x2a48 + (acdb1-1)*0x1ec 原样拷入, sr_type
    直接乘、无钳制/fallback; 96k/192k 块全零 → gain 0、0 活跃段 →
    parameter_equalizer_process_stereo (0x11dac4) 输出恒 0 (静音,
    不是 bypass)。这里数值核对三点: (1) peq_overlay 在 96k/192k 下
    返回 ParamEQPreset (不是 None), gain 0、0 段; (2) 音乐厅 +
    acdb1=3 在 96k/192k 下输出峰值 0; (3) 48k 对照: 同样 acdb1=3
    输出非零、与 acdb1=0 不同 (叠加确实发生)。
    """
    import eq as eq_mod
    import reverb_presets as rev_mod
    res = {}
    for sr in (96000, 192000):
        peq, info = eq_mod.peq_overlay(3, sr)
        res[f"overlay_{sr}"] = info.get("overlay")
        res[f"peq_is_preset_{sr}"] = peq is not None
        res[f"peq_gain_{sr}"] = (peq.gain_l, peq.gain_r) if peq else None
        res[f"peq_segments_{sr}"] = ([len(s) for s in peq.segs]
                                     if peq else None)
        sig = chord(int(1.5 * sr), sr)
        out = rev_mod.ReverbEffect("concert_hall", sample_rate=sr,
                                   acdb1=3, total_gain=True).process(sig)
        res[f"hall_acdb1_peak_{sr}"] = float(np.max(np.abs(out)))
    # 48k 对照: acdb1=3 应叠加 (输出不同且非零)
    sr = 48000
    sig48 = chord(int(1.5 * sr), sr)
    a0 = rev_mod.ReverbEffect("concert_hall", sample_rate=sr,
                              total_gain=True).process(sig48)
    a1 = rev_mod.ReverbEffect("concert_hall", sample_rate=sr, acdb1=3,
                              total_gain=True).process(sig48)
    res["hall_acdb1_peak_48000"] = float(np.max(np.abs(a1)))
    res["hall_acdb1_vs_0_max_abs_diff_48000"] = float(
        np.max(np.abs(a0 - a1)))
    checks = {
        "overlay_is_zero_gain_silence_96k":
            res["overlay_96000"] == "applied_zero_gain_silence",
        "overlay_is_zero_gain_silence_192k":
            res["overlay_192000"] == "applied_zero_gain_silence",
        "peq_is_preset_96k": bool(res["peq_is_preset_96000"]),
        "peq_is_preset_192k": bool(res["peq_is_preset_192000"]),
        "peq_gain_zero_96k": res["peq_gain_96000"] == (0.0, 0.0),
        "peq_gain_zero_192k": res["peq_gain_192000"] == (0.0, 0.0),
        "peq_no_segments_96k": res["peq_segments_96000"] == [0, 0],
        "peq_no_segments_192k": res["peq_segments_192000"] == [0, 0],
        "hall_acdb1_silent_96k": res["hall_acdb1_peak_96000"] == 0.0,
        "hall_acdb1_silent_192k": res["hall_acdb1_peak_192000"] == 0.0,
        "hall_acdb1_audible_48k": res["hall_acdb1_peak_48000"] > 0.1,
        "hall_acdb1_changes_48k":
            res["hall_acdb1_vs_0_max_abs_diff_48000"] > 0.01,
    }
    res["checks"] = checks
    res["all_ok"] = all(checks.values())
    return res


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="vivo 音乐全部音效统一验证")
    ap.add_argument("--allow-missing-fft-tables", action="store_true",
                    help="fft_tables.npz 缺失时 (CI 里没有 .so, 生成不了), "
                         "把依赖它的音效 (fivepone/rotate/hifi) 记为 "
                         "skipped 而不是 error; 本地有表时此开关无效")
    args = ap.parse_args(argv)
    # FFT 系数表 (fivepone/rotate/ultra 用) 是二进制文件, 不在仓库里;
    # 缺表时相关音效跑不起来, 有开关就记 skipped, 没开关保持旧行为
    # (run_effect 把 FileNotFoundError 记为 error)。
    fft_tables_ok = (HERE / "fft_tables.npz").exists()
    fft_skipped = {"skipped": "fft_tables.npz not available (binary table "
                              "not in repo; regenerate with "
                              "extract_fft_tables.py from your own "
                              "libvivomusicvafx.so)"}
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
            if key in ("fivepone", "rotate", "hifi") and not fft_tables_ok \
                    and args.allow_missing_fft_tables:
                effect = vivo_effects.resolve_effect(key)
                r = {"effect": key, "name_zh": effect["name_zh"],
                     "type": effect["type"], "mode": effect["mode"],
                     "status": effect["status"], "sample_rate": sr,
                     "seconds": 0.0}
                r.update(fft_skipped)
                all_res.append(r)
                print(f"  -> SKIPPED (no fft_tables.npz)", flush=True)
                continue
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

    # --- v0.4.0: 黑胶链路 + 192k 图示 EQ 专项 ---
    print("=== vinyl + graphic EQ 192k (v0.4.0) ===", flush=True)
    vinyl_res = test_vinyl_gramophone()
    results["vinyl_gramophone"] = vinyl_res
    for k, v in vinyl_res.items():
        print(f"  vinyl: {k}: {v}", flush=True)
    eq192_res = test_graphic_eq_192k()
    results["graphic_eq_192k"] = eq192_res
    for k, v in eq192_res.items():
        print(f"  eq192k: {k}: {v}", flush=True)

    # --- v0.5.0: 96k/192k 参量 EQ 叠加 fallback 专项 ---
    print("=== peq overlay fallback (v0.5.0) ===", flush=True)
    peq_res = test_peq_overlay_fallback()
    results["peq_overlay_fallback"] = peq_res
    for k, v in peq_res.items():
        print(f"  peq_fb: {k}: {v}", flush=True)

    # 写出: 与已有的 verification_results.json 合并写入, 不覆盖别人
    # 的段 (v0.4.0 另一路 fivepone/rotate 的 verify_fft_fx.py 也写
    # 同一个文件, 键为 v040_tests / engine_self_check; 直接覆盖会
    # 丢掉那路的结果, 故这里只更新本脚本拥有的键)。
    out_path = HERE / "verification_results.json"
    merged = {}
    if out_path.exists():
        try:
            merged = json.loads(out_path.read_text(encoding="utf-8"))
            if not isinstance(merged, dict):
                merged = {}
        except (ValueError, OSError):
            merged = {}
    merged.update(results)
    out_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"写出 {out_path} ({len(all_res)} 条, 与已有内容合并)")
    if not dyn_res["all_ok"]:
        print("注意: dynamics 专项有未通过项, 见上面 checks")
        sys.exit(1)
    if not vinyl_res["all_ok"]:
        print("注意: 黑胶链路专项有未通过项, 见上面 checks")
        sys.exit(1)
    if not eq192_res["all_ok"]:
        print("注意: 192k 图示 EQ 专项有未通过项, 见上面 checks")
        sys.exit(1)
    if not peq_res["all_ok"]:
        print("注意: 参量 EQ 叠加 fallback 专项有未通过项, 见上面 checks")
        sys.exit(1)


if __name__ == "__main__":
    main()
