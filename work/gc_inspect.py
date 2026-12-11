#!/usr/bin/env python3
"""After extraction, find large live bytes/bytearray objects and their referrers."""
import gc
import sys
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

z = py7zr.SevenZipFile(archive, "r", password=password)
z.extractall(path=outdir)
print("after extractall rss=", round(psutil.Process().memory_info().rss / 2**20, 1), "MiB")

# Keep z alive; inspect decompressor state
hdr = z.header
folders = hdr.main_streams.unpackinfo.folders
for fi, f in enumerate(folders):
    d = f.decompressor
    print(f"folder {fi}: SZD={d is not None}")
    if d is not None:
        print("  input_size=", d.input_size, "consumed=", d.consumed,
              "buf_len=", len(d._buf), "pos=", d._pos, "unused=", len(d._unused),
              "unpacked=", d._unpacked, "unpacksizes=", d._unpacksizes)
        for ci, c in enumerate(d.chain):
            print(f"  chain[{ci}] type={type(c).__name__}")
            if hasattr(c, "_decompressor"):
                inner = c._decompressor
                print(f"    inner={type(inner).__name__} eof={getattr(inner,'eof',None)}")

gc.collect()
print("\n=== large bytes/bytearray objects (>256KiB) ===")
large = []
for o in gc.get_objects():
    try:
        if isinstance(o, (bytes, bytearray)) and len(o) > 256 * 1024:
            large.append((len(o), type(o).__name__, id(o), o))
    except Exception:
        pass
large.sort(reverse=True)
for size, tn, oid, o in large[:20]:
    print(f"{size/1024:9.1f} KiB {tn} id={oid}")
    refs = gc.get_referrers(o)
    for r in refs[:6]:
        rs = repr(r)
        print("    <-", type(r).__name__, rs[:160].replace("\n", " "))

print("\n=== referrers of folder decompressor chain lzma objects ===")
for f in folders:
    d = f.decompressor
    if d is None:
        continue
    for c in d.chain:
        inner = getattr(c, "_decompressor", c)
        for r in gc.get_referrers(inner)[:10]:
            print("lzmadec <-", type(r).__name__, repr(r)[:200].replace("\n", " "))
