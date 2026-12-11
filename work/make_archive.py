#!/usr/bin/env python3
"""Create a solid 7z archive with N small random 4KiB members.

Usage: make_archive.py <archive.7z> <mode> [password]
mode: lzma2 | bcj_lzma2 | copy | encrypted_lzma2 | encrypted_bcj
"""
import hashlib
import lzma
import os
import random
import shutil
import sys
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")

import py7zr
from py7zr.properties import FILTER_LZMA2, FILTER_X86, FILTER_CRYPTO_AES256_SHA256, FILTER_COPY

PRESET7 = 7 | lzma.PRESET_DEFAULT

N = 8000
MEMBER = 4096

work = Path("/srv/fb2/mei8085/1043-py7zr-4-67f8fff7/work")
src = work / "src-tree"
if src.exists():
    shutil.rmtree(src)
src.mkdir(parents=True)

seed = int(os.environ.get("SEED", "1234"))
rng = random.Random(seed)
hashes = {}
for i in range(N):
    payload = rng.randbytes(MEMBER)
    hashes[f"m{i:05d}.bin"] = hashlib.sha256(payload).hexdigest()
    (src / f"m{i:05d}.bin").write_bytes(payload)

(work / "expected-hashes.txt").write_text(
    "\n".join(f"{name} {h}" for name, h in sorted(hashes.items())) + "\n"
)

archive_path = Path(sys.argv[1])
mode = sys.argv[2]
password = sys.argv[3] if len(sys.argv) > 3 else None
if archive_path.exists():
    archive_path.unlink()

if mode == "lzma2":
    filters = [{"id": FILTER_LZMA2, "preset": 7 | lzma.PRESET_DEFAULT}]
    kw = {}
elif mode == "bcj_lzma2":
    filters = [{"id": FILTER_X86}, {"id": FILTER_LZMA2, "preset": 7 | lzma.PRESET_DEFAULT}]
    kw = {}
elif mode == "copy":
    filters = [{"id": FILTER_COPY}]
    kw = {}
elif mode == "encrypted_lzma2":
    filters = [{"id": FILTER_LZMA2, "preset": 7 | lzma.PRESET_DEFAULT},
               {"id": FILTER_CRYPTO_AES256_SHA256}]
    kw = {"password": password or "secret"}
elif mode == "encrypted_bcj":
    filters = [{"id": FILTER_X86}, {"id": FILTER_LZMA2, "preset": 7 | lzma.PRESET_DEFAULT},
               {"id": FILTER_CRYPTO_AES256_SHA256}]
    kw = {"password": password or "secret"}
else:
    raise SystemExit(f"unknown mode {mode}")

with py7zr.SevenZipFile(archive_path, "w", filters=filters, **kw) as z:
    z.writeall(src, arcname="solid")

print(f"created {archive_path} mode={mode} size={archive_path.stat().st_size}")
