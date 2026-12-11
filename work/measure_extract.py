#!/usr/bin/env python3
"""Extract an archive and report peak RSS + verify member hashes.

Usage: measure_extract.py <archive.7z> <outdir> [password] [--check-hashes]
Prints a JSON line at the end with timing and memory stats.
"""
import hashlib
import json
import os
import resource
import shutil
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")

import psutil
import py7zr

archive = Path(sys.argv[1])
outdir = Path(sys.argv[2])
password = sys.argv[3] if len(sys.argv) > 3 and not sys.argv[3].startswith("--") else None
check = "--check-hashes" in sys.argv

if outdir.exists():
    shutil.rmtree(outdir)
outdir.mkdir(parents=True)

proc = psutil.Process()
rss_max = 0
stop = threading.Event()


def sampler():
    global rss_max
    while not stop.is_set():
        try:
            rss = proc.memory_info().rss
            if rss > rss_max:
                rss_max = rss
        except Exception:
            pass
        stop.wait(0.005)


t = threading.Thread(target=sampler, daemon=True)
t.start()
t0 = time.perf_counter()
error = None
try:
    with py7zr.SevenZipFile(archive, "r", password=password) as z:
        z.extractall(path=outdir)
except Exception as e:  # noqa
    error = f"{type(e).__name__}: {e}"
finally:
    elapsed = time.perf_counter() - t0
    stop.set()
    t.join(timeout=1)

ru_maxrss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
result = {
    "archive": str(archive),
    "elapsed_s": round(elapsed, 3),
    "ru_maxrss_mib": round(ru_maxrss_kb / 1024, 1),
    "sampled_rss_max_mib": round(rss_max / (1 << 20), 1),
    "error": error,
}

if check and error is None:
    expected = {}
    for line in Path("/srv/fb2/mei8085/1043-py7zr-4-67f8fff7/work/expected-hashes.txt").read_text().splitlines():
        name, h = line.split()
        expected[name] = h
    # extraction root is outdir/solid/m*.bin (arcname="solid")
    root = outdir / "solid"
    mismatches = []
    found = 0
    for name, h in expected.items():
        p = root / name
        if not p.exists():
            mismatches.append(f"missing {name}")
            continue
        found += 1
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        if got != h:
            mismatches.append(f"hash mismatch {name}")
    result["verified"] = found
    result["mismatches"] = mismatches[:5]
    if mismatches:
        result["error"] = "verification failed: " + "; ".join(mismatches[:3])

print("RESULT_JSON " + json.dumps(result))
sys.exit(1 if error else 0)
