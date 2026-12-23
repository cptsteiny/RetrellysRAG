"""Office fixtures built at test time (M1 P2 Task 18; plan choice 5; spec 03 section 8.3).

No binary file is committed. A `.docx`, `.pptx` or `.xlsx` is written through the parser's own
library (`docx_bytes`, `pptx_bytes`, `xlsx_bytes` take a function that fills the library's
document object), and what a library cannot write is added as a raw XML part of the zip
(`add_part`, `edit_zip`): a Word footnote or endnote part, a text box in a Word run, a legacy
PowerPoint comment part, a text box in an Excel drawing, and a cached formula value
(`set_cached_value`). `bomb_zip` and `truncate_part` build the hostile and the damaged file;
`replace_all_in_part` widens a range in a part (a huge merge, table or hyperlink reference),
`move_core_part` moves the core properties to another part name (FB-U16a),
`repeat_sheet_entries` and `repeat_table_parts` list one worksheet or table part many times
(FB-U16c), and `pad_to_ratio` keeps a probe of repeated elements under SEC-092's expansion ratio
(FB-U16d).

The libraries are imported inside the functions, as the parsers import them (a test module that
only reads bytes never loads them).
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

CONTENT_TYPES = "[Content_Types].xml"
REL_FOOTNOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes"
CT_FOOTNOTES = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
REL_ENDNOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/endnotes"
CT_ENDNOTES = "application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml"
REL_COMMENTS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
CT_PPT_COMMENTS = "application/vnd.openxmlformats-officedocument.presentationml.comments+xml"
REL_MODERN_COMMENTS = "http://schemas.microsoft.com/office/2018/10/relationships/comments"
CT_MODERN_COMMENTS = "application/vnd.ms-powerpoint.comments+xml"
REL_AUTHORS = "http://schemas.microsoft.com/office/2018/10/relationships/authors"
CT_AUTHORS = "application/vnd.ms-powerpoint.authors+xml"
REL_DRAWING = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"
CT_DRAWING = "application/vnd.openxmlformats-officedocument.drawing+xml"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# What the neutral `core` mapping may hold (each library names the properties its own way).
CoreProperties = Mapping[str, object]


# --- the zip -----------------------------------------------------------------------------------


def members_of(data: bytes) -> dict[str, bytes]:
    """Every member of a zip, in file order."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {info.filename: archive.read(info.filename) for info in archive.infolist()}


