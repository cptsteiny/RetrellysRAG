"""Format detection (M1 P2 Task 14; spec 03 ING-021, ING-023, ING-116, ING-117).

`detect_format` is given a real file in `tmp_path` and its head, as discovery reads it. Every
fixture is built from bytes by `tests/support/discover_fixtures.py`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from retrellysrag.ingest.discover import discover
from retrellysrag.ingest.formats import FORMATS, IngestSettings
from retrellysrag.ingest.roots import Root
from retrellysrag.ingest.sniff import (
    TEXT_SNIFF_BYTES,
    SkipReason,
    detect_format,
    format_by_extension,
)
from tests.support import discover_fixtures as fx
from tests.support.spec_tables import ingest_extensions


def detect(path: Path, data: bytes | str, **kw: bool) -> str:
    fx.write(path, data)
    with open(path, "rb") as stream:
        head = stream.read(TEXT_SNIFF_BYTES)
    return detect_format(str(path), head, **kw)


def test_content_wins_over_extension__ING_021(tmp_path: Path) -> None:
    # The extension chooses and the content confirms.
    assert detect(tmp_path / "a.pdf", fx.pdf_bytes()) == "pdf"
    assert detect(tmp_path / "a.docx", fx.docx_bytes()) == "docx"
    assert detect(tmp_path / "a.xlsx", fx.xlsx_bytes()) == "xlsx"
    assert detect(tmp_path / "a.xlsm", fx.xlsx_bytes()) == "xlsx"
    assert detect(tmp_path / "a.pptx", fx.pptx_bytes()) == "pptx"
    assert detect(tmp_path / "a.epub", fx.epub_bytes()) == "epub"
    assert detect(tmp_path / "a.rtf", b"{\\rtf1\\ansi hello}") == "rtf"
    assert detect(tmp_path / "a.msg", fx.cfb_bytes("__properties_version1.0")) == "msg"
    assert detect(tmp_path / "a.md", "# Title\n") == "markdown"
    assert detect(tmp_path / "a.py", "print('x')\n") == "code:python"
    # Content wins on disagreement: a PDF named .txt is a PDF.
    assert detect(tmp_path / "pdf.txt", fx.pdf_bytes()) == "pdf"
    # A .docx that is a plain zip with no Word members is not docx (an archive, ING-022).
    assert detect(tmp_path / "plain.docx", fx.plain_zip_bytes()) == SkipReason.ARCHIVE
    # A Word file named .zip, and an EPUB named .docx, are what their members say.
    assert detect(tmp_path / "word.zip", fx.docx_bytes()) == "docx"
    assert detect(tmp_path / "book.docx", fx.epub_bytes()) == "epub"
    # Extension case does not matter (ING-117).
    assert detect(tmp_path / "UPPER.PDF", fx.pdf_bytes()) == "pdf"
    # A .pdf whose content is text is not a PDF: content wins, and it is text.
    assert detect(tmp_path / "notes.pdf", "just some words\n") == "text"
    # An image signature under a text extension is an image, not text.
    assert detect(tmp_path / "pic.txt", fx.PNG) == "image"
    # The PDF header may follow other bytes within the first KiB.
    assert detect(tmp_path / "late.bin", b"junk\n" * 10 + fx.pdf_bytes()) == "pdf"


def test_encrypted_and_archive_detected_by_content__ING_022(tmp_path: Path) -> None:
    assert detect(tmp_path / "e.pdf", fx.pdf_bytes(encrypted=True)) == SkipReason.ENCRYPTED
    # The trailer of a long PDF lies beyond the head; its tail is read.
    long_pdf = fx.pdf_bytes(encrypted=True, pad=100 * 1024)  # longer than the 64 KiB tail
    assert detect(tmp_path / "long.pdf", long_pdf) == SkipReason.ENCRYPTED
    assert detect(tmp_path / "plain_long.pdf", fx.pdf_bytes(pad=3 * TEXT_SNIFF_BYTES)) == "pdf"
    # A password-protected Office file is a compound file holding `EncryptedPackage`.
    assert detect(tmp_path / "e.docx", fx.cfb_bytes("EncryptionInfo", "EncryptedPackage")) == (
        SkipReason.ENCRYPTED
    )
    assert detect(tmp_path / "e.xlsx", fx.cfb_bytes("EncryptedPackage")) == SkipReason.ENCRYPTED
    # An Office zip with an encrypted member.
    flagged = fx.docx_bytes(encrypt_flag="word/document.xml")
    assert detect(tmp_path / "f.docx", flagged) == SkipReason.ENCRYPTED
    # Archives are not expanded.
    assert detect(tmp_path / "a.zip", fx.plain_zip_bytes()) == SkipReason.ARCHIVE
    assert detect(tmp_path / "a.gz", fx.gzip_bytes()) == SkipReason.ARCHIVE
    assert detect(tmp_path / "gz.txt", fx.gzip_bytes()) == SkipReason.ARCHIVE
    assert detect(tmp_path / "broken.zip", b"PK\x03\x04 not really a zip") == SkipReason.ARCHIVE
    # Images are the image format; discovery decides whether the OCR extra is there.
    assert detect(tmp_path / "a.png", fx.PNG) == "image"
    # A known signature with no parser is unsupported; an unknown binary is binary.
    assert detect(tmp_path / "a.mp3", fx.MP3) == SkipReason.UNSUPPORTED_FORMAT
    assert detect(tmp_path / "a.exe", fx.EXE) == SkipReason.UNSUPPORTED_FORMAT
    assert detect(tmp_path / "odd.cfb", fx.cfb_bytes("SomethingElse")) == (
        SkipReason.UNSUPPORTED_FORMAT
    )
    assert detect(tmp_path / "noise.dat", b"\x00\x01\x02\x03" * 100) == SkipReason.BINARY


def test_unknown_text_ingested_as_plain_text__ING_023(tmp_path: Path) -> None:
    assert detect(tmp_path / "a.cfg", "key = value\n") == "text"
    assert detect(tmp_path / "noext", "plain words\n") == "text"
    assert detect(tmp_path / "latin.cfg", "caf\xe9 cr\xe8me\n".encode("latin-1")) == "text"
    # A NUL anywhere in the first 8 KiB makes it binary.
    late_nul = b"a" * (TEXT_SNIFF_BYTES - 1) + b"\x00"
    assert detect(tmp_path / "nul.cfg", late_nul) == SkipReason.BINARY
    # A NUL after the first 8 KiB is not looked at.
    after = b"a" * TEXT_SNIFF_BYTES + b"\x00"
    assert detect(tmp_path / "after.cfg", after) == "text"
    # A multi-byte character cut at the 8 KiB boundary is still text.
    cut = b"a" * (TEXT_SNIFF_BYTES - 1) + "é".encode()
    assert detect(tmp_path / "cut.cfg", cut) == "text"
    # UTF-8 text with one stray byte is still text (ING-104 keeps it, the byte replaced).
    stray = "Grüße aus Köln. ".encode() * 20 + b"\xff"
    assert detect(tmp_path / "stray.cfg", stray) == "text"
    # With the key false an unknown text file is binary; a known text extension is unaffected.
    assert detect(tmp_path / "b.cfg", "key = value\n", unknown_text_as_plaintext=False) == (
        SkipReason.BINARY
    )
    assert detect(tmp_path / "b.txt", "words\n", unknown_text_as_plaintext=False) == "text"
    # A known text extension whose content is binary is binary.
    assert detect(tmp_path / "bin.json", b"\x00\x01binary") == SkipReason.BINARY
    # ING-104 decodes a UTF-16 file with its byte-order mark: under a text extension it is
    # text, under an unknown one the NUL rule of ING-023 holds as written.
    utf16 = "﻿hello".encode("utf-16-le")
    assert detect(tmp_path / "wide.txt", utf16) == "text"
    assert detect(tmp_path / "wide.cfg", utf16) == SkipReason.BINARY


def test_legacy_office_never_parsed__ING_116(tmp_path: Path) -> None:
    for ext, stream in ((".doc", "WordDocument"), (".xls", "Workbook"), (".ppt", "")):
        data = fx.cfb_bytes(stream) if stream else fx.cfb_bytes("PowerPoint Document")
        assert detect(tmp_path / f"old{ext}", data) == SkipReason.LEGACY_OFFICE
        assert detect(tmp_path / f"OLD{ext.upper()}", data) == SkipReason.LEGACY_OFFICE
    # A Word 97 file renamed .docx is still legacy Office: content wins.
    assert detect(tmp_path / "renamed.docx", fx.cfb_bytes("WordDocument")) == (
        SkipReason.LEGACY_OFFICE
    )
    assert detect(tmp_path / "book95.bin", fx.cfb_bytes("Book")) == SkipReason.LEGACY_OFFICE
    # Under a legacy extension a compound file is legacy Office, whatever streams it names.
    assert detect(tmp_path / "bare.doc", fx.cfb_bytes("Other")) == SkipReason.LEGACY_OFFICE
    # Discovery hands none of them, nor an encrypted file or an archive, to a parser.
    root = tmp_path / "root"
    fx.write(root / "a.doc", fx.cfb_bytes("WordDocument"))
    fx.write(root / "b.xls", fx.cfb_bytes("Workbook"))
    fx.write(root / "c.ppt", fx.cfb_bytes("PowerPoint Document"))
    fx.write(root / "d.pdf", fx.pdf_bytes(encrypted=True))
    fx.write(root / "e.zip", fx.plain_zip_bytes())
    found = discover(
        [Root(kind="folder", name="r", path=root)],
        {"r": "exact"},
        IngestSettings(),
        hooks_dir=tmp_path / "hooks",
        never_walk=(),
    )
    assert found.files == ()
    reasons = {s.path: s.reason for s in found.skipped}
    assert reasons == {
        "folder:r:a.doc": SkipReason.LEGACY_OFFICE,
        "folder:r:b.xls": SkipReason.LEGACY_OFFICE,
        "folder:r:c.ppt": SkipReason.LEGACY_OFFICE,
        "folder:r:d.pdf": SkipReason.ENCRYPTED,
        "folder:r:e.zip": SkipReason.ARCHIVE,
    }


def test_extension_table_matches_spec__ING_117(tmp_path: Path) -> None:
    spec = ingest_extensions()
    table = {fid: list(e.extensions) for fid, e in FORMATS.items()}
    assert {k: sorted(v) for k, v in table.items()} == {k: sorted(v) for k, v in spec.items()}
    # Discovery maps each extension, in any case, to its format.
    for format_id, extensions in spec.items():
        for ext in extensions:
            for name in (f"a{ext}", f"a{ext.upper()}", f"a{ext[:2].upper()}{ext[2:]}"):
                assert format_by_extension(name) == format_id, name
    # And through detection, for every text format: a file of text with that extension.
    for format_id, extensions in spec.items():
        if FORMATS[format_id].sniff != "text":
            continue
        for ext in extensions:
            assert detect(tmp_path / f"x{ext.upper()}", "text\n") == format_id
    # Names that are not extensions.
    assert format_by_extension(".gitignore") is None
    assert format_by_extension("README") is None
    assert format_by_extension(".py") is None  # a dot-file's name is not its extension


@pytest.mark.parametrize("ext", [".doc", ".xls", ".ppt"])
def test_legacy_extension_with_text_content_is_text__ING_021(tmp_path: Path, ext: str) -> None:
    # A legacy Office extension whose content is not a compound file is what its content is.
    assert detect(tmp_path / f"t{ext}", "plain words\n") == "text"
    assert detect(tmp_path / f"r{ext}", b"{\\rtf1 hello}") == "rtf"
