#!/usr/bin/env python3
"""Extract the graphic-EQ (mode 5) coefficient tables from libvivomusicvafx.so.

Table layout (REPORT.md §3.1 / work/native-side.md §3.1,
``equalizer_set_param_index_44100/48000/96000.c``):
  Ghidra base 44.1 kHz 0x12eb80 -> file offset 0x2eb80
  Ghidra base 48 kHz   0x1303c0 -> file offset 0x303c0
  Ghidra base 96 kHz   0x131c00 -> file offset 0x31c00
  (192 kHz: no table in the .so -- the 6200 bytes after the 96 kHz table
  hold log strings and other data, not coefficients, and there is no
  equalizer_set_param_index_192000 function; not extracted.)
  Ghidra addr = file offset + 0x100000.
  Per sample-rate table: 10 bands x 620 bytes.
  Per band: 31 rows x 20 bytes = 31 gain steps x 5 int32 coefficients.
  Row = idx + 15, where idx is the band gain in dB, clamped to +/-15
  (``equalizer_set_param_index_*``: row 0 = -15 dB, row 15 = 0 dB,
  row 30 = +15 dB).  Row format is the 5 IIR coefficients
  [c0, c1, c2, c3, c4] in Q28 (268435456 = 1.0), a-coefficients stored
  negated, exactly as ``IIR_set_param`` copies them (see eq.py).

Band layout (native-side.md §3.1):
  band 0:  31 Hz, low shelf      band 5: 1000 Hz, peaking
  band 1:  62 Hz, peaking        band 6: 2000 Hz, peaking
  band 2: 125 Hz, peaking        band 7: 4000 Hz, peaking
  band 3: 250 Hz, peaking        band 8: 8000 Hz, peaking
  band 4: 500 Hz, peaking        band 9: 16000 Hz, high shelf

Usage:
  python3 extract_graphic_eq.py [path/to/libvivomusicvafx.so] [output.json]

Defaults to the unpacked APK copy and writes graphic_eq_tables.json
next to this script.  The script self-checks the extracted tables:
for every band, the +/-15 dB rows must give +/-15.00 dB at the defining
frequency (DC for the low shelf, the band centre for peaking bands,
Nyquist for the high shelf) and 0.00 dB at the opposite end, and the
0 dB row must give 0.00 dB at DC / centre / Nyquist.
"""
import json
import math
import struct
import sys
from pathlib import Path

SO_DEFAULT = "/home/hatch/workspace/rea-music-effects/work/apk/lib/arm64-v8a/libvivomusicvafx.so"