def zip_of(members: Mapping[str, bytes]) -> bytes:
    """A deflated zip of `members`, in the mapping's order."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return out.getvalue()


def edit_zip(data: bytes, edit: Callable[[dict[str, bytes]], None]) -> bytes:
    """`data` with its members changed in place by `edit`."""
    members = members_of(data)
    edit(members)
    return zip_of(members)


def add_part(
    data: bytes,
    name: str,
    xml: str | bytes,
    *,
    content_type: str,
    relationship_type: str | None = None,
    relationships_part: str = "word/_rels/document.xml.rels",
    target: str | None = None,
) -> bytes:
    """`data` with one more part: its content type (an override), and, when given, a
    relationship from `relationships_part` to it (`target`, relative to that part's source)."""
    content = xml.encode("utf-8") if isinstance(xml, str) else xml

    def edit(members: dict[str, bytes]) -> None:
        members[name] = content
        types = members[CONTENT_TYPES].decode("utf-8")
        override = f'<Override PartName="/{name}" ContentType="{content_type}"/>'
        members[CONTENT_TYPES] = types.replace("</Types>", override + "</Types>").encode("utf-8")
        if relationship_type is not None:
            rels = members[relationships_part].decode("utf-8")
            rel = (
                f'<Relationship Id="rIdOffice{len(rels)}" Type="{relationship_type}" '
                f'Target="{target or name}"/>'
            )
            members[relationships_part] = rels.replace(
                "</Relationships>", rel + "</Relationships>"
            ).encode("utf-8")

    return edit_zip(data, edit)


def replace_in_part(data: bytes, name: str, old: str, new: str) -> bytes:
    """`data` with `old` replaced by `new` in the text of one part (exactly one occurrence)."""

    def edit(members: dict[str, bytes]) -> None:
        text = members[name].decode("utf-8")
        assert text.count(old) == 1, f"{old!r} is not exactly once in {name}"
        members[name] = text.replace(old, new).encode("utf-8")

    return edit_zip(data, edit)


def replace_all_in_part(data: bytes, name: str, old: str, new: str) -> bytes:
    """`data` with every `old` replaced by `new` in the text of one part (at least once)."""

    def edit(members: dict[str, bytes]) -> None:
        text = members[name].decode("utf-8")
        assert old in text, f"{old!r} is not in {name}"
        members[name] = text.replace(old, new).encode("utf-8")

    return edit_zip(data, edit)


def move_core_part(data: bytes, new_name: str, *, absolute_target: bool) -> bytes:
    """`data` with `docProps/core.xml` moved to `new_name`, its package relationship and its
    content-type override changed to match, as .NET's packaging library names it. The target is
    written as `/<new_name>` or as `<new_name>` (both name a part from the package root)."""

    def edit(members: dict[str, bytes]) -> None:
        members[new_name] = members.pop("docProps/core.xml")
        target = f"/{new_name}" if absolute_target else new_name
        rels = members["_rels/.rels"].decode("utf-8")
        for old in ('Target="docProps/core.xml"', 'Target="/docProps/core.xml"'):
            rels = rels.replace(old, f'Target="{target}"')
        assert target in rels, "no core-properties relationship to move"
        members["_rels/.rels"] = rels.encode("utf-8")
        types = members[CONTENT_TYPES].decode("utf-8")
        assert 'PartName="/docProps/core.xml"' in types
        types = types.replace('PartName="/docProps/core.xml"', f'PartName="/{new_name}"')
        members[CONTENT_TYPES] = types.encode("utf-8")

    return edit_zip(data, edit)


def truncate_part(data: bytes, name: str, keep: int) -> bytes:
    """`data` with the part `name` cut to its first `keep` bytes: a damaged XML part."""

    def edit(members: dict[str, bytes]) -> None:
        members[name] = members[name][:keep]

    return edit_zip(data, edit)


def bomb_zip(*, member_bytes: int, members: int = 1, name: str = "word/bomb.bin") -> bytes:
    """A zip of `members` highly compressible members of `member_bytes` zero bytes each: an
    expansion ratio of about a thousand."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for i in range(members):
            archive.writestr(f"{name}.{i}", b"\0" * member_bytes)
    return out.getvalue()


def with_member(data: bytes, name: str, content: bytes) -> bytes:
    """`data` with one more member (no content type, no relationship)."""

    def edit(members: dict[str, bytes]) -> None:
        members[name] = content

    return edit_zip(data, edit)


# --- Word --------------------------------------------------------------------------------------


def docx_bytes(fill: Callable[[Any], None], *, core: CoreProperties | None = None) -> bytes:
    """A `.docx` written by `python-docx`: `fill` receives its `Document`."""
    from docx import Document

    document = Document()
    fill(document)
    if core is not None:
        props = document.core_properties
        _apply(props, core, {"author": "author", "description": "comments"})
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _apply(props: object, core: CoreProperties, names: Mapping[str, str]) -> None:
    for key, value in core.items():
        setattr(props, names.get(key, key), value)


def footnote_part(text: str, kind: str = "footnote") -> str:
    """A Word footnotes part (or, with `kind="endnote"`, an endnotes part): the two separators
    and one note, id 1, holding `text`."""
    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:{kind}s xmlns:w="{W_NS}">'
        f'<w:{kind} w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:{kind}>'
        f'<w:{kind} w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/>'
        f"</w:r></w:p></w:{kind}>"
        f'<w:{kind} w:id="1"><w:p><w:r><w:{kind}Ref/></w:r><w:r><w:t>{text}</w:t></w:r></w:p>'
        f"</w:{kind}></w:{kind}s>"
    )


def add_footnote(data: bytes, text: str) -> bytes:
    """`data` with a footnotes part holding `text`; the body is left to the caller, which puts
    `footnote_reference_run()` in a paragraph."""
    return add_part(
        data,
        "word/footnotes.xml",
        footnote_part(text),
        content_type=CT_FOOTNOTES,
        relationship_type=REL_FOOTNOTES,
        target="footnotes.xml",
    )


def footnote_reference_run() -> str:
    """The run that points at footnote 1 (`w:footnoteReference`), as an XML string."""
    return f'<w:r xmlns:w="{W_NS}"><w:footnoteReference w:id="1"/></w:r>'


def add_endnote(data: bytes, text: str) -> bytes:
    """`data` with an endnotes part holding `text`; the body puts `endnote_reference_run()` in a
    paragraph."""
    return add_part(
        data,
        "word/endnotes.xml",
        footnote_part(text, "endnote"),
        content_type=CT_ENDNOTES,
        relationship_type=REL_ENDNOTES,
        target="endnotes.xml",
    )


def endnote_reference_run() -> str:
    """The run that points at endnote 1 (`w:endnoteReference`), as an XML string."""
    return f'<w:r xmlns:w="{W_NS}"><w:endnoteReference w:id="1"/></w:r>'


def text_box_run(text: str) -> str:
    """A run holding a text box (DrawingML with a VML fallback), as an XML string. Both copies
    of the box hold `text` in a `w:txbxContent`, the way Word writes it."""
    content = f"<w:txbxContent><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:txbxContent>"
    return (
        f'<w:r xmlns:w="{W_NS}" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
        'xmlns:v="urn:schemas-microsoft-com:vml">'
        '<mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>'
        '<wp:inline><wp:extent cx="914400" cy="914400"/><wp:docPr id="1" name="Text Box"/>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/'
        'wordprocessingShape"><wps:wsp><wps:bodyPr/><wps:txbx>'
        f"{content}</wps:txbx></wps:wsp></a:graphicData></a:graphic></wp:inline></w:drawing>"
        f"</mc:Choice><mc:Fallback><w:pict><v:shape><v:textbox>{content}</v:textbox></v:shape>"
        "</w:pict></mc:Fallback></mc:AlternateContent></w:r>"
    )


def append_raw_run(paragraph: Any, xml: str) -> None:
    """Append the raw run `xml` to a `python-docx` paragraph."""
    from docx.oxml import parse_xml

    paragraph._p.append(parse_xml(xml))  # the library has no API for these runs


def vanish_style(document: Any, name: str = "Hidden Text") -> None:
    """A character style whose runs are hidden (`w:vanish` in the style, not in the run)."""
    from docx.enum.style import WD_STYLE_TYPE

    style = document.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
    style.font.hidden = True


# --- PowerPoint --------------------------------------------------------------------------------


def pptx_bytes(fill: Callable[[Any], None], *, core: CoreProperties | None = None) -> bytes:
    """A `.pptx` written by `python-pptx`: `fill` receives its `Presentation`."""
    from pptx import Presentation

    presentation = Presentation()
    fill(presentation)
    if core is not None:
        _apply(presentation.core_properties, core, {"description": "comments"})
    out = io.BytesIO()
    presentation.save(out)
    return out.getvalue()


def ppt_comment_part(text: str) -> str:
    """A legacy PowerPoint comment list holding one comment of `text`."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:cmLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:cm authorId="0" dt="2024-01-01T00:00:00.000" idx="1"><p:pos x="10" y="10"/>'
        f"<p:text>{text}</p:text></p:cm></p:cmLst>"
    )


