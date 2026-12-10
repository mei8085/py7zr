#
# p7zr library
#
# Copyright (c) 2026 Hiroshi Miura <miurahr@linux.com>
#
# This library is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 2.1 of the License, or (at your option) any later version.
#
# This library is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public
# License along with this library; if not, write to the Free Software
# Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02110-1301  USA
"""Archive-wide decompression budget shared by serial, threaded and
multiprocessing extraction.

The budget counts every decompressed byte, regardless of whether it is
written to disk, to an in-memory writer or discarded (CRC check).  The same
total-bytes meaning therefore applies to all three execution modes.
"""

from __future__ import annotations

import threading
from multiprocessing import Event as MPEvent
from multiprocessing import Value as MPValue
from typing import Protocol

from py7zr.exceptions import DecompressionBombError


class ExtractBudget(Protocol):
    """Common interface implemented by the thread and process budgets."""

    limit: int | None

    def raise_if_aborted(self) -> None: ...

    def charge(self, size: int) -> None:
        """Account *size* newly decompressed bytes or raise
        :class:`~py7zr.exceptions.DecompressionBombError` when the archive
        wide limit would be exceeded.  Also raises once the budget has been
        aborted because another worker failed."""
        ...

    def abort(self) -> None: ...


class ThreadExtractBudget:
    """Extraction budget used for serial and multi-threaded extraction.

    A single instance is shared between worker threads, so the running total
    is process-global and updated under a lock.
    """

    def __init__(self, limit: int | None) -> None:
        self.limit = limit
        self._total = 0
        self._lock = threading.Lock()
        self._abort = threading.Event()

    def raise_if_aborted(self) -> None:
        if self._abort.is_set():
            raise DecompressionBombError("Extraction aborted: another worker exceeded the decompression size limit")

    def charge(self, size: int) -> None:
        self.raise_if_aborted()
        if self.limit is None:
            return
        with self._lock:
            new_total = self._total + size
            if new_total > self.limit:
                # Mark the budget before raising so that sibling threads stop
                # writing as soon as they reach their next chunk boundary.
                self._abort.set()
                raise DecompressionBombError(
                    f"Extraction aborted: decompressed size {new_total} exceeds limit of {self.limit} bytes"
                )
            self._total = new_total

    def abort(self) -> None:
        self._abort.set()


class ProcessExtractBudget:
    """Extraction budget used for multiprocessing extraction.

    The counter, lock and abort flag live in shared memory and are inherited
    by (or, with the spawn start method, re-created from reducers in) every
    worker process.  All workers therefore draw from a single archive-wide
    budget instead of each process keeping its own copy.
    """

    def __init__(self, limit: int | None) -> None:
        self.limit = limit
        # signed 64-bit shared counter; the ctypes object is accessed via .value
        self._total = MPValue("q", 0)
        self._abort = MPEvent()

    def raise_if_aborted(self) -> None:
        if self._abort.is_set():
            raise DecompressionBombError("Extraction aborted: another worker exceeded the decompression size limit")

    def charge(self, size: int) -> None:
        self.raise_if_aborted()
        if self.limit is None:
            return
        # MPValue exposes its lock through get_lock(); the whole read-modify
        # write must be atomic so concurrent workers cannot both pass the
        # check and overshoot the limit.
        with self._total.get_lock():
            new_total = self._total.value + size
            if new_total > self.limit:
                self._abort.set()
                raise DecompressionBombError(
                    f"Extraction aborted: decompressed size {new_total} exceeds limit of {self.limit} bytes"
                )
            self._total.value = new_total

    def abort(self) -> None:
        self._abort.set()


def make_extract_budget(mp: bool, limit: int | None) -> ExtractBudget:
    """Create a budget appropriate for the requested concurrency mode."""
    if mp:
        return ProcessExtractBudget(limit)
    return ThreadExtractBudget(limit)
