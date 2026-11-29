#!/usr/bin/env python3
"""Extract the FFT-effect (mode 6/7/9) tables from libvivomusicvafx.so.

Tables (Ghidra addresses, from work/native-side.md §5.2-§5.4 and the
``*_init.c`` decompilations in work/ghidra-out/):

  fivepone  (mode 6, N=1024): 3 x 1024 floats
      T1 0x155010  analysis/synthesis window (sine window, see self-check)
      T2 0x156010  per-bin complex coefficients, interleaved [re, im, ...]
      T3 0x157010  per-bin complex coefficients, interleaved [re, im, ...]
  rotate    (mode 9, N=512):  1 x 512 floats + 4 x (51 x 512) floats
      mid 0x158010  analysis/synthesis window (sine window, see self-check)
      T1 0x158810  T2 0x171810  T3 0x18a810  T4 0x1a3810
      per step s (1..51) the 257 bins k=0..256 read row s at float
      index k + (s-1)*512 of each table; outL = (T1+i*T2)*X,
      outR = (T3+i*T4)*X (rotate_process.c).
  ultra_freq (mode 7, N=512): 1 x 512 floats
      win 0x1bc810  analysis/synthesis window (sine window, see self-check)

ADDRESSING CORRECTION -- READ THIS BEFORE TRUSTING THE REPORT:
  REPORT.md / native-side.md state the blanket rule
  "Ghidra address = file offset + 0x100000".  That rule is only true for
  the first LOAD segment (.text / .rodata, where p_vaddr == file offset).
  These FFT tables live in .data (second LOAD segment, p_vaddr =
  file offset + 0x10000), so for them

      file offset = Ghidra address - 0x110000.

  Evidence (all three agree):
  1. The report's own quoted "first values" for fivepone T1 / rotate-mid
     (read with the -0x100000 rule) are NOT windows: they are irregular
     values in +/-0.85.  Read with -0x110000, fivepone T1, rotate-mid
     and the ultra table are all exactly sin(pi*k/N) (max error < 1e-7,
     float32 precision) -- which is what an analysis/synthesis window
     must be.  The report's quoted values are in fact rotate-T1
     coefficients (e.g. its "fivepone T1" first values equal rotate T1
     step-26 row re-parts: file offset 0x55010 = vaddr 0x65010 =
     rotate-T1 base 0x58810 + 25*512 floats).
  2. The machine code: ``fivepone_init`` computes the table pointers
     with ADRP to pages 0x55000/0x56000 (+0x10 / -0x100 / +0xf00),
     i.e. vaddrs 0x55010/0x56010/0x57010; ``rotate_init`` ADRP to
     0x58000/0x71000/0x89000/0xa3000 (+0x10/+0x810/+0x710/+0x100...);
     ``ultra_freq_init`` ADRP to 0xbc000 + 0x810 = 0xbc810.  Those are
     vaddrs; Ghidra shows them +0x100000.  File offsets follow from the
     segment map (readelf: .data vaddr 0x55000 <-> file offset 0x45000).
  3. The .so SHA-256 matches the report (f368b7a6...), so this is the
     same binary Ghidra analysed; only the extraction rule was wrong.

  The ultra table is the sharpest proof: Ghidra 0x1bc810 - 0x100000 =
  file offset 0xbc810 is PAST THE END of the 710272-byte file, while
  0x1bc810 - 0x110000 = 0xac810 holds exactly sin(pi*k/512) for
  k=0..511 and ends exactly at the end of the file's data segment.

Output: fft_tables.npz (float32 arrays) + fft_tables.json (sidecar with
Ghidra addresses, file offsets, shapes and the notes above).  Run:

  python3 extract_fft_tables.py [path/to/libvivomusicvafx.so]

Defaults to the unpacked APK copy; writes next to this script.
The script self-checks: .so SHA-256, the three sine windows, and that
no table read runs past the end of the file.
"""
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

SO_DEFAULT = "/home/hatch/workspace/rea-music-effects/work/apk/lib/arm64-v8a/libvivomusicvafx.so"
SO_SHA256 = "f368b7a6374dab8e4185cd42558f6e44692c2b7a144b72b7503657283a6ec16d"

# Ghidra address -> (array name, float count).  .data tables:
# file offset = Ghidra address - 0x110000 (see module docstring).
TABLES = {
    "fivepone_t1": (0x155010, 1024),
    "fivepone_t2": (0x156010, 1024),
    "fivepone_t3": (0x157010, 1024),
    "rotate_mid": (0x158010, 512),
    "rotate_t1": (0x158810, 51 * 512),
    "rotate_t2": (0x171810, 51 * 512),
    "rotate_t3": (0x18A810, 51 * 512),
    "rotate_t4": (0x1A3810, 51 * 512),
    "ultra_win": (0x1BC810, 512),
}
DATA_OFFSET = 0x110000  # Ghidra addr - file offset, for .data tables only


def file_offset(ghidra_addr: int) -> int:
    return ghidra_addr - DATA_OFFSET


