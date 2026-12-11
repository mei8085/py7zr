#!/usr/bin/env python3
"""Corruption detection check: flip packed-stream bytes in solid archives and
assert extraction raises an integrity/decompression error."""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")

import py7zr
from py7zr.exceptions import CrcError, Bad7zFile, DecompressionError

WORK = Path("/srv/fb2/mei8085/1043-py7zr-4-67f8fff7/work")
CASES = [
    ("solid-lzma2.7z", None, [0.02, 0.25, 0.5, 0.75, 0.98]),
    ("solid-bcj_lzma2.7z", None, [0.02, 0.5, 0.98]),
    ("solid-encrypted_lzma2.7z", "secret", [0.02, 0.5, 0.98]),
    ("solid-encrypted_bcj.7z", "secret", [0.02, 0.5, 0.98]),
    ("solid-copy.7z", None, [0.02, 0.5, 0.98]),
]

results = []
for arc_name, pw, fractions in CASES:
    src = WORK / arc_name
    # find main packed data start/size via py7zr header
    with py7zr.SevenZipFile(src, "r", password=pw) as z:
        after = z.afterheader
        pi = z.header.main_streams.packinfo
        data_start = after + pi.packpositions[0]
        pack_size = pi.packsizes[0]
    for frac in fractions:
        corrupt = WORK / f"corrupt-{arc_name}-{frac:.2f}.7z"
        shutil.copyfile(src, corrupt)
        off = data_start + int(pack_size * frac)
        with open(corrupt, "r+b") as fh:
            fh.seek(off)
            b = fh.read(1)
            fh.seek(off)
            fh.write(bytes([b[0] ^ 0xFF]))
        out = WORK / f"corrupt-out-{arc_name}-{frac:.2f}"
        shutil.rmtree(out, ignore_errors=True)
        raised = None
        try:
            with py7zr.SevenZipFile(corrupt, "r", password=pw) as z:
                z.extractall(path=out)
        except Exception as e:  # noqa
            raised = f"{type(e).__name__}: {str(e)[:120]}"
        detected = raised is not None
        results.append((arc_name, frac, off, detected, raised))
        print(f"{'DETECTED' if detected else 'ACCEPTED!!'} {arc_name} frac={frac} off={off}")
        if raised:
            print(f"    -> {raised}")
        shutil.rmtree(out, ignore_errors=True)
        corrupt.unlink(missing_ok=True)

print("\n=== SUMMARY ===")
total = len(results)
detected = sum(1 for r in results if r[3])
print(f"corrupt cases: {detected}/{total} detected")
if detected != total:
    print("FAILURES:")
    for r in results:
        if not r[3]:
            print("  ", r)
    sys.exit(1)
