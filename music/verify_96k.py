#!/usr/bin/env python3
"""96k/192k 支持验证 (只测本副本, 不碰原仓库):

  - 96k: 混响 7 预设 (6 个本地预设 + v0.3.0 的录音棚) 脉冲 RT60,
    图示 EQ POP / 清澈人声 / 超重低音 / 全景环绕 / lofi / fivepone /
    ultra / rotate 的脉冲 + 和弦峰值/RMS, acdb1 叠加静音对照
    (v0.5.0 已证实: 96k 下 acdb1 叠加是 PEQ gain 0 → 静音, 不是 bypass)
  - 192k: 混响/lofi/ultra/mode-3 抽查, 图示 EQ 用 v0.4.0 推导表
    (gen_graphic_eq_192k.py; 手机 native 在 192k 时实际用 48k 表,
    推导表是"正确的 192k 实现"), SWS/VBS 为静音 (v0.5.0 已证实是
    原生行为: set_sample_rate 直乘索引、无 fallback)
  - 48k 回归: 用 --root 指原仓库或副本分别跑, 再比对 JSON
    (本脚本只跑一遍; 回归比对见 verify_96k_compare.py 的做法,
    即两次运行后比 peak/RMS/max_abs_diff)

RT60 用 verify_all.py 同款 Schroeder EDC (-5..-35 dB 直线拟合外推)。
混响 RT60 用 ReverbEffect 本体直接测 (total_gain 标量, 不过动态段),
和弦用 vivo_effects.apply_effect 全链 (压缩器 + 平滑音量) 测。

用法:
  python3 verify_96k.py --root . --out /tmp/verification_96k.json
  python3 verify_96k.py --root /home/hatch/workspace/vivo-algorithms/music \
      --out /tmp/verification_48k_orig.json --only-48k-regression
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def impulse(n, amp=0.5):
    x = np.zeros((n, 2))
    x[0] = amp
    return x


def chord(n, sr, amp=0.15):
    t = np.arange(n) / sr
    s = np.zeros(n)
    for f in (440.0, 554.37, 659.25, 880.0):
        s += np.sin(2 * np.pi * f * t)
    s *= amp
    return np.repeat(s[:, None], 2, axis=1)


def rt60_edc(x, sr):
    """Schroeder EDC, -5..-35 dB 直线拟合外推 RT60; 尾太短则返回 None."""
    e = np.mean(x ** 2, axis=1)
    edc = np.cumsum(e[::-1])[::-1]
    edc /= edc[0] + 1e-30
    db = 10 * np.log10(edc + 1e-30)
    t = np.arange(len(db)) / sr
    i5 = int(np.argmax(db <= -5))
    i35 = int(np.argmax(db <= -35))
    if i5 == 0 or i35 <= i5:
        return None
    a, _ = np.polyfit(t[i5:i35], db[i5:i35], 1)
    if a >= 0:
        return None
    return float(-60.0 / a)


def metrics(out):
    peak = float(np.max(np.abs(out)))
    rms = float(np.sqrt(np.mean(out ** 2)))
    return dict(peak=round(peak, 6), rms=round(rms, 6),
                clipped=int(np.sum(np.abs(out) >= 1.0)))


def main(argv=None):
    ap = argparse.ArgumentParser(description="vivo 音乐 96k/192k 支持验证")
    ap.add_argument("--root", default=".",
                    help="被测 music 目录 (副本或原仓库)")
    ap.add_argument("--out", required=True, help="写 JSON 结果的路径")
    ap.add_argument("--only-48k-regression", action="store_true",
                    help="只跑 48k 回归子集 (音乐厅/流行/人声/低音/环绕/FFT 三件)")
    ap.add_argument("--allow-missing-fft-tables", action="store_true",
                    help="fft_tables.npz 缺失时 (CI 里没有 .so, 生成不了), "
                         "把依赖它的用例 (fivepone/rotate/hifi) 记为 "
                         "skipped 而不是 error; 本地有表时此开关无效")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    import vivo_effects  # noqa: E402
    import reverb_presets  # noqa: E402
    import eq as eq_mod  # noqa: E402

    # FFT 系数表 (fivepone/rotate/ultra 用) 是二进制文件, 不在仓库里;
    # CI 里没有 .so, 生成不了, 缺表时相关用例只能跳过 (见 --allow-...)。
    fft_tables_ok = (root / "fft_tables.npz").exists()
    fft_skipped = {"skipped": "fft_tables.npz not available (binary table "
                              "not in repo; regenerate with "
                              "extract_fft_tables.py from your own "
                              "libvivomusicvafx.so)"}

    res = {"root": str(root), "cases": {}}
    t_all = time.time()

    def run_96k_reverb():
        sr = 96000
        n = int(2.5 * sr)
        imp = impulse(n)
        ch = chord(int(1.5 * sr), sr)
        for preset in ("ktv", "concert", "bathroom", "concert_hall",
                       "gym", "library", "studio"):
            t0 = time.time()
            fx = reverb_presets.ReverbEffect(preset, sample_rate=sr,
                                             total_gain=True)
            out = fx.process(imp)
            m = metrics(out)
            m["rt60_s"] = rt60_edc(out, sr)
            # 和弦走全链 (压缩器 + 平滑音量)
            effect = vivo_effects.resolve_effect(preset)
            out_c, _d, _tg = vivo_effects.apply_effect(effect, ch, sr)
            m["chord"] = metrics(out_c)
            m["seconds"] = round(time.time() - t0, 1)
            res["cases"][f"reverb96k:{preset}"] = m
            print(f"reverb 96k {preset}: RT60={m['rt60_s']}, "
                  f"peak={m['peak']}, rms={m['rms']}, chord={m['chord']}",
                  flush=True)

    def run_96k_chain():
        sr = 96000
        ch = chord(int(1.5 * sr), sr)
        imp = impulse(int(2.5 * sr))
        for key in ("eq_pop", "voice", "bass", "surround", "vinyl",
                    "fivepone", "rotate", "hifi"):
            if key in ("fivepone", "rotate", "hifi") and not fft_tables_ok \
                    and args.allow_missing_fft_tables:
                res["cases"][f"chain96k:{key}"] = dict(fft_skipped)
                print(f"chain 96k {key}: SKIPPED (no fft_tables.npz)",
                      flush=True)
                continue
            t0 = time.time()
            effect = vivo_effects.resolve_effect(key)
            try:
                out, desc, _tg = vivo_effects.apply_effect(effect, ch, sr)
                m = metrics(out)
                out_i, _d2, _tg2 = vivo_effects.apply_effect(
                    effect, imp, sr)
                mi = metrics(out_i)
                m["impulse_peak"] = mi["peak"]
                m["impulse_rms"] = mi["rms"]
                if key == "rotate":
                    m["seconds_per_circle"] = desc.get(
                        "seconds_per_circle_as_read")
                if key == "hifi":
                    m["ultra"] = {k: desc.get(k) for k in
                                  ("bin6000_init", "rise_div", "fall_div")}
                if key == "surround":
                    m["crossfeed_delay"] = desc.get(
                        "crossfeed_delay_samples")
                m["seconds"] = round(time.time() - t0, 1)
                res["cases"][f"chain96k:{key}"] = m
                print(f"chain 96k {key}: {m}", flush=True)
            except Exception as e:  # noqa: BLE001 - 验证如实记录失败
                res["cases"][f"chain96k:{key}"] = {"error": repr(e)}
                print(f"chain 96k {key}: ERROR {e!r}", flush=True)

    def run_96k_eq_spot():
        # 图示 EQ POP 在 96k 下确实用 96k 表 (系数与 48k 不同), 且
        # 1kHz 正弦稳态增益与 48k 同量级; 人声 mode-3 用 B 表。
        sr = 96000
        eq96 = eq_mod.graphic_eq_for_preset("POP", sample_rate=sr)
        eq48 = eq_mod.graphic_eq_for_preset("POP", sample_rate=48000)
        same = eq96.coeffs == eq48.coeffs
        out = {}
        for f in (1000.0, 8000.0, 125.0):
            n = sr  # 1 s
            t = np.arange(n) / sr
            s = 0.3 * np.sin(2 * np.pi * f * t)
            sig = np.repeat(s[:, None], 2, axis=1)
            y = eq_mod.graphic_eq_for_preset(
                "POP", sample_rate=sr).process(sig)
            steady = y[int(0.5 * sr):, 0]
            out[f"{int(f)}Hz_gain"] = round(
                float(np.sqrt(np.mean(steady ** 2)) / 0.3 * np.sqrt(2)), 4)
        res["cases"]["eq96k:POP"] = dict(
            coeffs_same_as_48k=same, overall_gain=eq96.overall_gain,
            sine_gains=out)
        print(f"eq 96k POP: coeffs_same_as_48k={same}, "
              f"overall_gain={eq96.overall_gain}, sine_gains={out}",
              flush=True)
        peq96 = eq_mod.ParamEQMode3(sample_rate=sr)
        res["cases"]["peq96k:voice"] = dict(
            table=peq96.table_name,
            active_segments=peq96.active_segments)
        print(f"peq 96k voice: table={peq96.table_name}, "
              f"active={peq96.active_segments}", flush=True)

    def run_96k_acdb1():
        sr = 96000
        ch = chord(int(1.5 * sr), sr)
        fx0 = reverb_presets.ReverbEffect("concert_hall", sample_rate=sr,
                                          total_gain=True)
        out0 = fx0.process(ch)
        fx1 = reverb_presets.ReverbEffect("concert_hall", sample_rate=sr,
                                          acdb1=3, total_gain=True)
        out1 = fx1.process(ch)
        d = fx1.describe()
        res["cases"]["acdb1_96k"] = dict(
            overlay=d.get("peq_overlay"),
            max_abs_diff_0_vs_3=float(np.max(np.abs(out0 - out1))),
            peak_0=metrics(out0)["peak"], peak_3=metrics(out1)["peak"],
            # v0.5.0 已证实: 96k 下 acdb1 叠加不是 bypass, 而是 PEQ
            # gain 0 → 静音 (update_parameter 0x1273f0, 无 fallback)。
            silent_as_native=(metrics(out1)["peak"] == 0.0
                              and (d.get("peq_overlay") or {}).get("overlay")
                              == "applied_zero_gain_silence"))
        print(f"acdb1 96k: overlay={d.get('peq_overlay')}, "
              f"max|diff|={res['cases']['acdb1_96k']['max_abs_diff_0_vs_3']}",
              flush=True)
        # 48k 对照: acdb1=3 应叠加 (输出不同)
        sr48 = 48000
        ch48 = chord(int(1.5 * sr48), sr48)
        a0 = reverb_presets.ReverbEffect(
            "concert_hall", sample_rate=sr48, total_gain=True).process(ch48)
        a1 = reverb_presets.ReverbEffect(
            "concert_hall", sample_rate=sr48, acdb1=3,
            total_gain=True).process(ch48)
        res["cases"]["acdb1_48k_control"] = dict(
            overlay=reverb_presets.ReverbEffect(
                "concert_hall", sample_rate=sr48, acdb1=3,
                total_gain=True).describe().get("peq_overlay"),
            max_abs_diff_0_vs_3=float(np.max(np.abs(a0 - a1))))
        print(f"acdb1 48k 对照: "
              f"max|diff|={res['cases']['acdb1_48k_control']['max_abs_diff_0_vs_3']}",
              flush=True)

    def run_192k():
        sr = 192000
        imp = impulse(int(2.5 * sr))
        ch = chord(int(1.5 * sr), sr)
        fx = reverb_presets.ReverbEffect("concert_hall", sample_rate=sr,
                                         total_gain=True)
        out = fx.process(imp)
        res["cases"]["reverb192k:concert_hall"] = dict(
            **metrics(out), rt60_s=rt60_edc(out, sr))
        print(f"reverb 192k hall: {res['cases']['reverb192k:concert_hall']}",
              flush=True)
        for key in ("vinyl", "hifi", "voice"):
            if key == "hifi" and not fft_tables_ok \
                    and args.allow_missing_fft_tables:
                res["cases"][f"chain192k:{key}"] = dict(fft_skipped)
                print(f"chain 192k {key}: SKIPPED (no fft_tables.npz)",
                      flush=True)
                continue
            effect = vivo_effects.resolve_effect(key)
            out_c, desc, _tg = vivo_effects.apply_effect(effect, ch, sr)
            m = metrics(out_c)
            if key == "hifi":
                m["ultra"] = {k: desc.get(k) for k in
                              ("bin6000_init", "rise_div", "fall_div")}
            if key == "voice":
                m["table"] = desc.get("table")
            res["cases"][f"chain192k:{key}"] = m
            print(f"chain 192k {key}: {m}", flush=True)
        # 图示 EQ 192k 用 v0.4.0 推导表 (不再拒绝): POP 正弦稳态增益
        # 应与 48k 同量级, 且系数与 48k 表不同 (不是拿 48k 表冒充)。
        # 注意: 手机 native 在 192k 时实际用 48k 表 (分发器把
        # SampleRateType 3 落到 48k 分支), 推导表是"正确的 192k 实现",
        # 不复现原生 192k 音色; 这里只验推导表本身的行为。
        eq192 = eq_mod.graphic_eq_for_preset("POP", sample_rate=sr)
        eq48 = eq_mod.graphic_eq_for_preset("POP", sample_rate=48000)
        out192 = {}
        for f in (1000.0, 8000.0, 125.0):
            n = sr
            t = np.arange(n) / sr
            s = 0.3 * np.sin(2 * np.pi * f * t)
            sig = np.repeat(s[:, None], 2, axis=1)
            y = eq_mod.graphic_eq_for_preset(
                "POP", sample_rate=sr).process(sig)
            steady = y[int(0.5 * sr):, 0]
            out192[f"{int(f)}Hz_gain"] = round(
                float(np.sqrt(np.mean(steady ** 2)) / 0.3 * np.sqrt(2)), 4)
        res["cases"]["eq192k:POP"] = dict(
            table_source=eq192.describe()["table_source"],
            coeffs_same_as_48k=(eq192.coeffs == eq48.coeffs),
            overall_gain=eq192.overall_gain,
            sine_gains=out192)
        print(f"eq 192k POP: table_source={eq192.describe()['table_source']}, "
              f"coeffs_same_as_48k={eq192.coeffs == eq48.coeffs}, "
              f"sine_gains={out192}", flush=True)
        # v0.5.0 --eq-192k native: 192k 时用 48k 表 (复现手机原生行为)。
        # 链路级对照: 同一段和弦, native 模式输出应与 48k 表输出逐采样
        # 相同 (max|diff| = 0, 压缩器是按采样数分块, 与采样率标签无关),
        # derived 模式应不同 (推导表系数与 48k 表不同)。
        ch192 = chord(int(1.5 * sr), sr)
        effect_pop = vivo_effects.resolve_effect("eq_pop")
        out_nat, desc_nat, _tg = vivo_effects.apply_effect(
            effect_pop, ch192, sr, eq_192k="native")
        out_der, desc_der, _tg2 = vivo_effects.apply_effect(
            effect_pop, ch192, sr, eq_192k="derived")
        out_48k, _d48, _tg48 = vivo_effects.apply_effect(
            effect_pop, ch192, 48000)
        eq192n = eq_mod.graphic_eq_for_preset(
            "POP", sample_rate=sr, eq_192k="native")
        res["cases"]["eq192k:native"] = dict(
            table_source_native=desc_nat.get("table_source"),
            table_source_derived=desc_der.get("table_source"),
            coeffs_native_eq_48k=(eq192n.coeffs == eq48.coeffs),
            coeffs_derived_eq_48k=(eq192.coeffs == eq48.coeffs),
            max_abs_diff_native_vs_48k_chain=float(
                np.max(np.abs(out_nat - out_48k))),
            max_abs_diff_derived_vs_48k_chain=float(
                np.max(np.abs(out_der - out_48k))))
        print(f"eq 192k native: coeffs_native_eq_48k="
              f"{res['cases']['eq192k:native']['coeffs_native_eq_48k']}, "
              f"max|diff| native vs 48k chain="
              f"{res['cases']['eq192k:native']['max_abs_diff_native_vs_48k_chain']}, "
              f"derived vs 48k chain="
              f"{res['cases']['eq192k:native']['max_abs_diff_derived_vs_48k_chain']}",
              flush=True)
        # SWS/VBS 192k 全零表 -> 静音 (v0.5.0 已证实是原生行为:
        # set_sample_rate 直乘索引、无 fallback, 见 sws.py/vbs.py 注释)
        for key in ("surround", "bass"):
            effect = vivo_effects.resolve_effect(key)
            out_c, desc, _tg = vivo_effects.apply_effect(effect, ch, sr)
            res["cases"][f"chain192k:{key}"] = dict(
                **metrics(out_c),
                tables_all_zero=desc.get("tables_all_zero"))
            print(f"chain 192k {key}: "
                  f"{res['cases'][f'chain192k:{key}']}", flush=True)
        # v0.5.0: acdb1 叠加在 192k 下也是 PEQ gain 0 → 静音 (与 96k 同理,
        # update_parameter 0x1273f0 无 fallback), 不是 bypass。
        fx192 = reverb_presets.ReverbEffect(
            "concert_hall", sample_rate=sr, acdb1=3, total_gain=True)
        out192a = fx192.process(ch)
        d192 = fx192.describe()
        res["cases"]["acdb1_192k"] = dict(
            overlay=d192.get("peq_overlay"),
            peak_3=metrics(out192a)["peak"],
            silent_as_native=(metrics(out192a)["peak"] == 0.0
                              and (d192.get("peq_overlay") or {}).get(
                                  "overlay") == "applied_zero_gain_silence"))
        print(f"acdb1 192k: overlay={d192.get('peq_overlay')}, "
              f"peak_3={res['cases']['acdb1_192k']['peak_3']}", flush=True)

    def run_48k_regression():
        sr = 48000
        ch = chord(int(1.5 * sr), sr)
        imp = impulse(int(4 * sr))
        for key in ("concert_hall", "eq_pop", "voice", "bass", "surround",
                    "fivepone", "rotate", "hifi"):
            if key in ("fivepone", "rotate", "hifi") and not fft_tables_ok \
                    and args.allow_missing_fft_tables:
                res["cases"][f"regression48k:{key}"] = dict(fft_skipped)
                print(f"regression 48k {key}: SKIPPED (no fft_tables.npz)",
                      flush=True)
                continue
            effect = vivo_effects.resolve_effect(key)
            out, _d, _tg = vivo_effects.apply_effect(effect, ch, sr)
            m = metrics(out)
            if key == "concert_hall":
                out_i = reverb_presets.ReverbEffect(
                    "concert_hall", sample_rate=sr,
                    total_gain=True).process(imp)
                m["rt60_s"] = rt60_edc(out_i, sr)
            res["cases"][f"regression48k:{key}"] = m
            print(f"regression 48k {key}: {m}", flush=True)

    if args.only_48k_regression:
        run_48k_regression()
    else:
        run_96k_reverb()
        run_96k_chain()
        run_96k_eq_spot()
        run_96k_acdb1()
        run_192k()
        run_48k_regression()
    res["total_seconds"] = round(time.time() - t_all, 1)
    Path(args.out).write_text(
        json.dumps(res, indent=2, ensure_ascii=False))
    print(f"done in {res['total_seconds']} s -> {args.out}")


if __name__ == "__main__":
    main()