def add_ppt_comment(data: bytes, text: str) -> bytes:
    """`data` with a comment part on slide 1."""
    return add_part(
        data,
        "ppt/comments/comment1.xml",
        ppt_comment_part(text),
        content_type=CT_PPT_COMMENTS,
        relationship_type=REL_COMMENTS,
        relationships_part="ppt/slides/_rels/slide1.xml.rels",
        target="../comments/comment1.xml",
    )


MODERN_COMMENT_PART = "ppt/comments/modernComment_100_ABCDEF01.xml"
P188_NS = "http://schemas.microsoft.com/office/powerpoint/2018/8/main"
_AUTHOR_ID = "{00000000-0000-4000-8000-000000000001}"


def modern_comment_part(text: str) -> str:
    """A modern (threaded) PowerPoint comment list holding one comment of `text`: the form
    PowerPoint 365 writes, with its text in a `p188:txBody` of DrawingML paragraphs."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p188:cmLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        f'xmlns:p188="{P188_NS}">'
        f'<p188:cm id="{{00000000-0000-4000-8000-000000000002}}" authorId="{_AUTHOR_ID}" '
        'created="2024-01-01T00:00:00.000">'
        '<ac:deMkLst xmlns:ac="http://schemas.microsoft.com/office/drawing/2013/main/command">'
        "</ac:deMkLst>"
        f"<p188:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{text}</a:t></a:r></a:p>"
        "</p188:txBody></p188:cm></p188:cmLst>"
    )


def _authors_part() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p188:authorLst xmlns:p188="{P188_NS}">'
        f'<p188:author id="{_AUTHOR_ID}" name="Al" initials="A" userId="al" providerId="None"/>'
        "</p188:authorLst>"
    )


def add_modern_ppt_comment(data: bytes, text: str) -> bytes:
    """`data` with a modern threaded comment part on slide 1, and the authors part PowerPoint
    writes beside it (ING-333)."""
    with_authors = add_part(
        data,
        "ppt/authors.xml",
        _authors_part(),
        content_type=CT_AUTHORS,
        relationship_type=REL_AUTHORS,
        relationships_part="ppt/_rels/presentation.xml.rels",
        target="authors.xml",
    )
    return add_part(
        with_authors,
        MODERN_COMMENT_PART,
        modern_comment_part(text),
        content_type=CT_MODERN_COMMENTS,
        relationship_type=REL_MODERN_COMMENTS,
        relationships_part="ppt/slides/_rels/slide1.xml.rels",
        target="../comments/modernComment_100_ABCDEF01.xml",
    )


# --- Excel -------------------------------------------------------------------------------------


def xlsx_bytes(fill: Callable[[Any], None], *, core: CoreProperties | None = None) -> bytes:
    """An `.xlsx` written by `openpyxl`: `fill` receives its `Workbook`."""
    from openpyxl import Workbook

    workbook = Workbook()
    fill(workbook)
    if core is not None:
        props = workbook.properties
        names = {
            "author": "creator",
            "last_modified_by": "lastModifiedBy",
            "comments": "description",
        }
        _apply(props, core, names)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


def set_cached_value(data: bytes, sheet_part: str, cell: str, value: str) -> bytes:
    """`data` with the cached value of the formula cell `cell` set to `value`: `openpyxl` writes
    a formula with no cached value and cannot write one."""
    marker = f'<c r="{cell}"'

    def edit(members: dict[str, bytes]) -> None:
        text = members[sheet_part].decode("utf-8")
        start = text.index(marker)
        end = text.index("</c>", start)
        cell_xml = text[start:end]
        assert "<f>" in cell_xml, f"{cell} is not a formula cell"
        fixed = cell_xml.replace("<v></v>", f"<v>{value}</v>").replace("<v />", f"<v>{value}</v>")
        fixed = fixed.replace("<v/>", f"<v>{value}</v>")
        assert fixed != cell_xml, "no empty <v> in the formula cell"
        members[sheet_part] = (text[:start] + fixed + text[end:]).encode("utf-8")

    return edit_zip(data, edit)


def xlsx_text_box_drawing(text: str) -> str:
    """A spreadsheet drawing holding one text box (`xdr:sp` with a `txBody`)."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<xdr:twoCellAnchor><xdr:from><xdr:col>5</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>5"
        "</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>8</xdr:col>"
        "<xdr:colOff>0</xdr:colOff><xdr:row>8</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>"
        '<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="2" name="TextBox 1"/>'
        '<xdr:cNvSpPr txBox="1"/></xdr:nvSpPr><xdr:spPr><a:prstGeom prst="rect"><a:avLst/>'
        "</a:prstGeom></xdr:spPr><xdr:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r>"
        f"<a:t>{text}</a:t></a:r></a:p></xdr:txBody></xdr:sp><xdr:clientData/>"
        "</xdr:twoCellAnchor></xdr:wsDr>"
    )


