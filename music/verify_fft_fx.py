#!/usr/bin/env python3
"""Verify fft_fx.py (fivepone / ultra_freq / rotate) on synthetic signals.

Signals (all 48 kHz, stereo float64 in [-1, 1]):
  impulse: 1.0 at sample 0, 2 s of silence after.
  sweep:   log sweep 20 Hz -> 20 kHz, 3 s, 0.5 amplitude.
  chord:   220/277.18/329.63/440 Hz + 2nd harmonics, 3 s, 0.5 peak.

Metrics per module: peak / RMS / clipped count, L/R correlation,
impulse-response length (-60 dB), frequency-response change (gain at the
chord partials + sweep band gains), and for rotate the time-varying
behaviour (per-step L/R level and correlation, steps aligned to the
.c's step length: 79 blocks x 256 samples = 20224 samples = 0.421 s
@48k -- NOT the report's 80 blocks x 512 samples = 0.853 s).

Also an engine self-check: with fivepone T2=2+0j / T3=0 the module is
an identity (newL=XL, newR=XR), so an impulse must come back as a
single delayed impulse with amplitude ~1.0; same for rotate
with T1=T3=1, T2=T4=0 on a mono impulse (outL=outR=mid).
The delay is N samples (2 hops), not 1 hop: a frame's second half only
reaches the ready buffer after the NEXT block's OLA left-shift
(fivepone_process.c: OLA-add -> ready=OLA[:hop] -> memmove shift),
so an impulse at input[0] appears at output[N] (1024 fivepone,
512 rotate/ultra). The sweep band gains are measured after shifting
the output back by that latency, otherwise a chirp's STFT ratio is
meaningless (the delay shifts the instantaneous frequency).

Writes verification_results.json next to this script and prints a summary.
"""
import json
from pathlib import Path

import numpy as np

from fft_fx import Fivepone, Rotate, UltraFreq

SR = 48000
HERE = Path(__file__).parent

# 系数表查找: 仓库内 fft_tables.npz 是二进制文件, 被 .gitignore 排除,
# 故默认不在 vivo-algorithms/music/ 里; 回退到 replica-all 的一份
# (与 .so 字节相同, 见 extract_fft_tables.py)。缺表时与表相关的测试
# 跳过 (main() 里记 skipped), 不让整个验证失败。
TABLES_CANDIDATES = [
    HERE / "fft_tables.npz",
    Path("/home/hatch/workspace/rea-music-effects/replica-all/fft_tables.npz"),
]


def find_tables():
    for p in TABLES_CANDIDATES:
        if p.exists():
            return str(p)
    return None


# ---------------------------------------------------------------------------
# test signals
# ---------------------------------------------------------------------------
def make_impulse(seconds=2.0):
    n = int(seconds * SR)
    x = np.zeros((n, 2))
    x[0, :] = 1.0
    return x


def make_sweep(seconds=3.0, f0=20.0, f1=20000.0, amp=0.5):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    # log sweep phase: phi = 2*pi*f0*T/ln(f1/f0) * ((f1/f0)^(t/T) - 1)
    k = np.log(f1 / f0)
    phase = 2 * np.pi * f0 * seconds / k * (np.exp(k * t / seconds) - 1.0)
    s = amp * np.sin(phase)
    return np.stack([s, s], axis=1)


CHORD_FREQS = [220.0, 277.18, 329.63, 440.0, 554.37, 659.25]


def make_chord(seconds=4.0, amp=0.5):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    s = np.zeros(n)
    for f in CHORD_FREQS:
        s += np.sin(2 * np.pi * f * t)
        s += 0.5 * np.sin(2 * np.pi * 2 * f * t)
    s /= np.max(np.abs(s))
    s *= amp
    # slight stereo difference: R delayed by 3 samples + 0.9x (so L/R
    # correlation is high but not 1, and rotate has something to work on)
    r = np.concatenate([np.zeros(3), s[:-3]]) * 0.9
    return np.stack([s, r], axis=1)


# ---------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------
def lr_corr(x: np.ndarray) -> float:
    l, r = x[:, 0], x[:, 1]
    if np.std(l) == 0 or np.std(r) == 0:
        return float("nan")
    return float(np.corrcoef(l, r)[0, 1])


