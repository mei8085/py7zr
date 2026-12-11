#!/usr/bin/env python3
"""Minimal extraction target for memray."""
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")
import py7zr
import py7zr.compressor as compmod

_block = int(os.environ.get("SZD_BLOCK", "0"))
if _block:
    compmod.get_default_blocksize = lambda: _block

archive = sys.argv[1]
outdir = Path(sys.argv[2])
password = sys.argv[3] if len(sys.argv) > 3 else None
if outdir.exists():
    shutil.rmtree(outdir)
outdir.mkdir(parents=True)
with py7zr.SevenZipFile(archive, "r", password=password) as z:
    z.extractall(path=outdir)
print("done")
