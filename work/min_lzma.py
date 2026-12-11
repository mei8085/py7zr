#!/usr/bin/env python3
"""Minimal reproduction: lzma raw LZMA2 decompress with 1MB input / max_length=4096."""
import lzma
import random
import sys

N = 8000
rng = random.Random(1234)
blocks = [rng.randbytes(4096) for _ in range(N)]
original = b"".join(blocks)
filt = [{"id": lzma.FILTER_LZMA2, "preset": 7 | lzma.PRESET_DEFAULT}]
comp = lzma.LZMACompressor(format=lzma.FORMAT_RAW, filters=filt)
stream = comp.compress(original) + comp.flush()
del blocks, original, comp

dec = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filt)
pos = 0
out_len = 0
CHUNK = 1 << 20
while out_len < 32768000:
    if pos < len(stream):
        d = stream[pos:pos + CHUNK]
        pos += len(d)
    else:
        d = b""
    tmp = dec.decompress(d, 4096)
    out_len += len(tmp)
print("done", out_len, "eof", dec.eof)