def add_xlsx_text_box(
    data: bytes, text: str, *, sheet_part: str = "xl/worksheets/sheet1.xml"
) -> bytes:
    """`data` with a drawing part holding a text box, attached to the sheet `sheet_part`."""
    rels_part = sheet_part.replace("worksheets/", "worksheets/_rels/") + ".rels"
    rel_id = "rIdTextBox"

    def edit(members: dict[str, bytes]) -> None:
        members["xl/drawings/drawing9.xml"] = xlsx_text_box_drawing(text).encode("utf-8")
        types = members[CONTENT_TYPES].decode("utf-8")
        override = f'<Override PartName="/xl/drawings/drawing9.xml" ContentType="{CT_DRAWING}"/>'
        members[CONTENT_TYPES] = types.replace("</Types>", override + "</Types>").encode("utf-8")
        rel = (
            f'<Relationship Id="{rel_id}" Type="{REL_DRAWING}" Target="../drawings/drawing9.xml"/>'
        )
        if rels_part in members:
            rels = members[rels_part].decode("utf-8")
            members[rels_part] = rels.replace("</Relationships>", rel + "</Relationships>").encode(
                "utf-8"
            )
        else:
            members[rels_part] = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships '
                'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f"{rel}</Relationships>"
            ).encode()
        sheet = members[sheet_part].decode("utf-8")
        ref = (
            '<drawing xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
            f'relationships" r:id="{rel_id}"/>'
        )
        members[sheet_part] = sheet.replace("</worksheet>", ref + "</worksheet>").encode("utf-8")

    return edit_zip(data, edit)


