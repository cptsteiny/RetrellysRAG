"""Minimal PDFs written by hand for the PDF parser's tests (M1 P2 plan choice 5).

No document is copied into the tree: every fixture is built at test time from the values a test
gives. The builder writes PDF 1.7 objects, a classic cross-reference table and a trailer, with
the standard Type 1 font Helvetica (WinAnsiEncoding, so text is Latin-1), so PDFium needs no
embedded font. What a page can hold:

- `Text` runs: one line of text at a position and a font size (`BT /F1 <size> Tf <x> <y> Td`);
  a run with an `angle` (90, 180 or 270 degrees counter-clockwise on the displayed page) is
  drawn through a text matrix (`Tm`) turned about its start, as a label set sideways is.
- `images`: that many 2 x 2 grey image XObjects drawn on the page (an image object, ING-115).
- `rules`: straight lines (`m` and `l`, stroked), for a ruled table grid (ING-146).

The document can carry an outline (`Outline` entries, nested, each with a page and an optional
top position), page labels (`/PageLabels` number tree entries), an Info dictionary and an XMP
metadata stream (raw XML text). `truncated` and `broken_xref` give damaged files for the
hostile-input tests.

A page is described as it is displayed: `width` and `height`, and every position (text, image,
rule, outline top), are in the displayed page's frame, origin bottom-left. `rotate` (`/Rotate`
0, 90, 180 or 270, clockwise) and `origin` (the media box's lower-left corner in user space) only
change how the file stores it: the media box is `width` x `height` (swapped for 90 and 270) from
`origin`, and the content is drawn through a matrix that maps the displayed frame into user
space, so the page reads upright in a viewer whatever the rotation (U16-F1).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

__all__ = [
    "PAGE_HEIGHT",
    "PAGE_WIDTH",
    "Outline",
    "Page",
    "Text",
    "broken_xref",
    "build_pdf",
    "text_lines",
    "truncated",
    "xmp_packet",
]

PAGE_WIDTH = 612.0
PAGE_HEIGHT = 792.0


@dataclass(frozen=True)
class Text:
    x: float
    y: float  # the baseline, from the bottom of the page
    size: float
    text: str
    angle: int = 0  # counter-clockwise degrees on the displayed page: 0, 90, 180 or 270


_TURNS = {0: (1, 0, 0, 1), 90: (0, 1, -1, 0), 180: (-1, 0, 0, -1), 270: (0, -1, 1, 0)}


@dataclass(frozen=True)
class Page:
    texts: Sequence[Text] = ()
    images: int = 0
    rules: Sequence[tuple[float, float, float, float]] = ()
    width: float = PAGE_WIDTH  # displayed
    height: float = PAGE_HEIGHT
    rotate: int = 0  # `/Rotate`, clockwise degrees
    origin: tuple[float, float] = (0.0, 0.0)  # the media box's lower-left corner in user space

    @property
    def box_size(self) -> tuple[float, float]:
        """The media box's width and height in user space (unrotated)."""
        if self.rotate % 180:
            return self.height, self.width
        return self.width, self.height

    def matrix(self) -> tuple[float, float, float, float, float, float]:
        """The `cm` matrix from the displayed frame to user space."""
        left, bottom = self.origin
        w, h = self.box_size
        return {
            0: (1, 0, 0, 1, left, bottom),
            90: (0, 1, -1, 0, left + w, bottom),
            180: (-1, 0, 0, -1, left + w, bottom + h),
            270: (0, -1, 1, 0, left, bottom + h),
        }[self.rotate % 360]

    def to_user(self, x: float, y: float) -> tuple[float, float]:
        """A displayed point in user space."""
        a, b, c, d, e, f = self.matrix()
        return a * x + c * y + e, b * x + d * y + f


@dataclass(frozen=True)
class Outline:
    title: str
    page: int  # 0-based page index
    top: float | None = None  # `/XYZ left top zoom` when given, else `/Fit`
    children: Sequence[Outline] = field(default_factory=tuple)
    view: str = "XYZ"  # with a top: `XYZ`, `FitH` or `FitR` (the rectangle's top is `top`)
    as_action: bool = False  # a `/GoTo` action (`/A`) in place of `/Dest`


def text_lines(
    lines: Sequence[str], *, top: float, size: float = 12.0, leading: float | None = None
) -> list[Text]:
    """Lines of one size from `top` (the first baseline) down, `leading` apart (1.2 times the
    size by default); an empty string leaves a blank line."""
    step = size * 1.2 if leading is None else leading
    out: list[Text] = []
    for i, line in enumerate(lines):
        if line:
            out.append(Text(72.0, top - i * step, size, line))
    return out


