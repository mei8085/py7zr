import lzma, os, random, resource

# Build a raw LZMA2 stream of 8000 x 4096 random-ish blocks via one compressor
random.seed(1)
blocks = [bytes(random.getrandbits(8) for _ in range(4096)) for _ in range(8000)]
data = b"".join(blocks)
filt = [{"id": lzma.FILTER_LZMA2, "preset": 7 | lzma.PRESET_DEFAULT}]
comp = lzma.LZMACompressor(format=lzma.FORMAT_RAW, filters=filt)
stream = comp.compress(data) + comp.flush()
print("input bytes:", len(data), "compressed:", len(stream))

# Simulate py7zr SevenZipDecompressor pattern: feed 1MB chunks, max_length=4096 per file
dec = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filt)
out_total = 0
feed = 0
chunk = 1 << 20
pos = 0
calls = 0
while out_total < len(data):
    maxlen = 4096
    if pos < len(stream):
        d = stream[pos:pos+chunk]
        pos += len(d)
    else:
        d = b""
    tmp = dec.decompress(d, maxlen)
    calls += 1
    out_total += len(tmp)
    # inspect internal state
    if calls < 5 or calls % 1000 == 0:
        print(f"call {calls}: fed={len(d)} got={len(tmp)} out_total={out_total} eof={dec.eof} unused={len(dec.unused_data)}")
print("done calls:", calls, "out:", out_total)
print("maxrss KB:", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