def core_dates() -> dict[str, datetime]:
    """Two fixed dates for the core-property fixtures."""
    return {
        "created": datetime(2024, 3, 5, 10, 0, 0),
        "modified": datetime(2024, 6, 7, 11, 30, 0),
    }


REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_WORKSHEET = f"{REL_NS}/worksheet"
REL_TABLE = f"{REL_NS}/table"
SHEET_PART = "xl/worksheets/sheet1.xml"


def _add_relationships(text: str, ids: list[str], rel_type: str, target: str) -> str:
    rels = "".join(f'<Relationship Id="{i}" Type="{rel_type}" Target="{target}"/>' for i in ids)
    return text.replace("</Relationships>", rels + "</Relationships>")


def repeat_sheet_entries(data: bytes, copies: int) -> bytes:
    """`data` (one worksheet, `xl/worksheets/sheet1.xml`) with `copies` more `<sheet>` entries in
    `xl/workbook.xml`, each under its own name and relationship, every relationship naming the
    same worksheet part: one part listed as many sheets (FB-U16c, U16-R1)."""
    ids = [f"rIdRepeat{i}" for i in range(copies)]

    def edit(members: dict[str, bytes]) -> None:
        book = members["xl/workbook.xml"].decode("utf-8")
        entries = "".join(
            f'<sheet xmlns:r="{REL_NS}" name="Copy{i}" sheetId="{100 + i}" state="visible" '
            f'r:id="{rel_id}"/>'
            for i, rel_id in enumerate(ids)
        )
        assert book.count("</sheets>") == 1
        members["xl/workbook.xml"] = book.replace("</sheets>", entries + "</sheets>").encode()
        rels_part = "xl/_rels/workbook.xml.rels"
        rels = members[rels_part].decode("utf-8")
        members[rels_part] = _add_relationships(
            rels, ids, REL_WORKSHEET, "/xl/worksheets/sheet1.xml"
        ).encode()

    return edit_zip(data, edit)


