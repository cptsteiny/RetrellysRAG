"""Archive limits and member names of zip-based files (SEC-092, M1 P2 plan Task 8)."""

from __future__ import annotations

import io
import zipfile

import pytest

from retrellysrag.security.zipcheck import ArchiveRefused, check_zip

LIMIT = 1 << 20  # the test's `max_archive_bytes`
RATIO = 100.0  # spec 15's `max_archive_ratio`


def _zip(members: dict[str, bytes], *, method: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=method) as archive:
        for name, data in members.items():
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=method)
    return buf.getvalue()


def _docx() -> bytes:
    """A small Word package: content types, a relationship part and one document part."""
    return _zip(
        {
            "[Content_Types].xml": b'<?xml version="1.0"?><Types xmlns="urn:t">'
            b'<Default Extension="xml" ContentType="application/xml"/></Types>',
            "_rels/.rels": b'<?xml version="1.0"?><Relationships xmlns="urn:r">'
            b'<Relationship Id="rId1" Target="word/document.xml"/></Relationships>',
            "word/document.xml": b'<?xml version="1.0"?><w:document xmlns:w="urn:w"><w:body>'
            b"<w:p><w:r><w:t>Quarterly figures, first draft.</w:t></w:r></w:p>"
            b"</w:body></w:document>",
        }
    )


def _refusal(data: bytes, *, max_total_bytes: int = LIMIT) -> str:
    with pytest.raises(ArchiveRefused) as caught:
        check_zip(data, max_total_bytes=max_total_bytes, max_ratio=RATIO)
    return caught.value.reason


def test_archive_limits_and_member_names__SEC_092() -> None:
    normal = check_zip(_docx(), max_total_bytes=LIMIT, max_ratio=RATIO)
    assert isinstance(normal, zipfile.ZipFile)
    assert b"first draft" in normal.read("word/document.xml")

    # Total uncompressed size over the limit, every member stored (ratio 1).
    big = _zip({"a.bin": b"x" * 600_000, "b.bin": b"y" * 600_000}, method=zipfile.ZIP_STORED)
    assert _refusal(big) == "total_size"
    check_zip(big, max_total_bytes=1_200_000, max_ratio=RATIO)  # at the limit: allowed

    # One member that expands more than 100 times; the archive is small in total.
    bomb = _zip({"ok.xml": b"<a/>", "bomb.xml": b"\0" * 500_000})
    assert _refusal(bomb) == "ratio"

    for name in ("../evil", "a/../../evil", "/abs", "\\abs", "C:/abs", "c:evil", "a\\..\\..\\b"):
        assert _refusal(_zip({"ok.xml": b"<a/>", name: b"x"})) == "member_name", name


def test_ratio_limit_is_per_member_and_inclusive__SEC_092() -> None:
    data = _zip({"m.bin": b"\0" * 10_000})
    info = zipfile.ZipFile(io.BytesIO(data)).getinfo("m.bin")
    ratio = info.file_size / info.compress_size
    assert ratio > 1
    check_zip(data, max_total_bytes=LIMIT, max_ratio=ratio)  # equal to the limit: allowed
    with pytest.raises(ArchiveRefused) as caught:
        check_zip(data, max_total_bytes=LIMIT, max_ratio=ratio - 0.01)
    assert caught.value.reason == "ratio"


def test_member_name_never_in_the_message__SEC_092() -> None:
    """A refusal names its reason, never the member name (document text stays out of logs)."""
    with pytest.raises(ArchiveRefused) as caught:
        check_zip(_zip({"../private-name": b"x"}), max_total_bytes=LIMIT, max_ratio=RATIO)
    assert "private-name" not in str(caught.value)


def test_not_a_zip_is_not_an_archive_refusal__SEC_092() -> None:
    with pytest.raises(zipfile.BadZipFile):
        check_zip(b"not a zip file", max_total_bytes=LIMIT, max_ratio=RATIO)


def test_member_declaring_no_compressed_bytes_is_refused__SEC_092() -> None:
    """A central directory that declares zero compressed bytes for a non-empty member has an
    unbounded ratio; it is refused, not divided by."""
    data = bytearray(_zip({"m.xml": b"<a/>" * 10}))
    at = data.rfind(b"PK\x01\x02")  # the member's central directory entry
    data[at + 20 : at + 24] = (0).to_bytes(4, "little")  # its compressed size
    assert zipfile.ZipFile(io.BytesIO(bytes(data))).getinfo("m.xml").compress_size == 0
    with pytest.raises(ArchiveRefused) as caught:
        check_zip(bytes(data), max_total_bytes=LIMIT, max_ratio=RATIO)
    assert caught.value.reason == "ratio"
