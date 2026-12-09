# Malformed archive header test cases
#
# Every test here feeds a truncated or hostile header to the parser and asserts
# that it is rejected with Bad7zFile.  A 7z header is parsed in full by
# SevenZipFile() before a single byte is extracted, so anything reachable from
# here runs against an attacker-supplied file that the caller has not yet
# chosen to trust.
#
# Attacks on archive *content* -- path traversal, symlink escapes, zip-slip --
# belong in test_badfiles.py instead.
import io
import os

import pytest

import py7zr.archiveinfo
from py7zr import SevenZipFile
from py7zr.exceptions import Bad7zFile
from py7zr.helpers import calculate_crc32

testdata_path = os.path.join(os.path.dirname(__file__), "data")

# A UINT64 whose first byte is 0xff is followed by 8 raw bytes, so this is the
# shortest encoding of 2**64-1 and the cheapest way to ask for a huge allocation.
HUGE_UINT64 = b"\xff" + b"\xff" * 8


def _craft_archive(nextheader: bytes, packed: bytes = b"") -> bytes:
    """Build a 7z file whose signature header CRC is valid but whose next header is hostile.

    The signature header CRC is checked before the next header is parsed, so it has
    to be correct for the parser to reach the code under test.  calccrc() computes
    it the same way the writer does.
    """
    sig = py7zr.archiveinfo.SignatureHeader()
    sig.nextheaderofs = len(packed)
    sig.calccrc(len(nextheader), calculate_crc32(nextheader))
    buf = io.BytesIO()
    sig.write(buf)
    buf.seek(32)
    buf.write(packed)
    buf.write(nextheader)
    return buf.getvalue()


# PackInfo/UnpackInfo describing a single COPY-coded folder over 16 packed bytes
_PACK_INFO = b"\x06\x00\x01\x09\x10\x00"
_UNPACK_INFO = b"\x07\x0b\x01\x00\x01\x01\x00"


#
# Parser level: hand-built byte strings driven straight into an archiveinfo class.
# These pin the precise structure that is rejected, without the noise of a
# surrounding archive.
#


@pytest.mark.security
def test_filesinfo_numfiles_bomb():
    # numfiles = 2**64-1 declared in 9 bytes
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.FilesInfo.retrieve(io.BytesIO(HUGE_UINT64 + b"\x00"))


@pytest.mark.security
def test_filesinfo_numfiles_not_backed_by_input():
    # numfiles = 255 is modest, but only one byte of payload follows it
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.FilesInfo.retrieve(io.BytesIO(b"\x80\xff" + b"\x00"))


@pytest.mark.security
def test_filesinfo_property_size_bomb():
    # one file, then a property claiming to be 2**64-1 bytes long
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.FilesInfo.retrieve(io.BytesIO(b"\x01\x0e" + HUGE_UINT64 + b"\x00"))


@pytest.mark.security
def test_unpackinfo_numfolders_bomb():
    # UnpackInfo._read consumes the FOLDER id itself
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.UnpackInfo.retrieve(io.BytesIO(b"\x0b" + HUGE_UINT64 + b"\x00"))


@pytest.mark.security
def test_substreamsinfo_num_unpackstreams_bomb():
    folders = [py7zr.archiveinfo.Folder()]
    folders[0].unpacksizes = [1]
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.SubstreamsInfo.retrieve(io.BytesIO(b"\x0d" + HUGE_UINT64 + b"\x00"), 1, folders)


@pytest.mark.security
def test_substreamsinfo_substream_total_bomb():
    # each folder's count is small, but the sum is what sizes the digest vectors
    folders = []
    for _ in range(4):
        folder = py7zr.archiveinfo.Folder()
        folder.unpacksizes = [1]
        folders.append(folder)
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.SubstreamsInfo.retrieve(io.BytesIO(b"\x0d\x7f\x7f\x7f\x7f\x00"), 4, folders)