def repeat_table_parts(data: bytes, copies: int) -> bytes:
    """`data` (one worksheet with one table part, `xl/tables/table1.xml`) with `copies` more
    `<tablePart>` entries on the sheet, each through its own relationship to the same table part
    (FB-U16c, U16-R1)."""
    ids = [f"rIdRepeat{i}" for i in range(copies)]
    sheet_part = "xl/worksheets/sheet1.xml"

    def edit(members: dict[str, bytes]) -> None:
        sheet = members[sheet_part].decode("utf-8")
        parts = "".join(f'<tablePart xmlns:r="{REL_NS}" r:id="{i}"/>' for i in ids)
        assert sheet.count("</tableParts>") == 1
        sheet = sheet.replace("</tableParts>", parts + "</tableParts>")
        members[sheet_part] = sheet.replace(
            '<tableParts count="1">', f'<tableParts count="{copies + 1}">'
        ).encode()
        rels_part = "xl/worksheets/_rels/sheet1.xml.rels"
        rels = members[rels_part].decode("utf-8")
        members[rels_part] = _add_relationships(
            rels, ids, REL_TABLE, "/xl/tables/table1.xml"
        ).encode()

    return edit_zip(data, edit)


def pad_to_ratio(data: bytes, max_ratio: float = 80.0) -> bytes:
    """`data` with XML comments of incompressible text appended to each XML member whose
    expansion ratio is above `max_ratio`, so the file passes SEC-092's per-member ratio check (a
    probe built of one element repeated compresses far better than a real document; FB-U16d). The
    comments follow the root element, where XML allows them, and are the same on every run."""
    import random
    import zlib

    rng = random.Random(0)

    def deflated(content: bytes) -> int:
        packer = zlib.compressobj(6, zlib.DEFLATED, -15)
        return len(packer.compress(content) + packer.flush())

    def edit(members: dict[str, bytes]) -> None:
        for name in list(members):
            if not name.endswith((".xml", ".rels")):
                continue
            content = members[name]
            while len(content) / max(1, deflated(content)) > max_ratio:
                need = int(len(content) / max_ratio) - deflated(content) + 64
                noise = "".join(rng.choice("0123456789abcdef") for _ in range(2 * need))
                content += f"<!--{noise}-->".encode()
            members[name] = content

    return edit_zip(data, edit)


SML_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_SHARED_STRINGS = f"{REL_NS}/sharedStrings"
CT_SHARED_STRINGS = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"


def shared_string_row(data: bytes, text: str, cells: int, sheet_part: str = SHEET_PART) -> bytes:
    """`data` with a part `xl/sharedStrings.xml` holding the one string `text`, and row 1 of
    `sheet_part` replaced by `cells` cells that all name it (`t="s"`, index 0). `openpyxl` writes
    inline strings, so a row of shared-string references is written here (FB-U16d, U16-S3)."""
    import re

    from openpyxl.utils import get_column_letter

    strings = f'<sst xmlns="{SML_NS}" count="{cells}" uniqueCount="1"><si><t>{text}</t></si></sst>'
    data = add_part(
        data,
        "xl/sharedStrings.xml",
        strings,
        content_type=CT_SHARED_STRINGS,
        relationship_type=REL_SHARED_STRINGS,
        relationships_part="xl/_rels/workbook.xml.rels",
        target="sharedStrings.xml",
    )
    row = "".join(f'<c r="{get_column_letter(c)}1" t="s"><v>0</v></c>' for c in range(1, cells + 1))

    def edit(members: dict[str, bytes]) -> None:
        sheet = members[sheet_part].decode("utf-8")
        new, count = re.subn(r'<row r="1"[^>]*>.*?</row>', f'<row r="1">{row}</row>', sheet)
        assert count == 1, "the sheet has no row 1"
        members[sheet_part] = new.encode("utf-8")

    return edit_zip(data, edit)
