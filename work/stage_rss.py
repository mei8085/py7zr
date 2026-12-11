#!/usr/bin/env python3
"""Stage-wise RSS probe. Stage via argv: import|open|extract."""
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, "/srv/fb2/mei8085/1043-py7zr-4-67f8fff7")


def rss_kb():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return -1


stage = sys.argv[1]
archive = sys.argv[2]
print(f"stage={stage} after-import rss={rss_kb()/1024:.1f} MiB maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB", flush=True)

import py7zr  # noqa
print(f"after import py7zr rss={rss_kb()/1024:.1f} MiB maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB", flush=True)

z = py7zr.SevenZipFile(archive, "r")
print(f"after open rss={rss_kb()/1024:.1f} MiB maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB", flush=True)

if stage == "extract":
    out = Path(sys.argv[3])
    import shutil
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    z.extractall(path=out)
    print(f"after extract rss={rss_kb()/1024:.1f} MiB maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB", flush=True)
    z.close()
    print(f"after close rss={rss_kb()/1024:.1f} MiB maxrss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB", flush=True)
