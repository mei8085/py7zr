#!/usr/bin/env python3
"""Profile py7zr solid extraction memory with tracemalloc + RSS sampling."""
import linecache
import os
import resource
import sys
import threading
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")

import psutil
import py7zr

archive = sys.argv[1]
outdir = Path(sys.argv[2])
password = sys.argv[3] if len(sys.argv) > 3 else None

import shutil
if outdir.exists():
    shutil.rmtree(outdir)
outdir.mkdir(parents=True)

proc = psutil.Process()
rss_series = []
stop = threading.Event()

def sampler():
    while not stop.is_set():
        rss_series.append((time.perf_counter(), proc.memory_info().rss))
        stop.wait(0.01)

th = threading.Thread(target=sampler, daemon=True)
th.start()

tracemalloc.start(10)
snap0 = tracemalloc.take_snapshot()
t0 = time.perf_counter()
with py7zr.SevenZipFile(archive, "r", password=password) as z:
    z.extractall(path=outdir)
elapsed = time.perf_counter() - t0
snap1 = tracemalloc.take_snapshot()
stop.set()
th.join()

print(f"elapsed={elapsed:.3f}s ru_maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB")
peak_rss = max(r for _, r in rss_series)
print(f"sampled rss peak={peak_rss/2**20:.1f} MiB; samples={len(rss_series)}")
# RSS at coarse intervals
t_start = rss_series[0][0]
for frac in [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]:
    target_t = t_start + elapsed * frac
    r = min(rss_series, key=lambda x: abs(x[0] - target_t))[1]
    print(f"  t={frac:.2f} rss={r/2**20:.1f} MiB")

print("\n=== top tracemalloc allocations at END (current) ===")
stats = snap1.statistics("lineno")
for s in stats[:25]:
    print(f"{s.size/1024:9.1f} KiB  {s.count:7d}  {s.traceback.format()[0].strip() if s.traceback else ''}")

print("\n=== top delta vs start ===")
deltas = snap1.compare_to(snap0, "lineno")
for s in deltas[:25]:
    if s.size_diff > 0:
        print(f"+{s.size_diff/1024:9.1f} KiB  count_diff={s.count_diff:7d}  {s.traceback.format()[0].strip() if s.traceback else ''}")
