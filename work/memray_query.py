#!/usr/bin/env python3
"""Query memray capture for largest allocations and their stacks."""
import sys
from memray import FileReader

path = sys.argv[1]
reader = FileReader(path)
print("metadata:", reader.metadata)

# Collect allocation records
allocs = []
for rec in reader.get_allocation_records():
    allocs.append(rec)
print("records:", len(allocs))

# Largest by size
big = sorted(allocs, key=lambda r: r.size, reverse=True)[:30]
for r in big:
    print("\n=== size=", r.size, "tid=", r.tid, "allocator=", r.allocator)
    for fr in r.stack_trace()[:16]:
        print("   PY", fr)
    nst = r.native_stack_trace()
    if nst:
        print("   -- native --")
        for fr in nst[:12]:
            print("   N", fr)
