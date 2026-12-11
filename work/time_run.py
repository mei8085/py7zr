#!/usr/bin/env python3
"""Time a single extraction using a chosen py7zr source tree.

Usage: time_run.py <py7zr_src_dir> <archive> <outdir> [password] [verify]
Prints one JSON line with elapsed seconds and ru_maxrss MiB.
"""
import hashlib
import json
import resource
import shutil
import sys
import time
from pathlib import Path

src = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(src))

import py7zr  # noqa: E402

archive = sys.argv[2]
outdir = Path(sys.argv[3])
password = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] != "-" else None
verify = len(sys.argv) > 5 and sys.argv[5] == "verify"

if outdir.exists():
    shutil.rmtree(outdir)
outdir.mkdir(parents=True)

t0 = time.perf_counter()
err = None
try:
    with py7zr.SevenZipFile(archive, "r", password=password) as z:
        z.extractall(path=outdir)
except Exception as e:  # noqa
    err = f"{type(e).__name__}: {e}"
elapsed = time.perf_counter() - t0

bad = None
if verify and err is None:
    expected = {}
    hp = Path("/srv/fb2/mei8085/1043-py7zr-4-67f8fff7/work/expected-hashes.txt")
    for line in hp.read_text().splitlines():
        n, h = line.split()
        expected[n] = h
    root = outdir / "solid"
    bad = sum(
        1
        for n, h in expected.items()
        if not (root / n).exists() or hashlib.sha256((root / n).read_bytes()).hexdigest() != h
    )

print("TIMEJSON " + json.dumps({
    "src": str(src),
    "elapsed": round(elapsed, 4),
    "ru_maxrss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    "hash_bad": bad,
    "error": err,
}))
sys.exit(1 if err or bad else 0)
