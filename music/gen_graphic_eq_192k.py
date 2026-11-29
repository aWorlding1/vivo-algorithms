#!/usr/bin/env python3
"""Generate the vivo graphic-EQ (mode 5) coefficient table for 192 kHz.

Design formula reverse-engineered from the 44.1k/48k/96k tables in
libvivomusicvafx.so (SHA-256 f368b7a6374dab8e4185cd42558f6e44692c2b7a144b72b7503657283a6ec16d).
The same code with fs=44100/48000/96000 reproduces all three original tables
EXACTLY (4650/4650 int32 coefficients, see verification below) -- that is the
evidence the formula is the generator's own, not a fit.

  centres: 16000 / 2^k  ->  31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000 Hz
  band 0 low-shelf, bands 1-8 peaking, band 9 high-shelf; gain -15..+15 dB, 1 dB/step.
  A = 10^(G/40);  w0 = 2*pi*f0/fs.
  peaking:  RBJ form with alpha = sin(w0)/4 * 10^(|G|/40)
            (i.e. effective Q = 2 * 10^(-|G|/40): 2.000 @0 dB -> 0.843 @+/-15 dB;
             NOT a constant Q -- constant-Q RBJ misses by up to 6e7 Q28 ints).
  shelf:    fixed prototype denominator D0 = [1, -2*cos(w0)/(1+a0), (1-a0)/(1+a0)]
            with a0 = sin(w0)/sqrt(2)  (prototype Q = 1/sqrt(2) = 0.707107).
            boost (G>=0): numerator N(A) quadratic in A (fixed D0):
              high: b0=[(1+c)A^2+2*a0*A+(1-c)]/(2*(1+a0))
                    b1=[-(1+c)A^2+(1-c)]/(1+a0)
                    b2=[(1+c)A^2-2*a0*A+(1-c)]/(2*(1+a0))
              low:  same with c -> -c (i.e. (1+c)<->(1-c) swapped).
            cut (G<0): exact reciprocal of the boost filter at gain |G|:
              H_cut(A) = 1 / H_boost(1/A).
  stored coefficients: [b0, b1, b2, -a1, -a2] as int32,
            quantised as int(coef * (2**28 - 1)) truncated toward zero
            (C-style cast; NOT round, NOT *2**28 -- those miss by up to 5 ints).

192 kHz has NO table in the .so (no equalizer_set_param_index_192000, and the
native dispatcher sends SampleRateType 3 to the 48 kHz table). This table is
DERIVED, not extracted: it is what a correct 192 kHz implementation should use,
not what the phone's native code does at 192 kHz.

Usage: python3 gen_graphic_eq_192k.py [sample_rate] [output.json]
  Default sample rate 192000; output defaults to graphic_eq_tables_192k.json
  next to this script. With 44100/48000/96000 it regenerates the original
  tables; diff them against graphic_eq_tables.json to verify (must be identical).
"""
import json
import math
import sys
from pathlib import Path

CENTRES = [31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
BAND_TYPES = ["low-shelf"] + ["peaking"] * 8 + ["high-shelf"]
QM1 = 2 ** 28 - 1  # 268435455, generator's scale (NOT 2**28)


def _peak(fs, f0, g):
    a = 10 ** (g / 40.0)
    w0 = 2 * math.pi * f0 / fs
    alpha = math.sin(w0) / 4.0 * 10 ** (abs(g) / 40.0)
    c = math.cos(w0)
    a0 = 1 + alpha / a
    return [(1 + alpha * a) / a0, -2 * c / a0, (1 - alpha * a) / a0,
            2 * c / a0, -(1 - alpha / a) / a0]


def _shelf_proto(fs, f0):
    w0 = 2 * math.pi * f0 / fs
    c = math.cos(w0)
    a0 = math.sin(w0) / math.sqrt(2.0)
    d = 1 + a0
    return [1.0, -2 * c / d, (1 - a0) / d], a0, c  # D0 = [1, a1, a2]


def _shelf_boost_num(fs, f0, g, kind):
    a = 10 ** (g / 40.0)
    _, a0, c = _shelf_proto(fs, f0)
    d = 1 + a0
    if kind == "high-shelf":
        p, q, sgn = (1 + c), (1 - c), -1.0
    else:  # low-shelf: swap (1+c) <-> (1-c), and flip the b1 A^2 term's sign
        p, q, sgn = (1 - c), (1 + c), +1.0
    b0 = (p * a * a + 2 * a0 * a + q) / (2 * d)
    b1 = sgn * (p * a * a - q) / d
    b2 = (p * a * a - 2 * a0 * a + q) / (2 * d)
    return [b0, b1, b2]


def _shelf(fs, f0, g, kind):
    d0, _, _ = _shelf_proto(fs, f0)
    if g >= 0:
        n = _shelf_boost_num(fs, f0, g, kind)
        return [n[0], n[1], n[2], -d0[1], -d0[2]]
    nb = _shelf_boost_num(fs, f0, -g, kind)
    return [d0[0] / nb[0], d0[1] / nb[0], d0[2] / nb[0],
            -nb[1] / nb[0], -nb[2] / nb[0]]


def coeffs(fs, band, g):
    if BAND_TYPES[band] == "peaking":
        return _peak(fs, CENTRES[band], g)
    return _shelf(fs, CENTRES[band], g, BAND_TYPES[band])


def table(fs):
    """10 bands x 31 rows x 5 int32, row = gain_dB + 15."""
    return [[[int(v * QM1) for v in coeffs(fs, b, row - 15)]
             for row in range(31)] for b in range(10)]


def main():
    fs = int(sys.argv[1]) if len(sys.argv) > 1 else 192000
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else \
        Path(__file__).with_name("graphic_eq_tables_192k.json")
    blocks = table(fs)
    doc = {
        "source": ("derived from the design formula fitted to the 44.1k/48k/96k "
                   "tables in libvivomusicvafx.so; NOT an original .so table"),
        "file_offsets": {str(fs): None},
        "band_stride_bytes": 620,
        "row_stride_bytes": 20,
        "rows_per_band": 31,
        "row_index": "row = gain_dB + 15 (row 0 = -15 dB, row 15 = 0 dB, row 30 = +15 dB)",
        "coefficient_format": ("[c0, c1, c2, c3, c4] int32, Q28 "
                               "(scale 2^28-1, truncated toward zero), "
                               "a-coefficients stored negated"),
        "centres_hz": CENTRES,
        "band_types": BAND_TYPES,
        "blocks": {str(fs): {"bands": blocks}},
    }
    out.write_text(json.dumps(doc, indent=1))
    print(f"wrote {out} (fs={fs}, 10 bands x 31 rows x 5 int32)")


if __name__ == "__main__":
    main()