def _num(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _literal(text: str) -> bytes:
    raw = text.encode("latin-1")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _text_string(text: str) -> bytes:
    """A PDF text string: Latin-1 when it fits, else UTF-16BE with its byte-order mark."""
    try:
        return _literal(text)
    except UnicodeEncodeError:
        return b"<FEFF" + text.encode("utf-16-be").hex().upper().encode() + b">"


def _content(page: Page) -> bytes:
    ops: list[bytes] = []
    for run in page.texts:
        if run.angle % 360:
            a, b, c, d = _TURNS[run.angle % 360]
            place = b"%d %d %d %d %s %s Tm" % (
                a,
                b,
                c,
                d,
                _num(run.x).encode(),
                _num(run.y).encode(),
            )
        else:
            place = b"%s %s Td" % (_num(run.x).encode(), _num(run.y).encode())
        ops.append(
            b"BT /F1 %s Tf %s %s Tj ET" % (_num(run.size).encode(), place, _literal(run.text))
        )
    for x0, y0, x1, y1 in page.rules:
        ops.append(
            b"%s %s m %s %s l S" % tuple(_num(v).encode() for v in (x0, y0, x1, y1))  # type: ignore[str-format]
        )
    for i in range(page.images):
        x = 72 + 110 * i
        ops.append(b"q 100 0 0 100 %d 400 cm /Im1 Do Q" % x)
    if page.matrix() != (1, 0, 0, 1, 0, 0):
        cm = b" ".join(_num(v).encode() for v in page.matrix())
        ops = [b"q %s cm" % cm, *ops, b"Q"]
    return b"\n".join(ops)


class _Objects:
    def __init__(self) -> None:
        self.bodies: list[bytes | None] = []

    def reserve(self) -> int:
        self.bodies.append(None)
        return len(self.bodies)

    def set(self, number: int, body: bytes) -> None:
        self.bodies[number - 1] = body

    def add(self, body: bytes) -> int:
        number = self.reserve()
        self.set(number, body)
        return number


def _stream(dictionary: bytes, data: bytes) -> bytes:
    return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (dictionary, len(data), data)


def _dest(item: Outline, page: Page, page_ref: int) -> bytes:
    """The destination array of `item`, its displayed top written in user space."""
    if item.top is None:
        return b"[%d 0 R /Fit]" % page_ref
    if item.view == "FitH":
        if page.rotate % 180:
            raise ValueError("a `/FitH` top on a page turned 90 or 270 degrees is a left edge")
        _, top = page.to_user(0.0, item.top)
        return b"[%d 0 R /FitH %s]" % (page_ref, _num(top).encode())
    if item.view == "FitR":
        corners = [page.to_user(x, y) for x in (0.0, 300.0) for y in (0.0, item.top)]
        xs, ys = [c[0] for c in corners], [c[1] for c in corners]
        rect = (min(xs), min(ys), max(xs), max(ys))
        return b"[%d 0 R /FitR %s]" % (page_ref, b" ".join(_num(v).encode() for v in rect))
    x, y = page.to_user(0.0, item.top)
    return b"[%d 0 R /XYZ %s %s 0]" % (page_ref, _num(x).encode(), _num(y).encode())


def _outline_items(
    objs: _Objects,
    items: Sequence[Outline],
    parent: int,
    page_ids: Sequence[int],
    pages: Sequence[Page],
) -> tuple[int, int, int]:
    """Write `items` under `parent`; returns (first, last, visible count)."""
    numbers = [objs.reserve() for _ in items]
    total = 0
    for i, (item, number) in enumerate(zip(items, numbers, strict=True)):
        dest = _dest(item, pages[item.page], page_ids[item.page])
        target = b"/A << /S /GoTo /D %s >>" % dest if item.as_action else b"/Dest " + dest
        parts = [b"/Title " + _text_string(item.title), b"/Parent %d 0 R" % parent, target]
        if i > 0:
            parts.append(b"/Prev %d 0 R" % numbers[i - 1])
        if i + 1 < len(items):
            parts.append(b"/Next %d 0 R" % numbers[i + 1])
        count = 0
        if item.children:
            first, last, count = _outline_items(objs, item.children, number, page_ids, pages)
            parts += [b"/First %d 0 R" % first, b"/Last %d 0 R" % last, b"/Count %d" % count]
        objs.set(number, b"<< " + b" ".join(parts) + b" >>")
        total += 1 + count
    return numbers[0], numbers[-1], total


def build_pdf(
    pages: Sequence[Page],
    *,
    outline: Sequence[Outline] = (),
    page_labels: Sequence[tuple[int, str]] = (),
    info: Mapping[str, str] | None = None,
    xmp: str | None = None,
) -> bytes:
    """A PDF of `pages`. `page_labels` holds number-tree entries (0-based start page, the label
    dictionary's body, for example `/S /r`)."""
    objs = _Objects()
    catalog = objs.reserve()
    pages_id = objs.reserve()
    font = objs.add(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    image = objs.add(
        _stream(
            b"/Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray"
            b" /BitsPerComponent 8",
            b"\x00\xff\xff\x00",
        )
    )
    page_ids: list[int] = []
    for page in pages:
        content = objs.add(_stream(b"", _content(page)))
        left, bottom = page.origin
        w, h = page.box_size
        box = b" ".join(_num(v).encode() for v in (left, bottom, left + w, bottom + h))
        rotate = b" /Rotate %d" % page.rotate if page.rotate else b""
        page_ids.append(
            objs.add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [%s]%s /Contents %d 0 R"
                b" /Resources << /Font << /F1 %d 0 R >> /XObject << /Im1 %d 0 R >> >> >>"
                % (pages_id, box, rotate, content, font, image)
            )
        )
    objs.set(
        pages_id,
        b"<< /Type /Pages /Kids [%s] /Count %d >>"
        % (b" ".join(b"%d 0 R" % p for p in page_ids), len(page_ids)),
    )
    extra: list[bytes] = []
    if outline:
        root = objs.reserve()
        first, last, count = _outline_items(objs, outline, root, page_ids, pages)
        objs.set(
            root,
            b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>" % (first, last, count),
        )
        extra.append(b"/Outlines %d 0 R /PageMode /UseOutlines" % root)
    if page_labels:
        nums = b" ".join(
            b"%d << %s >>" % (start, body.encode("latin-1")) for start, body in page_labels
        )
        extra.append(b"/PageLabels << /Nums [%s] >>" % nums)
    if xmp is not None:
        meta = objs.add(_stream(b"/Type /Metadata /Subtype /XML", xmp.encode("utf-8")))
        extra.append(b"/Metadata %d 0 R" % meta)
    objs.set(catalog, b"<< /Type /Catalog /Pages %d 0 R %s >>" % (pages_id, b" ".join(extra)))
    info_id = None
    if info:
        info_id = objs.add(
            b"<< "
            + b" ".join(b"/" + k.encode("ascii") + b" " + _text_string(v) for k, v in info.items())
            + b" >>"
        )
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objs.bodies, start=1):
        assert body is not None, number
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref_at = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(offsets) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    trailer = b"/Size %d /Root %d 0 R" % (len(offsets) + 1, catalog)
    if info_id is not None:
        trailer += b" /Info %d 0 R" % info_id
    out += b"trailer\n<< %s >>\nstartxref\n%d\n%%%%EOF\n" % (trailer, xref_at)
    return bytes(out)


