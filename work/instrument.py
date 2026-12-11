#!/usr/bin/env python3
"""Instrument real py7zr extraction: log per-member RSS and decompressor state."""
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")

import psutil
import py7zr
import py7zr.compressor as compmod
import py7zr.py7zr as p7

archive = sys.argv[1]
outdir = Path(sys.argv[2])
password = sys.argv[3] if len(sys.argv) > 3 else None

import shutil
if outdir.exists():
    shutil.rmtree(outdir)
outdir.mkdir(parents=True)

proc = psutil.Process()
logs = []

orig_szd = compmod.SevenZipDecompressor.decompress
call_count = [0]

def wrapped_szd(self, fp, max_length=-1):
    before_buf = len(self._buf) - self._pos
    rss_before = proc.memory_info().rss
    res = orig_szd(self, fp, max_length)
    after_buf = len(self._buf) - self._pos
    call_count[0] += 1
    if call_count[0] <= 30 or call_count[0] % 500 == 0:
        logs.append((call_count[0], max_length, len(res), before_buf, after_buf,
                     len(self._unused), self.consumed, self.input_size,
                     round(rss_before / 2**20, 1), round(proc.memory_info().rss / 2**20, 1)))
    return res

compmod.SevenZipDecompressor.decompress = wrapped_szd

orig_wd = p7.Worker.decompress
member_logs = []

def wrapped_wd(self, fp, folder, fq, size, compressed_size, src_end, q=None):
    rss0 = proc.memory_info().rss
    r = orig_wd(self, fp, folder, fq, size, compressed_size, src_end, q)
    member_logs.append((size, compressed_size, round(rss0 / 2**20, 1),
                        round(proc.memory_info().rss / 2**20, 1),
                        len(folder.decompressor._buf) if folder.decompressor else -1,
                        folder.decompressor.consumed if folder.decompressor else -1))
    return r

p7.Worker.decompress = wrapped_wd

t0 = time.perf_counter()
with py7zr.SevenZipFile(archive, "r", password=password) as z:
    z.extractall(path=outdir)
elapsed = time.perf_counter() - t0

print(f"elapsed={elapsed:.2f}s ru_maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB")
print(f"total SZD.decompress calls={call_count[0]} members={len(member_logs)}")
print("\n-- first 12 member boundaries (size, comp_size, rss_before, rss_after, buf_len, consumed) --")
for m in member_logs[:12]:
    print(m)
print("\n-- every 500th member --")
for i, m in enumerate(member_logs):
    if (i + 1) % 500 == 0 or i == len(member_logs) - 1:
        print(i + 1, m)
print("\n-- SZD call samples (call, maxlen, reslen, buf_before, buf_after, unused, consumed, input_size, rss_b, rss_a) --")
for row in logs[:20]:
    print(row)
print("...")
for row in logs[-10:]:
    print(row)