@pytest.mark.security
@pytest.mark.parametrize(
    "blob, reason",
    [
        (HUGE_UINT64, "num_coders"),
        (b"\x01\x11\x21" + HUGE_UINT64 + HUGE_UINT64, "numinstreams/numoutstreams"),
        (b"\x01\x21\x21" + HUGE_UINT64, "coder property length"),
    ],
)
def test_folder_count_bombs(blob, reason):
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.Folder.retrieve(io.BytesIO(blob))


@pytest.mark.security
def test_read_crcs_bomb():
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.read_crcs(io.BytesIO(b"\x00\x00\x00\x00"), 1 << 40)


@pytest.mark.security
def test_read_boolean_all_defined_bomb():
    # with checkall the all-defined byte returns [True] * count without reading
    # any further input at all
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.read_boolean(io.BytesIO(b"\x01"), 1 << 40, checkall=True)


@pytest.mark.security
def test_truncated_folder_raises_bad7zfile():
    # walking off the end of the header used to surface a bare TypeError from
    # ord(b"") rather than Bad7zFile
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.Folder.retrieve(io.BytesIO(b"\x02\x01\x00"))


@pytest.mark.security
def test_truncated_uint64_raises_bad7zfile():
    # first byte announces trailing bytes that are not there
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.read_uint64(io.BytesIO(b"\xc0\x01"))


@pytest.mark.security
def test_unterminated_utf16_raises_bad7zfile():
    # an unterminated name used to spin to MAX_LENGTH and then seek before the
    # start of the buffer, raising ValueError
    with pytest.raises(Bad7zFile):
        py7zr.archiveinfo.read_utf16(io.BytesIO(b"t\x00e\x00s\x00t\x00"))


#
# Whole file level: a complete 7z file through the public constructor.  These
# prove the parser-level guards are actually reachable by an attacker, which the
# tests above do not.
#


@pytest.mark.security
def test_truncated_signature_header():
    # a file with the 7z magic but a signature header truncated before its
    # uint32/uint64 fields used to raise a bare struct.error instead of Bad7zFile
    magic = b"7z\xbc\xaf\x27\x1c\x00\x04"
    for data in (magic, magic + b"\x00" * 10):
        with pytest.raises(Bad7zFile):
            SevenZipFile(io.BytesIO(data), "r")


@pytest.mark.security
def test_header_numfiles_bomb():
    # FILES_INFO declaring 2**64-1 files; used to allocate that many dicts
    nextheader = b"\x01\x05" + HUGE_UINT64 + b"\x00\x00"
    with pytest.raises(Bad7zFile):
        SevenZipFile(io.BytesIO(_craft_archive(nextheader)), "r")


@pytest.mark.security
def test_next_header_size_exceeds_archive():
    # fp.read() pre-allocates, so an oversized nextheadersize must be caught first
    sig = py7zr.archiveinfo.SignatureHeader()
    sig.nextheaderofs = 0
    sig.calccrc(1 << 62, 0)
    buf = io.BytesIO()
    sig.write(buf)
    with pytest.raises(Bad7zFile):
        SevenZipFile(io.BytesIO(buf.getvalue()), "r")


@pytest.mark.security
def test_encoded_header_size_bomb():
    # encoded header declaring a 2**64-1 byte decoded size
    nextheader = b"\x17" + _PACK_INFO + _UNPACK_INFO + b"\x0c" + HUGE_UINT64 + b"\x00\x00"
    with pytest.raises(Bad7zFile):
        SevenZipFile(io.BytesIO(_craft_archive(nextheader, packed=b"\x00" * 16)), "r")