def xmp_packet(
    fields: Mapping[str, str], *, title: str | None = None, creators: Sequence[str] = ()
) -> str:
    """An XMP packet whose `rdf:Description` holds `fields` (qualified names such as
    `xmp:CreateDate`, written as elements), a `dc:title` and a `dc:creator` sequence."""
    parts = [f"<{name}>{value}</{name}>" for name, value in fields.items()]
    if title is not None:
        parts.append(
            f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{title}</rdf:li></rdf:Alt></dc:title>'
        )
    if creators:
        items = "".join(f"<rdf:li>{c}</rdf:li>" for c in creators)
        parts.append(f"<dc:creator><rdf:Seq>{items}</rdf:Seq></dc:creator>")
    return (
        '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about=""'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:xmp="http://ns.adobe.com/xap/1.0/"'
        ' xmlns:pdf="http://ns.adobe.com/pdf/1.3/">'
        + "".join(parts)
        + "</rdf:Description></rdf:RDF></x:xmpmeta>"
        '<?xpacket end="w"?>'
    )


def truncated(data: bytes) -> bytes:
    """The first third of a PDF: no cross-reference table, no trailer, objects cut off."""
    return data[: len(data) // 3]


def broken_xref(data: bytes) -> bytes:
    """`data` with its cross-reference table, trailer and every object's `obj` keyword
    garbled, so neither the table nor a scan of the objects finds the document's root."""
    at = data.rfind(b"xref")
    body = data[:at].replace(b" obj\n", b" xbj\n")
    return body + b"xref\n0 9\nnot a table\ntrailer\n<< /Root 99 0 R >>\nstartxref\n7\n%%EOF\n"
