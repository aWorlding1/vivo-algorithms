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
# engine self-check (identity configurations)
# ---------------------------------------------------------------------------
def engine_self_check() -> dict:
    res = {}
    imp = make_impulse(1.0)
    # fivepone identity: T2 = 2+0j, T3 = 0 -> newL = XL, newR = XR
    fx = Fivepone(sample_rate=SR)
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
    fx = Rotate(sample_rate=SR)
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


# ---------------------------------------------------------------------------
# main verification
# ---------------------------------------------------------------------------
def main() -> int:
    results = {"sample_rate": SR, "modules": {}, "engine_self_check": {}}
    signals = {"impulse": make_impulse(), "sweep": make_sweep(),
               "chord": make_chord(), "probe": make_probe()}
    for name, cls in (("fivepone", Fivepone), ("ultra_freq", UltraFreq),
                      ("rotate", Rotate)):
        fx = cls(sample_rate=SR)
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
    results["engine_self_check"] = engine_self_check()

    out_path = HERE / "verification_results.json"
    out_path.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    print(f"wrote {out_path}")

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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