def basic_stats(x: np.ndarray) -> dict:
    peak = float(np.max(np.abs(x)))
    rms = float(np.sqrt(np.mean(x ** 2)))
    peak_sample = int(np.argmax(np.max(np.abs(x), axis=1)))
    # steady-state peak (after the first 0.5 s, i.e. past OLA startup)
    steady = x[int(0.5 * SR):]
    return {
        "peak": peak,
        "peak_sample": peak_sample,
        "peak_sample_s": round(peak_sample / SR, 4),
        "peak_steady": float(np.max(np.abs(steady))),
        "rms": rms,
        "rms_L": float(np.sqrt(np.mean(x[:, 0] ** 2))),
        "rms_R": float(np.sqrt(np.mean(x[:, 1] ** 2))),
        "at_full_scale": int(np.sum(np.abs(x) >= 1.0 - 1e-9)),
        "lr_corr": lr_corr(x),
    }


def ir_length(x: np.ndarray, thresh_db=-60.0) -> dict:
    """Impulse response length: last sample above thresh (rel. to peak)."""
    env = np.max(np.abs(x), axis=1)
    peak = float(env.max())
    if peak <= 0:
        return {"peak": 0.0, "length_samples": 0, "length_ms": 0.0}
    thr = peak * 10 ** (thresh_db / 20.0)
    idx = np.nonzero(env > thr)[0]
    last = int(idx[-1]) if idx.size else 0
    return {"peak": peak, "length_samples": last + 1,
            "length_ms": (last + 1) / SR * 1000.0}


