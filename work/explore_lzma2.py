#!/usr/bin/env python3
"""Determine lzma.LZMADecompressor max_length input buffering semantics."""
import lzma
import os
import random
import resource
import sys

import psutil

mode = sys.argv[1] if len(sys.argv) > 1 else "py7zr"
N = 8000
rng = random.Random(1234)
blocks = [rng.randbytes(4096) for _ in range(N)]
original = b"".join(blocks)
filt = [{"id": lzma.FILTER_LZMA2, "preset": 7 | lzma.PRESET_DEFAULT}]
comp = lzma.LZMACompressor(format=lzma.FORMAT_RAW, filters=filt)
stream = comp.compress(original) + comp.flush()
del blocks, original
print(f"stream={len(stream)} bytes; rss after build={psutil.Process().memory_info().rss/2**20:.1f} MiB", flush=True)

dec = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filt)
out = bytearray()
chunk = 1 << 20
pos = 0
calls = 0
feed_calls = 0

if mode == "py7zr":
    # Exactly mimic SevenZipDecompressor + Worker: per-member max_length=4096,
    # each call reads up to block_size=1MB fresh slice (pos advanced by read).
    while len(out) < 32768000:
        if pos < len(stream):
            d = stream[pos:pos + chunk]
            pos += len(d)
            feed_calls += 1
        else:
            d = b""
        tmp = dec.decompress(d, 4096)
        calls += 1
        out.extend(tmp)
elif mode == "once":
    # Feed whole stream once with max_length=4096, then keep calling with b""
    tmp = dec.decompress(stream, 4096)
    calls += 1
    out.extend(tmp)
    while len(out) < 32768000:
        tmp = dec.decompress(b"", 4096)
        calls += 1
        if not tmp:
            print("no output but not done; eof=", dec.eof)
            break
        out.extend(tmp)
elif mode == "unlimited":
    # Feed 1MB chunks with no max_length
    while pos < len(stream):
        d = stream[pos:pos + chunk]
        pos += len(d)
        tmp = dec.decompress(d)
        calls += 1
        out.extend(tmp)
    out.extend(dec.flush() if hasattr(dec, "flush") else b"")

expected_len = 32768000
print(f"mode={mode} calls={calls} feed_calls={feed_calls} out_len={len(out)} eof={dec.eof}", flush=True)
# Verify content by rebuilding expected (deterministic seed)
rng2 = random.Random(1234)
ok = True
for i in range(N):
    exp = rng2.randbytes(4096)
    if bytes(out[i*4096:(i+1)*4096]) != exp:
        ok = False
        print(f"CONTENT MISMATCH at block {i}")
        break
print("content_ok=", ok)
print(f"ru_maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB")
print(f"rss_end={psutil.Process().memory_info().rss/2**20:.1f} MiB")