@pytest.mark.security
def test_encoded_header_truncated_stream_does_not_hang():
    # decoded size 1000 but only 16 packed bytes exist.  The decompressor returns
    # b"" forever once the packed stream is spent, which used to spin the loop in
    # Header._read at 100% CPU indefinitely.  The timeout marker is the assertion:
    # without the no-progress guard this test never returns.
    nextheader = b"\x17" + _PACK_INFO + _UNPACK_INFO + b"\x0c\x83\xe8\x00\x00"
    with pytest.raises(Bad7zFile):
        SevenZipFile(io.BytesIO(_craft_archive(nextheader, packed=b"\x00" * 16)), "r")


#
# Truncation: every proper prefix of a valid archive is a bad archive, whichever
# header form it uses.  All of these surfaced as struct.error, TypeError or
# UnicodeDecodeError from deep inside the parser before.
#


@pytest.mark.security
@pytest.mark.parametrize(
    "filename",
    ["copy.7z", "github_14.7z", "extra_payload_data.7z", "empty.7z"],
)
def test_every_truncation_of_small_archive_is_bad7zfile(filename, tmp_path):
    path = os.path.join(testdata_path, filename)
    with open(path, "rb") as fp:
        data = fp.read()
    for length in range(0, len(data)):
        with pytest.raises(Bad7zFile):
            with SevenZipFile(io.BytesIO(data[:length]), "r") as archive:
                archive.extractall(path=tmp_path)


@pytest.mark.security
def test_every_truncation_fails_fast(tmp_path):
    # A truncated input must be rejected without waiting on decode work: the
    # whole prefix sweep of a small archive has to finish in seconds.
    import time

    path = os.path.join(testdata_path, "copy.7z")
    with open(path, "rb") as fp:
        data = fp.read()
    started = time.monotonic()
    for length in range(0, len(data)):
        with pytest.raises(Bad7zFile):
            with SevenZipFile(io.BytesIO(data[:length]), "r") as archive:
                archive.extractall(path=tmp_path)
    assert time.monotonic() - started < 5.0


@pytest.mark.security
def test_payload_shorter_than_declared_raises_bad7zfile(tmp_path):
    # A payload that is cut short while the header still declares the original
    # size leaves the decoder with nothing left to emit, which used to loop
    # forever in Worker.decompress.  Build such an archive by declaring 1000
    # unpacked bytes over a 16-byte COPY stream.
    import struct

    buf = io.BytesIO()
    with SevenZipFile(buf, "w", filters=[{"id": py7zr.FILTER_COPY}]) as archive:
        archive.set_encoded_header_mode(False)
        archive.writestr(b"Q" * 16, "a.txt")
    raw = buf.getvalue()
    header_offset = struct.unpack("<Q", raw[12:20])[0]
    header_start = 32 + header_offset
    header_size = struct.unpack("<Q", raw[20:28])[0]
    payload = raw[32:header_start]
    header = bytearray(raw[header_start : header_start + header_size])
    # the folder's unpack size follows the CODERS_UNPACK_SIZE id (0x0c)
    index = header.index(b"\x0c\x10")
    header[index : index + 2] = b"\x0c\x83\xe8"  # 1000
    sig = bytearray(raw[:32])
    sig[20:28] = struct.pack("<Q", len(header))
    sig[28:32] = struct.pack("<L", calculate_crc32(bytes(header)))
    sig[8:12] = struct.pack("<L", calculate_crc32(bytes(sig[12:32])))
    crafted = bytes(sig) + payload + bytes(header)
    with SevenZipFile(io.BytesIO(crafted), "r") as archive:
        assert archive.files[0].uncompressed == 1000
        with pytest.raises(Bad7zFile):
            archive.extractall(path=tmp_path)


#
# Non-format failures stay as they were: a whole archive with corrupted payload
# bytes still reports the decoder's own error, not Bad7zFile.
#


@pytest.mark.security
def test_corrupted_payload_keeps_decoder_error():
    import lzma

    path = os.path.join(testdata_path, "data_corrupted.7z")
    with pytest.raises(lzma.LZMAError):
        with SevenZipFile(path, "r") as archive:
            archive.testzip()