def chord_partial_gains(inp: np.ndarray, out: np.ndarray) -> dict:
    """Gain at each chord partial (steady-state middle 1 s, per channel)."""
    n = inp.shape[0]
    seg = slice(n // 3, 2 * n // 3)
    gains = {}
    for f in CHORD_FREQS:
        for ch, name in ((0, "L"), (1, "R")):
            xi = np.fft.rfft(inp[seg, ch] * np.hanning(seg.stop - seg.start))
            xo = np.fft.rfft(out[seg, ch] * np.hanning(seg.stop - seg.start))
            freqs = np.fft.rfftfreq(seg.stop - seg.start, 1.0 / SR)
            k = int(np.argmin(np.abs(freqs - f)))
            gi = float(np.abs(xi[k]))
            go = float(np.abs(xo[k]))
            gains[f"{f:.2f}Hz_{name}"] = (go / gi) if gi > 0 else float("nan")
    return gains


def sweep_band_gains(inp: np.ndarray, out: np.ndarray, latency: int) -> dict:
    """NOTE: not used. An STFT magnitude ratio on a chirp is meaningless
    for these modules: their per-bin coefficients have rapidly varying
    phase, i.e. they are dispersive filters whose impulse response smears
    the chirp in time, so the output STFT at a bin far from the
    instantaneous frequency is smeared energy while the input STFT there
    is only window leakage -- the ratio is arbitrary (fivepone showed
    87x, rotate 40906x, both bogus). Use probe_gains() instead.
    """
    raise NotImplementedError


PROBE_FREQS = [125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0,
               16000.0]


def make_probe(seconds=3.0):
    """Sum of 8 octave-spaced sine tones, peak-normalised to 0.5.
    Each tone completes an integer number of cycles in 1 s, so a
    rectangular DFT over the middle 1 s reads each tone at an exact bin.
    """
    n = int(seconds * SR)
    t = np.arange(n) / SR
    s = np.zeros(n)
    for f in PROBE_FREQS:
        s += np.sin(2 * np.pi * f * t)
    s /= np.max(np.abs(s))
    s *= 0.5
    return np.stack([s, s], axis=1)


def probe_gains(inp: np.ndarray, out: np.ndarray) -> dict:
    """Gain at each probe tone (middle 1 s, rectangular DFT, exact bins)."""
    n = inp.shape[0]
    seg = slice(n // 2 - SR // 2, n // 2 + SR // 2)
    gains = {}
    for f in PROBE_FREQS:
        k = int(round(f))  # 1 s segment -> 1 Hz bins, tone on-bin
        for ch, name in ((0, "L"), (1, "R")):
            xi = np.abs(np.fft.rfft(inp[seg, ch]))[k]
            xo = np.abs(np.fft.rfft(out[seg, ch]))[k]
            gains[f"{f:.0f}Hz_{name}"] = (xo / xi) if xi > 0 else float("nan")
    return gains


def rotate_step_windows(out: np.ndarray, fx: Rotate) -> list:
    """Per-step L/R level + correlation, steps aligned to the .c timing.

    One step = 79 blocks x 256 samples = 20224 samples = 0.4213 s @48k.
    (The report's 0.853 s step comes from 80 blocks x 512 samples,
    which confuses the FFT window length with the hop.)
    """
    step_len = 79 * 256
    rows = []
    for s in range(0, 12):
        a, b = s * step_len, min((s + 1) * step_len, out.shape[0])
        if b - a < 4096:
            break
        seg = out[a:b]
        rows.append({
            "step": s + 1,
            "t_start_s": round(a / SR, 3),
            "rms_L": float(np.sqrt(np.mean(seg[:, 0] ** 2))),
            "rms_R": float(np.sqrt(np.mean(seg[:, 1] ** 2))),
            "lr_corr": lr_corr(seg),
        })
    return rows


# ---------------------------------------------------------------------------
# v0.4.0 tests: fivepone 表量化 + rotate 步进/转角
# (分析见 /tmp/fivepone-analysis.md 与 /tmp/rotate-analysis.md;
#  数字为本机实测。单音法因窗泄漏与邻 bin 增益变化, 实测与表值有
#  1-6% 系统偏差, 故断言只验形状与量级, 不验逐点相等。)
# ---------------------------------------------------------------------------
def _fp_tables(tables_path):
    z = np.load(tables_path)
    t2 = z["fivepone_t2"].astype(np.float64)
    t3 = z["fivepone_t3"].astype(np.float64)
    return (t2[0::2] + 1j * t2[1::2],
            t3[0::2] + 1j * t3[1::2],
            z["rotate_mid"].astype(np.float64))


def _fp_tone(freq, seconds=3.0, amp=0.5, ch=0):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    x = np.zeros((n, 2))
    x[:, ch] = amp * np.sin(2 * np.pi * freq * t)
    return x


def _fp_steady_amp(y, freq):
    """中段 1 s、整 Hz 单音、矩形 DFT 精确 bin 读数 -> 每声道振幅。"""
    n = y.shape[0]
    seg = y[n // 2 - SR // 2:n // 2 + SR // 2]
    k = int(round(freq))
    return [float(2 * np.abs(np.fft.rfft(seg[:, ch]))[k] / len(seg))
            for ch in range(2)]


def test_fivepone_tables(tables_path):
    """表形状回归: T2 高架、T3 低通、串扰比单调下降、Nyquist 越界值。"""
    t2c, t3c, rotmid = _fp_tables(tables_path)
    m2, m3 = np.abs(t2c), np.abs(t3c)
    assert 1.30 < m2[0] < 1.32 and 2.38 < m2[511] < 2.41
    assert 0.77 < m3[0] < 0.79 and abs(m3[34] - 0.8724) < 0.005
    assert abs(m3[355] - 0.0496) < 0.005  # T3 16.6 kHz 谷值
    ratio = m3 / m2

    def band(lo, hi):
        return float(np.mean(ratio[int(np.ceil(lo / 46.875)):
                                   int(np.floor(hi / 46.875)) + 1]))

    b = {k: band(*v) for k, v in {
        "0-100Hz": (0, 100), "1-3kHz": (1000, 3000),
        "6-10kHz": (6000, 10000), "16-24kHz": (16000, 24000)}.items()}
    assert 0.55 < b["0-100Hz"] < 0.65
    assert 0.35 < b["1-3kHz"] < 0.46
    assert 0.15 < b["6-10kHz"] < 0.26
    assert b["16-24kHz"] < 0.06
    assert b["0-100Hz"] > b["1-3kHz"] > b["6-10kHz"] > b["16-24kHz"]
    fx = Fivepone(sample_rate=SR, tables_path=tables_path)
    assert fx._t2c[512] == t3c[0]                        # 越界读 T3[0]
    assert fx._t3c[512] == complex(0.0, float(rotmid[1]))  # 越界读 rotmid
    assert np.all(fx._aux90 == 0)                          # +0x90 恒为 0
    return {"crosstalk_ratio_bands": {k: round(v, 4) for k, v in b.items()},
            "t2_dc": round(float(m2[0]), 4),
            "t2_511": round(float(m2[511]), 4),
            "t3_peak_1594Hz": round(float(m3[34]), 4),
            "t3_valley_16.6kHz": round(float(m3[355]), 4),
            "t2c_512": [round(float(fx._t2c[512].real), 4),
                        round(float(fx._t2c[512].imag), 4)],
            "t3c_512": [round(float(fx._t3c[512].real), 4),
                        round(float(fx._t3c[512].imag), 4)]}


def test_fivepone_crosstalk(tables_path):
    """左声道独奏 -> R/L 振幅比 == 表值 |T3|/|T2| (容差 5%)。"""
    t2c, t3c, _ = _fp_tables(tables_path)
    rows = {}
    for f in (125, 250, 500, 1000, 2000, 4000, 8000, 16000):
        fx = Fivepone(sample_rate=SR, tables_path=tables_path)
        aL, aR = _fp_steady_amp(fx.process(_fp_tone(f)), f)
        k = int(round(f * 1024 / SR))
        pred = abs(t3c[k]) / abs(t2c[k])
        dev = aR / aL / pred - 1
        assert abs(dev) < 0.05, (f, aR / aL, pred)
        rows[f"{f}Hz"] = {"measured": round(aR / aL, 4),
                         "table": round(float(pred), 4),
                         "dev": round(float(dev), 4)}
    return rows


def test_fivepone_mono_side(tables_path):
    """单声道输入左右逐采样相等; mid/side 增益符合表值 (容差 8%)。"""
    t2c, t3c, _ = _fp_tables(tables_path)
    rows = {}
    for f in (125, 500, 1000, 4000, 8000):
        fx = Fivepone(sample_rate=SR, tables_path=tables_path)
        x = _fp_tone(f)
        x[:, 1] = x[:, 0]
        out = fx.process(x)
        seg = out[int(1.0 * SR):int(2.0 * SR)]
        assert abs(float(np.sum(seg[:, 1] ** 2) / np.sum(seg[:, 0] ** 2)) - 1.0) < 1e-9
        assert float(np.max(np.abs(seg[:, 0] - seg[:, 1]))) < 1e-12
        aL, _ = _fp_steady_amp(out, f)
        k = int(round(f * 1024 / SR))
        pred = abs(0.5 * (t2c[k] + t3c[k]))
        dev = aL / 0.5 / pred - 1
        assert abs(dev) < 0.08, (f, aL, pred)
        rows[f"mono_{f}Hz"] = {"measured_gain": round(aL / 0.5, 4),
                              "table_mid_gain": round(float(pred), 4),
                              "dev": round(float(dev), 4)}
    for f in (125, 500, 1000, 4000):  # 反相输入 -> side 增益
        fx = Fivepone(sample_rate=SR, tables_path=tables_path)
        x = _fp_tone(f)
        x[:, 1] = -x[:, 0]
        aL, _ = _fp_steady_amp(fx.process(x), f)
        k = int(round(f * 1024 / SR))
        pred = abs(0.5 * (t2c[k] - t3c[k]))
        dev = aL / 0.5 / pred - 1
        assert abs(dev) < 0.08, (f, aL, pred)
        rows[f"side_{f}Hz"] = {"measured_gain": round(aL / 0.5, 4),
                              "table_side_gain": round(float(pred), 4),
                              "dev": round(float(dev), 4)}
    return rows


def test_fivepone_dc_gain(tables_path):
    """直流增益 = |0.5*(T2[0]+T3[0])| = 1.039, 不是 1.0。
    恒定 0.5 输入 -> 稳态输出均值约 0.5176。"""
    t2c, t3c, _ = _fp_tables(tables_path)
    fx = Fivepone(sample_rate=SR, tables_path=tables_path)
    out = fx.process(np.full((3 * SR, 2), 0.5))
    mean = float(out[int(2.0 * SR):, 0].mean())
    pred = 0.5 * abs(0.5 * (t2c[0] + t3c[0]))
    assert abs(mean - pred) < 0.01
    assert abs(mean - 0.5176) < 0.01
    return {"dc_output_mean": round(mean, 4),
            "dc_gain": round(mean / 0.5, 4),
            "table_prediction": round(float(pred), 4)}


def test_rotate_step_timing(tables_path):
    """counter==80 进位、step==51 回 1、每步 79 块、一圈 50 步后回到 step 1。
    依据: rotate_process.c:595-604; 机器码 0x120434-0x12044c, 0x1211fc。
    零输入也会推进块计数器, 故可用全零信号精确测时序。"""
    fx = Rotate(sample_rate=SR, tables_path=tables_path)
    assert (fx.step, fx.step_counter) == (1, 1)
    blk = 256  # 1 block = 256 samples
    fx.process(np.zeros((78 * blk, 2)))
    assert (fx.step, fx.step_counter) == (1, 79), "78 块后仍在 step 1"
    fx.process(np.zeros((1 * blk, 2)))
    assert (fx.step, fx.step_counter) == (2, 1), "第 79 块用完 step 1"
    fx.process(np.zeros((48 * 79 * blk, 2)))  # 再走 48 步, 共 49 步
    assert (fx.step, fx.step_counter) == (50, 1)
    fx.process(np.zeros((79 * blk, 2)))  # 走完 step 50
    assert (fx.step, fx.step_counter) == (1, 1), "step 50 走完应回 1"
    assert fx.blocks == 50 * 79
    return {"blocks_per_step": 79, "steps_per_circle": 50,
            "blocks_per_circle": int(fx.blocks),
            "seconds_per_circle_48k": round(50 * 79 * 256 / SR, 3),
            "final_state": [fx.step, fx.step_counter]}


def test_rotate_probe(tables_path, n_steps=12):
    """单频正弦 (恰好落在 bin k 上, 避免泄漏) 经 Rotate 后, 逐步测输出
    ILD/IPD, 与系数表 cL/cR 的理论值对照。输出延迟 512 采样, 每步取
    中央 50% 测量。判据: ILD 误差 <=0.5 dB, IPD 误差 <=2°。"""
    z = np.load(tables_path)
    t1 = z["rotate_t1"].reshape(51, 512).astype(np.float64)
    t2 = z["rotate_t2"].reshape(51, 512).astype(np.float64)
    t3 = z["rotate_t3"].reshape(51, 512).astype(np.float64)
    t4 = z["rotate_t4"].reshape(51, 512).astype(np.float64)
    cL = t1 + 1j * t2
    cR = t3 + 1j * t4
    step_len = 79 * 256
    lat = 512
    rows = {}
    for freq_hz, k in ((468.75, 5), (1031.25, 11)):
        n = n_steps * step_len + 4 * 256 + 4096
        t = np.arange(n) / SR
        sig = 0.5 * np.sin(2 * np.pi * freq_hz * t)
        fx = Rotate(sample_rate=SR, tables_path=tables_path)
        out = fx.process(np.column_stack([sig, sig]))
        per_step = []
        for s in range(1, n_steps + 1):
            a = (s - 1) * step_len + lat + step_len // 4
            b = s * step_len + lat - step_len // 4
            seg = out[a:b]
            ild_out = 20 * np.log10(
                np.sqrt(np.mean(seg[:, 0] ** 2))
                / np.sqrt(np.mean(seg[:, 1] ** 2)))
            w = seg * np.hanning(len(seg))[:, None]
            f0 = np.fft.rfft(w[:, 0])
            f1 = np.fft.rfft(w[:, 1])
            fb = int(round(freq_hz * len(seg) / SR))
            ipd_out = float(np.degrees(np.angle(f0[fb] / f1[fb])))
            ild_tab = float(20 * np.log10(abs(cL[s - 1, k]) / abs(cR[s - 1, k])))
            ipd_tab = float(np.degrees(np.angle(cL[s - 1, k] / cR[s - 1, k])))
            dipd = (ipd_out - ipd_tab + 180) % 360 - 180
            assert abs(ild_out - ild_tab) <= 0.5, (freq_hz, s, ild_out, ild_tab)
            assert abs(dipd) <= 2.0, (freq_hz, s, ipd_out, ipd_tab)
            per_step.append({"step": s,
                             "ild_out": round(float(ild_out), 2),
                             "ild_tab": round(ild_tab, 2),
                             "dild": round(float(ild_out - ild_tab), 2),
                             "ipd_out": round(ipd_out, 1),
                             "ipd_tab": round(ipd_tab, 1),
                             "dipd": round(float(dipd), 1)})
        rows[f"{freq_hz}Hz_bin{k}"] = per_step
    return rows


def test_rotate_circle_closure(tables_path):
    """表级: ILD(50)->ILD(1) 的跳变应与相邻步跳变同量级 (低频)。
    行 51 不应像相邻行 (与行 50/行 1 的相关远低于相邻行中位数 0.970)。"""
    z = np.load(tables_path)
    t1 = z["rotate_t1"].reshape(51, 512).astype(np.float64)
    t2 = z["rotate_t2"].reshape(51, 512).astype(np.float64)
    t3 = z["rotate_t3"].reshape(51, 512).astype(np.float64)
    t4 = z["rotate_t4"].reshape(51, 512).astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        ild = 20 * np.log10(np.abs(t1 + 1j * t2) / np.abs(t3 + 1j * t4))
    res = {}
    for k in (5, 11):  # 469 / 1031 Hz, 低频, 应无缝
        d = np.abs(np.diff(ild[:50, k]))
        d = d[np.isfinite(d)]
        wrap = abs(ild[49, k] - ild[0, k])
        assert np.isfinite(wrap) and wrap <= np.percentile(d, 90) + 0.5, (k, wrap, d)
        res[f"bin{k}"] = {"wrap_jump_db": round(float(wrap), 2),
                         "adjacent_median_db": round(float(np.median(d)), 2),
                         "wrap_percentile": round(
                             float(np.mean(d <= wrap) * 100), 1)}
    mL = np.abs(t1 + 1j * t2)[:, :257]
    mR = np.abs(t3 + 1j * t4)[:, :257]

    def rowcorr(a, b):
        return float(np.corrcoef(np.concatenate([mL[a], mR[a]]),
                                 np.concatenate([mL[b], mR[b]]))[0, 1])

    c50_1, c51_50, c51_1 = rowcorr(49, 0), rowcorr(50, 49), rowcorr(50, 0)
    assert c50_1 > 0.85
    assert c51_50 < 0.75 and c51_1 < 0.75, "行 51 不应像相邻行"
    res["row_corr"] = {"row50_row1": round(c50_1, 3),
                       "row51_row50": round(c51_50, 3),
                       "row51_row1": round(c51_1, 3)}
    return res


# ---------------------------------------------------------------------------
# engine self-check (identity configurations)
# ---------------------------------------------------------------------------
def engine_self_check(tables_path=None) -> dict:
    res = {}
    imp = make_impulse(1.0)
    # fivepone identity: T2 = 2+0j, T3 = 0 -> newL = XL, newR = XR
    fx = Fivepone(sample_rate=SR, tables_path=tables_path)
    fx._t2c[:] = 2.0 + 0j
    fx._t3c[:] = 0.0 + 0j
    out = fx.process(imp)
    pk = np.max(np.abs(out), axis=1)
    k = int(np.argmax(pk))
    res["fivepone_identity"] = {
        "peak_sample": k, "peak": float(pk[k]),
        "expected_sample": 1024, "expected_peak": 1.0,
        "tail_max_after_peak": float(pk[k + 1:].max()) if k + 1 < len(pk) else 0.0,
    }
    # rotate identity on mono: T1 = T3 = 1, T2 = T4 = 0 -> outL = outR = mid
    fx = Rotate(sample_rate=SR, tables_path=tables_path)
    fx._t1[:] = 1.0
    fx._t2[:] = 0.0
    fx._t3[:] = 1.0
    fx._t4[:] = 0.0
    mono = imp.copy()
    out = fx.process(mono)
    pk = np.max(np.abs(out), axis=1)
    k = int(np.argmax(pk))
    res["rotate_identity_mono"] = {
        "peak_sample": k, "peak": float(pk[k]),
        "expected_sample": 512, "expected_peak": 1.0,
        "tail_max_after_peak": float(pk[k + 1:].max()) if k + 1 < len(pk) else 0.0,
        "L_R_identical": bool(np.allclose(out[:, 0], out[:, 1])),
    }
    return res


def _merge_write_results(results: dict) -> None:
    """Merge our keys into verification_results.json instead of overwriting
    it: verify_all.py owns other keys (results/dynamics/vinyl_gramophone/
    graphic_eq_192k) and must not be wiped by this script (v0.4.0 fix)."""
    out_path = HERE / "verification_results.json"
    merged = {}
    if out_path.exists():
        try:
            merged = json.loads(out_path.read_text())
        except (json.JSONDecodeError, OSError):
            merged = {}
    merged.update(results)
    out_path.write_text(json.dumps(merged, indent=1, ensure_ascii=False))


# ---------------------------------------------------------------------------
# main verification
# ---------------------------------------------------------------------------
def main() -> int:
    tables = find_tables()
    results = {"sample_rate": SR, "modules": {}, "engine_self_check": {},
               "tables_path": tables, "v040_tests": {}}
    if tables is None:
        results["skipped"] = (
            "fft_tables.npz not found (not in vivo-algorithms/music/ and "
            "not in rea-music-effects/replica-all/); table-dependent "
            "verification skipped. Run extract_fft_tables.py to regenerate it.")
        _merge_write_results(results)
        print(results["skipped"])
        return 0
    signals = {"impulse": make_impulse(), "sweep": make_sweep(),
               "chord": make_chord(), "probe": make_probe()}
    for name, cls in (("fivepone", Fivepone), ("ultra_freq", UltraFreq),
                      ("rotate", Rotate)):
        fx = cls(sample_rate=SR, tables_path=tables)
        mod = {"describe": fx.describe(), "signals": {}}
        for sname, sig in signals.items():
            fx.reset()
            out = fx.process(sig)
            entry = basic_stats(out)
            if sname == "impulse":
                # IR length is only meaningful for the impulse signal
                # (a continuous signal never falls below -60 dB).
                entry["ir"] = ir_length(out)
            if sname == "chord":
                entry["partial_gains"] = chord_partial_gains(sig, out)
            if sname == "probe":
                entry["probe_gains"] = probe_gains(sig, out)
            if name == "rotate" and sname == "chord":
                entry["step_windows"] = rotate_step_windows(out, fx)
                # the report's 0.85 s window (80 blocks x 512 samples),
                # for comparison with the .c's 0.421 s step
                w1 = out[:int(0.85 * SR)]
                w2 = out[int(1.70 * SR):int(2.55 * SR)]
                entry["window_085_first"] = {
                    "rms_L": float(np.sqrt(np.mean(w1[:, 0] ** 2))),
                    "rms_R": float(np.sqrt(np.mean(w1[:, 1] ** 2))),
                    "lr_corr": lr_corr(w1)}
                entry["window_085_later"] = {
                    "rms_L": float(np.sqrt(np.mean(w2[:, 0] ** 2))),
                    "rms_R": float(np.sqrt(np.mean(w2[:, 1] ** 2))),
                    "lr_corr": lr_corr(w2)}
            if name == "ultra_freq" and sname == "chord":
                entry["tracked_bin_end"] = fx.tracked_bin
            mod["signals"][sname] = entry
        results["modules"][name] = mod
    results["engine_self_check"] = engine_self_check(tables)
    # v0.4.0: fivepone 表量化 + rotate 步进/转角 (缺表时上面已提前返回)
    results["v040_tests"] = {
        "fivepone_tables": test_fivepone_tables(tables),
        "fivepone_crosstalk": test_fivepone_crosstalk(tables),
        "fivepone_mono_side": test_fivepone_mono_side(tables),
        "fivepone_dc_gain": test_fivepone_dc_gain(tables),
        "rotate_step_timing": test_rotate_step_timing(tables),
        "rotate_probe": test_rotate_probe(tables),
        "rotate_circle_closure": test_rotate_circle_closure(tables),
    }

    out_path = HERE / "verification_results.json"
    _merge_write_results(results)
    print(f"wrote {out_path} (merged)")

    # ---- printable summary ----
    sc = results["engine_self_check"]
    print("\n== engine self-check (identity configs) ==")
    for k, v in sc.items():
        print(f"  {k}: peak {v['peak']:.4f} at sample {v['peak_sample']} "
              f"(expected {v['expected_sample']}, peak 1.0); "
              f"tail max after peak {v['tail_max_after_peak']:.5f}"
              + ("; L==R: " + str(v["L_R_identical"]) if "L_R_identical" in v else ""))
    for name, mod in results["modules"].items():
        print(f"\n== {name} (mode {mod['describe']['mode']}, "
              f"total_gain {mod['describe']['total_gain']:.4f}) ==")
        for sname, e in mod["signals"].items():
            print(f"  {sname}: peak {e['peak']:.4f} "
                  f"(at {e['peak_sample_s']:.3f}s, steady {e['peak_steady']:.4f}) "
                  f"rms {e['rms']:.4f} "
                  f"(L {e['rms_L']:.4f} / R {e['rms_R']:.4f}) "
                  f"lr_corr {e['lr_corr']:.3f} at_full_scale {e['at_full_scale']}"
                  + (f" IR -60dB {e['ir']['length_ms']:.1f} ms "
                     f"({e['ir']['length_samples']} samples)"
                     if "ir" in e else ""))
            if "partial_gains" in e:
                g = e["partial_gains"]
                print("    chord partial gains (out/in, L): " +
                      ", ".join(f"{f}:{g[f+'_L']:.2f}"
                                for f in [f"{x:.2f}Hz" for x in CHORD_FREQS]))
            if "probe_gains" in e:
                g = e["probe_gains"]
                print("    probe-tone gains (out/in, L): " +
                      ", ".join(f"{f:.0f}Hz:{g[f'{f:.0f}Hz_L']:.2f}"
                                for f in PROBE_FREQS))
            if "step_windows" in e:
                print("    rotate per-step (0.421 s/step as read from .c):")
                for w in e["step_windows"]:
                    print(f"      step {w['step']:2d} t={w['t_start_s']:.2f}s "
                          f"rms L {w['rms_L']:.4f} R {w['rms_R']:.4f} "
                          f"lr_corr {w['lr_corr']:+.3f}")
                # also the report's 0.85 s window for comparison
                a, b = e["window_085_first"], e["window_085_later"]
                print(f"    first 0.85 s window: rms L {a['rms_L']:.4f} R "
                      f"{a['rms_R']:.4f} lr_corr {a['lr_corr']:+.3f}")
                print(f"    later 0.85 s window (1.70-2.55 s): rms L "
                      f"{b['rms_L']:.4f} R {b['rms_R']:.4f} "
                      f"lr_corr {b['lr_corr']:+.3f}")
            if "tracked_bin_end" in e:
                print(f"    ultra tracked_bin at end of chord: "
                      f"{e['tracked_bin_end']}")
    v4 = results.get("v040_tests", {})
    if v4:
        print("\n== v0.4.0 tests (fivepone tables / rotate stepping) ==")
        t = v4["fivepone_tables"]
        print(f"  fivepone tables: T2 DC {t['t2_dc']} -> bin511 {t['t2_511']}; "
              f"T3 peak {t['t3_peak_1594Hz']} @1.59kHz, valley "
              f"{t['t3_valley_16.6kHz']} @16.6kHz; crosstalk bands "
              + ", ".join(f"{k}:{v}" for k, v in t["crosstalk_ratio_bands"].items()))
        ct = v4["fivepone_crosstalk"]
        print("  fivepone crosstalk R/L (measured vs table): " +
              ", ".join(f"{k}:{v['measured']}/{v['table']}"
                        for k, v in ct.items()))
        dc = v4["fivepone_dc_gain"]
        print(f"  fivepone DC gain: {dc['dc_gain']} (table {dc['table_prediction'] / 0.5:.3f})")
        rt = v4["rotate_step_timing"]
        print(f"  rotate step timing: {rt['blocks_per_step']} blocks/step, "
              f"{rt['steps_per_circle']} steps/circle, "
              f"{rt['blocks_per_circle']} blocks/circle, "
              f"{rt['seconds_per_circle_48k']} s/circle @48k")
        rp = v4["rotate_probe"]
        for k, rows in rp.items():
            md = max(abs(r["dild"]) for r in rows)
            mp = max(abs(r["dipd"]) for r in rows)
            print(f"  rotate probe {k}: max |dILD| {md:.2f} dB, "
                  f"max |dIPD| {mp:.1f} deg over {len(rows)} steps")
        cc = v4["rotate_circle_closure"]
        print("  rotate circle closure: " +
              ", ".join(f"{k}: wrap {v['wrap_jump_db']} dB "
                        f"(pct {v['wrap_percentile']}%)"
                        for k, v in cc.items() if k.startswith("bin"))
              + f"; row corr 50-1 {cc['row_corr']['row50_row1']}, "
              f"51-50 {cc['row_corr']['row51_row50']}, "
              f"51-1 {cc['row_corr']['row51_row1']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