def extract(so_path: Path):
    """Return (arrays dict[str, float32 ndarray], sidecar dict)."""
    data = so_path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    arrays = {}
    entries = {}
    for name, (ghidra, count) in TABLES.items():
        off = file_offset(ghidra)
        if off < 0 or off + 4 * count > len(data):
            raise ValueError(
                f"{name}: Ghidra {ghidra:#x} -> file offset {off:#x} "
                f"({count} floats) runs past the end of the file "
                f"({len(data)} bytes)")
        arr = np.frombuffer(data, dtype="<f4", count=count, offset=off).copy()
        arrays[name] = arr
        entries[name] = {
            "ghidra_address": hex(ghidra),
            "file_offset": hex(off),
            "count_floats": count,
            "bytes": 4 * count,
            "min": float(arr.min()),
            "max": float(arr.max()),
            "mean": float(arr.mean()),
            "first_8": [float(v) for v in arr[:8]],
        }
    sidecar = {
        "source": str(so_path),
        "source_sha256": sha,
        "source_sha256_expected": SO_SHA256,
        "sha256_match": sha == SO_SHA256,
        "addressing": (
            "Ghidra address = vaddr + 0x100000; .data tables: "
            "file offset = Ghidra address - 0x110000 "
            "(second LOAD segment: p_vaddr = file offset + 0x10000). "
            "The blanket 'Ghidra = file offset + 0x100000' rule in "
            "REPORT.md is only true for .text/.rodata; applying it to "
            "these .data tables reads 0x10000 bytes too far and returns "
            "rotate-T1 coefficients instead of the fivepone/rotate "
            "windows (see module docstring for the evidence)."
        ),
        "tables": entries,
        "notes": {
            "fivepone_t1": "sine window sin(pi*k/1024), k=0..1023; "
                           "analysis window (fivepone_process packing) and "
                           "synthesis window (overlap-add).",
            "fivepone_t2": "per-bin complex coefficients, interleaved "
                           "[re0, im0, re1, im1, ...] for bins 0..511; "
                           "bin 512 (Nyquist) reads past the table: "
                           "T2[1024..1025] = fivepone_t3[0..1].",
            "fivepone_t3": "per-bin complex coefficients, interleaved, "
                           "as fivepone_t2; bin 512 reads T3[1024..1025] "
                           "= rotate_mid[0..1] (tables are adjacent).",
            "rotate_mid": "sine window sin(pi*k/512), k=0..511; applied "
                          "to mid=(L+R)/2 at packing and to both IFFT "
                          "outputs at overlap-add.",
            "rotate_t1..t4": "per-step coefficient tables, 51 rows x 512 "
                             "floats. Step s (1..51) reads float index "
                             "k+(s-1)*512 for bins k=0..256; "
                             "outL=(T1+i*T2)*X, outR=(T3+i*T4)*X. "
                             "Only steps 1..50 are ever used (see fft_fx.py); "
                             "row 51 is dead data.",
            "ultra_win": "sine window sin(pi*k/512), k=0..511; analysis "
                         "and synthesis window.",
        },
    }
    return arrays, sidecar


def self_check(arrays: dict, sidecar: dict) -> list:
    """Verify the extracted tables; return a list of failure strings."""
    failures = []
    if not sidecar["sha256_match"]:
        failures.append(
            f".so SHA-256 mismatch: got {sidecar['source_sha256']}, "
            f"expected {SO_SHA256}")
    # The three windows must be exact sine windows (float32 precision).
    for name, n in (("fivepone_t1", 1024), ("rotate_mid", 512),
                    ("ultra_win", 512)):
        k = np.arange(n, dtype=np.float64)
        expect = np.sin(np.pi * k / n)
        err = float(np.max(np.abs(arrays[name].astype(np.float64) - expect)))
        if err > 1e-6:
            failures.append(f"{name} is not sin(pi*k/{n}): max err {err:.3g}")
    return failures


def main() -> int:
    so_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(SO_DEFAULT)
    arrays, sidecar = extract(so_path)
    failures = self_check(arrays, sidecar)
    npz_path = Path(__file__).with_name("fft_tables.npz")
    json_path = Path(__file__).with_name("fft_tables.json")
    np.savez(npz_path, **arrays)
    json_path.write_text(json.dumps(sidecar, indent=1, ensure_ascii=False))
    print(f"wrote {npz_path} ({npz_path.stat().st_size} bytes)")
    print(f"wrote {json_path} ({json_path.stat().st_size} bytes)")
    for name, (ghidra, count) in TABLES.items():
        e = sidecar["tables"][name]
        print(f"  {name:12s} Ghidra {ghidra:#x} file {e['file_offset']} "
              f"{count} floats  min {e['min']:+.4f} max {e['max']:+.4f}")
    if failures:
        print("SELF-CHECK FAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("self-check OK: .so SHA-256 matches the report; fivepone_t1, "
          "rotate_mid and ultra_win are exact sine windows "
          "sin(pi*k/N) (max err < 1e-6).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
