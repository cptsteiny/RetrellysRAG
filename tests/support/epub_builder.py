"""EPUB fixtures built at test time (M1 P2 Task 19; spec 03 section 8.3 "EPUB").

No binary file is committed. `epub_bytes` writes a zip with the `mimetype` member, the container
document, one package document (OPF) and the content items, in the order and with the metadata the
test chooses; `xhtml` wraps a body in an XHTML document. Everything the parser reads can be
replaced by raw text (`container`, `opf`, an item's `body`), so a test can break one part.
"""

from __future__ import annotations

import io
import posixpath
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import unquote

XHTML = "application/xhtml+xml"

DEFAULT_METADATA = (
    "<dc:title>Sample Book</dc:title><dc:creator>A. Writer</dc:creator>"
    "<dc:language>en</dc:language><dc:identifier id='uid'>urn:x:1</dc:identifier>"
)


@dataclass(frozen=True)
class Item:
    """One content item: `href` is as the manifest writes it (relative to the package document's
    folder, possibly percent-encoded); `body` is the member's bytes or text."""

    id: str
    href: str
    body: bytes | str | None  # None: the manifest lists the item and the archive has no member
    media_type: str = XHTML
    linear: bool = True


def zip_of(members: Mapping[str, bytes]) -> bytes:
    """A deflated zip of `members`, in the mapping's order."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return out.getvalue()


def xhtml(body: str, *, title: str = "Chapter", doctype: bool = True) -> str:
    """An XHTML document around `body` (the markup inside `<body>`)."""
    head = f"<head><title>{title}</title></head>"
    prefix = "<!DOCTYPE html>\n" if doctype else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'{prefix}<html xmlns="http://www.w3.org/1999/xhtml">{head}<body>{body}</body></html>'
    )


def container_xml(opf_path: str) -> str:
    return (
        '<?xml version="1.0"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        f'<rootfiles><rootfile full-path="{opf_path}" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>'
    )


def opf_xml(
    items: Sequence[Item],
    spine: Sequence[str] | None = None,
    *,
    metadata: str = DEFAULT_METADATA,
    extra_spine: str = "",
) -> str:
    manifest = "".join(
        f'<item id="{i.id}" href="{i.href}" media-type="{i.media_type}"/>' for i in items
    )
    by_id = {i.id: i for i in items}
    order = list(spine) if spine is not None else [i.id for i in items]
    refs = "".join(
        f'<itemref idref="{idref}"'
        + ("" if by_id.get(idref, Item("", "", "")).linear else ' linear="no"')
        + "/>"
        for idref in order
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">{metadata}</metadata>'
        f"<manifest>{manifest}</manifest><spine>{refs}{extra_spine}</spine></package>"
    )


def epub_bytes(
    items: Sequence[Item],
    spine: Sequence[str] | None = None,
    *,
    opf_dir: str = "OEBPS",
    metadata: str = DEFAULT_METADATA,
    container: str | None = None,
    opf: str | None = None,
    extra: Mapping[str, bytes] | None = None,
) -> bytes:
    """An EPUB: `items` in the manifest's order, read in `spine` order (every item by default).
    `container` and `opf` replace those documents' text; `extra` adds members."""
    opf_path = posixpath.join(opf_dir, "content.opf") if opf_dir else "content.opf"
    members: dict[str, bytes] = {
        "mimetype": b"application/epub+zip",
        "META-INF/container.xml": (container or container_xml(opf_path)).encode("utf-8"),
        opf_path: (opf or opf_xml(items, spine, metadata=metadata)).encode("utf-8"),
    }
    for item in items:
        if item.body is None:
            continue
        name = posixpath.normpath(posixpath.join(opf_dir, unquote(item.href.split("#")[0])))
        body = item.body if isinstance(item.body, bytes) else item.body.encode("utf-8")
        members[name] = body
    members.update(extra or {})
    return zip_of(members)


def corrupt_member(data: bytes, name: str) -> bytes:
    """`data` with the compressed bytes of member `name` damaged (the archive's index is intact:
    reading the member fails, opening the archive does not)."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        info = archive.getinfo(name)
    start = info.header_offset + 30 + len(info.filename.encode("utf-8")) + len(info.extra)
    damaged = bytearray(data)
    for i in range(start, start + info.compress_size):
        damaged[i] ^= 0xFF
    return bytes(damaged)
