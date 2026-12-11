#!/usr/bin/env python3
"""Clean per-member RSS curve via /proc (no psutil)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")
import py7zr
import py7zr.py7zr as p7

archive = sys.argv[1]
outdir = Path(sys.argv[2])
import shutil
if outdir.exists():
    shutil.rmtree(outdir)
outdir.mkdir(parents=True)


def rss_kb():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return -1


def hwm_kb():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    return -1


orig = p7.Worker.decompress
curve = []
n = [0]


def wrapped(self, fp, folder, fq, size, compressed_size, src_end, q=None):
    r = orig(self, fp, folder, fq, size, compressed_size, src_end, q)
    n[0] += 1
    if n[0] % 250 == 0 or n[0] <= 5 or n[0] == 8000:
        curve.append((n[0], rss_kb(), hwm_kb()))
    return r


p7.Worker.decompress = wrapped

t0 = time.perf_counter()
with py7zr.SevenZipFile(archive, "r") as z:
    z.extractall(path=outdir)
print(f"elapsed={time.perf_counter()-t0:.2f}s")
print("member, VmRSS_KiB, VmHWM_KiB:")
for row in curve:
    print(row[0], round(row[1] / 1024, 1), round(row[2] / 1024, 1))
