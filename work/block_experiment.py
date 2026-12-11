#!/usr/bin/env python3
"""Experiment: patch SZD block size, extract, verify, report RSS/time.

Env SZD_BLOCK overrides the decompressor read block size.
"""
import hashlib
import json
import os
import resource
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")

import py7zr
import py7zr.compressor as compmod

block = int(os.environ.get("SZD_BLOCK", "0"))
if block:
    compmod.get_default_blocksize = lambda: block
    # py7zr.py imports get_memory_limit etc.; block size only used in compressor
    print(f"[experiment] patched get_default_blocksize -> {block}", flush=True)

archive = sys.argv[1]
outdir = Path(sys.argv[2])
password = sys.argv[3] if len(sys.argv) > 3 else None
if outdir.exists():
    shutil.rmtree(outdir)
outdir.mkdir(parents=True)

t0 = time.perf_counter()
err = None
try:
    with py7zr.SevenZipFile(archive, "r", password=password) as z:
        z.extractall(path=outdir)
except Exception as e:
    err = f"{type(e).__name__}: {e}"
elapsed = time.perf_counter() - t0

# verify hashes
expected = {}
for line in Path("/srv/fb2/mei8085/1043-py7zr-4-67f8fff7/work/expected-hashes.txt").read_text().splitlines():
    n, h = line.split()
    expected[n] = h
root = outdir / "solid"
bad = 0
for n, h in expected.items():
    p = root / n
    if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
        bad += 1

print("RESULT " + json.dumps({
    "block": block or "default(1MiB)",
    "elapsed": round(elapsed, 3),
    "ru_maxrss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    "hash_bad": bad,
    "error": err,
}))
sys.exit(1 if err or bad else 0)