# Ghidra base -> file offset (Ghidra addr = file offset + 0x100000).
TABLE_OFFSETS = {44100: 0x2EB80, 48000: 0x303C0, 96000: 0x31C00}
BAND_STRIDE = 620          # 31 rows x 20 bytes
ROW_STRIDE = 20            # 5 int32 coefficients
N_BANDS = 10
N_ROWS = 31                # -15 .. +15 dB, row = idx + 15
CENTRES = [31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
# v0.4.0 订正: 中心频率是 16000/2^k (31.25/62.5 Hz, 不是 31/62 Hz),
# 见 gen_graphic_eq_192k.py (峰值段联合拟合 f0'=62.5024/62.5037/62.5105 Hz)。
BAND_TYPES = ["low-shelf"] + ["peaking"] * 8 + ["high-shelf"]
Q28 = 268435456.0


def extract(so_path: Path) -> dict:
    """Return the graphic-EQ tables as a JSON-able dict."""
    data = so_path.read_bytes()
    blocks = {}
    for sr, off in TABLE_OFFSETS.items():
        bands = []
        for band in range(N_BANDS):
            rows = []
            for row in range(N_ROWS):
                o = off + band * BAND_STRIDE + row * ROW_STRIDE
                rows.append(list(struct.unpack_from("<5i", data, o)))
            bands.append(rows)
        blocks[str(sr)] = {"bands": bands}
    return {
        "source": str(so_path),
        "ghidra_bases": {str(sr): hex(off + 0x100000)
                         for sr, off in TABLE_OFFSETS.items()},
        "file_offsets": {str(sr): hex(off)
                         for sr, off in TABLE_OFFSETS.items()},
        "band_stride_bytes": BAND_STRIDE,
        "row_stride_bytes": ROW_STRIDE,
        "rows_per_band": N_ROWS,
        "row_index": "row = gain_dB + 15 (row 0 = -15 dB, row 15 = 0 dB, row 30 = +15 dB)",
        "coefficient_format": "[c0, c1, c2, c3, c4] int32, Q28, a-coefficients stored negated",
        "centres_hz": CENTRES,
        "band_types": BAND_TYPES,
        "blocks": blocks,
    }


def _hz_gain_db(coef, sr: int, freq: float) -> float:
    """|H(z)| in dB for one 5-int Q28 biquad row.

    H(z) = (b0 + b1 z^-1 + b2 z^-2) / (1 - a1s z^-1 - a2s z^-2),
    where (b0, b1, b2, a1s, a2s) = coef / 2**28 (stored a = -a').
    """
    b0, b1, b2, a1s, a2s = (c / Q28 for c in coef)
    w = 2.0 * math.pi * freq / sr
    zr, zi = math.cos(w), -math.sin(w)  # z^-1
    z2r, z2i = zr * zr - zi * zi, 2.0 * zr * zi  # z^-2
    nr = b0 + b1 * zr + b2 * z2r
    ni = b1 * zi + b2 * z2i
    dr = 1.0 - a1s * zr - a2s * z2r
    di = -a1s * zi - a2s * z2i
    return 20.0 * math.log10(math.hypot(nr, ni) / math.hypot(dr, di))


def self_check(table: dict, tol: float = 0.05) -> list:
    """Check the +/-15 dB and 0 dB rows; return a list of failure strings."""
    failures = []
    for sr_str, block in table["blocks"].items():
        sr = int(sr_str)
        for band in range(N_BANDS):
            rows = block["bands"][band]
            centre = CENTRES[band]
            # Defining frequency per band type (native-side.md §3.1).
            if band == 0:
                defining, opposite = 0.0, sr / 2.0
            elif band == 9:
                defining, opposite = sr / 2.0, 0.0
            else:
                defining, opposite = float(centre), None
            for row, expect in ((0, -15.0), (30, 15.0)):
                got = _hz_gain_db(rows[row], sr, defining)
                if abs(got - expect) > tol:
                    failures.append(
                        f"{sr} Hz band {band} ({centre} Hz) row {expect:+.0f} dB: "
                        f"defining freq {got:+.3f} dB, expected {expect:+.2f}")
                if opposite is not None:
                    got_opp = _hz_gain_db(rows[row], sr, opposite)
                    if abs(got_opp) > tol:
                        failures.append(
                            f"{sr} Hz band {band} ({centre} Hz) row {expect:+.0f} dB: "
                            f"opposite end {got_opp:+.3f} dB, expected 0.00")
                else:
                    for f, label in ((0.0, "DC"), (sr / 2.0, "Nyquist")):
                        got_e = _hz_gain_db(rows[row], sr, f)
                        if abs(got_e) > tol:
                            failures.append(
                                f"{sr} Hz band {band} ({centre} Hz) row {expect:+.0f} dB: "
                                f"{label} {got_e:+.3f} dB, expected 0.00")
            # 0 dB row must be 0 dB at DC, centre and Nyquist.
            for f, label in ((0.0, "DC"), (float(centre), "centre"),
                             (sr / 2.0, "Nyquist")):
                got = _hz_gain_db(rows[15], sr, f)
                if abs(got) > tol:
                    failures.append(
                        f"{sr} Hz band {band} ({centre} Hz) 0 dB row: "
                        f"{label} {got:+.3f} dB, expected 0.00")
    return failures


def main() -> int:
    so_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(SO_DEFAULT)
    out_path = (Path(sys.argv[2]) if len(sys.argv) > 2
                else Path(__file__).with_name("graphic_eq_tables.json"))
    table = extract(so_path)
    failures = self_check(table)
    out_path.write_text(json.dumps(table, indent=1))
    print(f"wrote {out_path} ({out_path.stat().st_size} bytes)")
    for sr in ("44100", "48000", "96000"):
        n = sum(len(b) for b in table["blocks"][sr]["bands"])
        print(f"  {sr} Hz: {N_BANDS} bands x {N_ROWS} rows = {n} rows of 5 int32")
    if failures:
        print("SELF-CHECK FAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("self-check OK: +/-15 dB rows give +/-15.00 dB at the defining "
          "frequency (DC / centre / Nyquist), 0.00 dB at the opposite end, "
          "and the 0 dB rows give 0.00 dB at DC / centre / Nyquist "
          "(tolerance 0.05 dB).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
