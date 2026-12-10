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
"""Tests for the archive-wide decompression size budget (decompression bomb guard).

The budget must mean the same thing -- total decompressed bytes of the whole
archive -- in serial, multi-threaded and multi-process extraction, must never
let the cumulative output exceed the configured limit, and must leave no
background worker writing after the failure is reported.
"""

import os
import pathlib
import threading
import time

import pytest

import py7zr
from py7zr.budget import ProcessExtractBudget, ThreadExtractBudget, make_extract_budget
from py7zr.exceptions import DecompressionBombError

CHUNK = 64 * 1024
FOLDERS = 6


def _build_multifolder_archive(base: pathlib.Path, folders: int = FOLDERS, chunk: int = CHUNK):
    """Create an archive holding *folders* independent 7z folders.

    Each ``SevenZipFile(... "a")`` append round creates a new folder, so the
    resulting archive exercises the concurrent per-folder extraction paths.
    Data is random to avoid compression collapsing the size.
    """
    work = base / "src"
    work.mkdir()
    archive = base / "multi.7z"
    for batch in range(folders):
        folder_dir = work / f"batch{batch}"
        folder_dir.mkdir()
        (folder_dir / "file.bin").write_bytes(os.urandom(chunk))
        if batch == 0:
            with py7zr.SevenZipFile(archive, "w") as z:
                z.writeall(folder_dir, f"batch{batch}")
        else:
            with py7zr.SevenZipFile(archive, "a") as z:
                z.writeall(folder_dir, f"batch{batch}")
    with py7zr.SevenZipFile(archive) as z:
        assert len(z.header.main_streams.unpackinfo.folders) == folders
    return archive


def _total_bytes(directory: pathlib.Path) -> int:
    return sum(os.path.getsize(os.path.join(root, name)) for root, _, files in os.walk(directory) for name in files)


def _run_extract(archive, out, *, mp, limit):
    with py7zr.SevenZipFile(archive, "r", mp=mp, max_extract_size=limit) as z:
        z.extractall(path=out)


@pytest.mark.files
def test_thread_budget_is_shared_counter():
    budget = ThreadExtractBudget(1000)
    budget.charge(400)
    budget.charge(600)  # exactly at the limit is allowed
    with pytest.raises(DecompressionBombError):
        budget.charge(1)
    # once tripped, further charging keeps failing
    with pytest.raises(DecompressionBombError):
        budget.charge(1)


@pytest.mark.files
def test_process_budget_is_shared_counter():
    budget = ProcessExtractBudget(1000)
    budget.charge(400)
    budget.charge(600)
    with pytest.raises(DecompressionBombError):
        budget.charge(1)
    assert budget._total.value == 1000


@pytest.mark.files
def test_budget_factory_picks_primitives_for_mode():
    assert isinstance(make_extract_budget(False, 10), ThreadExtractBudget)
    assert isinstance(make_extract_budget(True, 10), ProcessExtractBudget)
    # no limit configured -> charging is a pass-through but abort still works
    budget = make_extract_budget(False, None)
    budget.charge(10**9)
    budget.abort()
    with pytest.raises(DecompressionBombError):
        budget.charge(1)


@pytest.mark.files
def test_budget_never_overshoots_under_contention():
    """Many threads charging concurrently can never push the total past the limit."""
    limit = 1_000_000
    budget = ThreadExtractBudget(limit)
    errors = []

    def hammer():
        try:
            for _ in range(2000):
                budget.charge(1024)
        except DecompressionBombError:
            errors.append(1)

    threads = [threading.Thread(target=hammer) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors  # at least one thread tripped the guard
    assert budget._total <= limit


@pytest.mark.files
@pytest.mark.parametrize("mp", [False, True])
def test_extract_bomb_shared_across_folders(tmp_path, mp):
    """A limit below the archive total but above one folder must still abort:
    a per-worker private counter would let every folder pass on its own."""
    archive = _build_multifolder_archive(tmp_path)
    total = FOLDERS * CHUNK
    limit = CHUNK * 2 + 1024  # two folders fit, the third trips the guard
    assert limit < total
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(DecompressionBombError):
        _run_extract(archive, out, mp=mp, limit=limit)
    # nothing beyond the budget may have landed on disk
    assert _total_bytes(out) <= limit


@pytest.mark.files
@pytest.mark.parametrize("mp", [False, True])
def test_extract_bomb_stops_all_background_workers(tmp_path, mp):
    """After the error returns, no thread/process keeps decompressing."""
    archive = _build_multifolder_archive(tmp_path, folders=8, chunk=128 * 1024)
    limit = 200 * 1024
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(DecompressionBombError):
        _run_extract(archive, out, mp=mp, limit=limit)
    sizes = []
    for _ in range(8):
        time.sleep(0.2)
        sizes.append(_total_bytes(out))
    # output must be frozen and within budget
    assert len(set(sizes)) == 1
    assert sizes[0] <= limit


@pytest.mark.files
@pytest.mark.parametrize("mp", [False, True])
def test_extract_within_limit_succeeds(tmp_path, mp):
    archive = _build_multifolder_archive(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    _run_extract(archive, out, mp=mp, limit=FOLDERS * CHUNK)  # exactly the total
    assert _total_bytes(out) == FOLDERS * CHUNK


@pytest.mark.files
def test_extract_bomb_serial_mode_via_file_object(tmp_path):
    """Passing an open file object forces the non-parallel serial path, which
    must enforce the same archive-wide total as the concurrent paths."""
    archive = _build_multifolder_archive(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    limit = CHUNK + 1
    with archive.open("rb") as fp:
        with pytest.raises(DecompressionBombError):
            with py7zr.SevenZipFile(fp, "r", max_extract_size=limit) as z:
                z.extractall(path=out)
    assert _total_bytes(out) <= limit


@pytest.mark.files
def test_extract_no_limit_keeps_working(tmp_path):
    archive = _build_multifolder_archive(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    with py7zr.SevenZipFile(archive, "r") as z:
        z.extractall(path=out)
    assert _total_bytes(out) == FOLDERS * CHUNK


@pytest.mark.files
def test_extract_bomb_with_writer_factory(tmp_path):
    """In-memory writers consume the same budget as on-disk extraction."""
    archive = _build_multifolder_archive(tmp_path)
    limit = CHUNK + 1
    factory = py7zr.io.BytesIOFactory(limit=10**9)
    with pytest.raises(DecompressionBombError):
        with py7zr.SevenZipFile(archive, "r", max_extract_size=limit) as z:
            z.extractall(factory=factory)
    written = sum(product.size() for product in factory.products.values())
    assert written <= limit
