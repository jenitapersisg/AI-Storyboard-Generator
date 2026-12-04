
"""Export storyboards as PDF, DOCX, or Markdown.

DOCX generation uses Python's standard library, avoiding python-docx
and its lxml dependency.
"""

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    HRFlowable,
    ListFlowable,
    ListItem,
)


# Word document XML namespace
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

ET.register_namespace("w", W)


def _tag(name):
    return f"{{{W}}}{name}"


def _safe_inline_markdown(text: str) -> str:
    value = escape(text)
    value = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", value)
    value = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", value)
    value = re.sub(
        r"`([^`]+)`",
        r"<font name='Courier'>\1</font>",
        value,
    )
    return value


def _add_word_run(paragraph, text, bold=False, italic=False, code=False):
    """Add a formatted text run to a Word paragraph."""

    run = ET.SubElement(paragraph, _tag("r"))

    if bold or italic or code:
        properties = ET.SubElement(run, _tag("rPr"))

        if bold:
            ET.SubElement(properties, _tag("b"))

        if italic:
            ET.SubElement(properties, _tag("i"))

        if code:
            fonts = ET.SubElement(properties, _tag("rFonts"))
            fonts.set(_tag("ascii"), "Consolas")
            fonts.set(_tag("hAnsi"), "Consolas")

    text_element = ET.SubElement(run, _tag("t"))
    text_element.set(
        "{http://www.w3.org/XML/1998/namespace}space",
        "preserve",
    )
    text_element.text = text


def _add_inline_word_text(paragraph, text):
    """Convert simple Markdown bold, italic, and code into Word runs."""

    parts = re.split(r"(\*\*.*?\*\*|\*.*?\*|`.*?`)", text)

    for part in parts:
        if not part:
            continue

        if part.startswith("**") and part.endswith("**"):
            _add_word_run(paragraph, part[2:-2], bold=True)

        elif part.startswith("*") and part.endswith("*"):
            _add_word_run(paragraph, part[1:-1], italic=True)

        elif part.startswith("`") and part.endswith("`"):
            _add_word_run(paragraph, part[1:-1], code=True)

        else:
            _add_word_run(paragraph, part)


def _add_word_paragraph(body, text="", style=None):
    paragraph = ET.SubElement(body, _tag("p"))

    if style:
        properties = ET.SubElement(paragraph, _tag("pPr"))
        style_element = ET.SubElement(properties, _tag("pStyle"))
        style_element.set(_tag("val"), style)

    _add_inline_word_text(paragraph, text)
    return paragraph


def _build_word_styles():
    """Create basic paragraph styles for the DOCX document."""

    styles = ET.Element(_tag("styles"))

    normal = ET.SubElement(styles, _tag("style"))
    normal.set(_tag("type"), "paragraph")
    normal.set(_tag("default"), "1")
    normal.set(_tag("styleId"), "Normal")

    name = ET.SubElement(normal, _tag("name"))
    name.set(_tag("val"), "Normal")

    run_properties = ET.SubElement(normal, _tag("rPr"))
    fonts = ET.SubElement(run_properties, _tag("rFonts"))
    fonts.set(_tag("ascii"), "Aptos")
    fonts.set(_tag("hAnsi"), "Aptos")

    size = ET.SubElement(run_properties, _tag("sz"))
    size.set(_tag("val"), "20")

    style_definitions = [
        ("Title", "Title", "32", "172554"),
        ("Heading1", "heading 1", "30", "172554"),
        ("Heading2", "heading 2", "26", "172554"),
        ("Heading3", "heading 3", "22", "1E3A8A"),
        ("Quote", "Quote", "20", "475569"),
    ]

    for style_id, style_name, font_size, font_color in style_definitions:
        style = ET.SubElement(styles, _tag("style"))
        style.set(_tag("type"), "paragraph")
        style.set(_tag("styleId"), style_id)

        name = ET.SubElement(style, _tag("name"))
        name.set(_tag("val"), style_name)

        if style_id.startswith("Heading"):
            based_on = ET.SubElement(style, _tag("basedOn"))
            based_on.set(_tag("val"), "Normal")

        properties = ET.SubElement(style, _tag("rPr"))

        bold = ET.SubElement(properties, _tag("b"))

        color = ET.SubElement(properties, _tag("color"))
        color.set(_tag("val"), font_color)

        size = ET.SubElement(properties, _tag("sz"))
        size.set(_tag("val"), font_size)

    return ET.tostring(
        styles,
        encoding="utf-8",
        xml_declaration=True,
    )


def _markdown_to_docx(content: str) -> io.BytesIO:
    """Generate a DOCX file without python-docx or lxml."""

    document = ET.Element(_tag("document"))
    body = ET.SubElement(document, _tag("body"))

    for raw_line in content.splitlines():
        line = raw_line.rstrip()

        if not line:
            continue

        if line.startswith("### "):
            _add_word_paragraph(body, line[4:], "Heading3")

        elif line.startswith("## "):
            _add_word_paragraph(body, line[3:], "Heading2")

        elif line.startswith("# "):
            _add_word_paragraph(body, line[2:], "Heading1")

        elif line.startswith("> "):
            _add_word_paragraph(body, line[2:], "Quote")

        elif re.match(r"^\s*[-*]\s+", line):
            bullet_text = re.sub(r"^\s*[-*]\s+", "", line)
            _add_word_paragraph(body, "• " + bullet_text)

        elif re.match(r"^\s*\d+\.\s+", line):
            numbered_text = re.sub(r"^\s*\d+\.\s+", "", line)
            _add_word_paragraph(body, line.strip().split(maxsplit=1)[0] + " " + numbered_text)

        elif line.strip() == "---":
            _add_word_paragraph(
                body,
                "────────────────────────────────────────",
            )

        else:
            _add_word_paragraph(body, line)

    # Page layout
    section = ET.SubElement(body, _tag("sectPr"))

    page_size = ET.SubElement(section, _tag("pgSz"))
    page_size.set(_tag("w"), "11906")
    page_size.set(_tag("h"), "16838")

    margins = ET.SubElement(section, _tag("pgMar"))
    margins.set(_tag("top"), "1008")
    margins.set(_tag("bottom"), "1008")
    margins.set(_tag("left"), "1008")
    margins.set(_tag("right"), "1008")
    margins.set(_tag("header"), "720")
    margins.set(_tag("footer"), "720")
    margins.set(_tag("gutter"), "0")

    document_xml = ET.tostring(
        document,
        encoding="utf-8",
        xml_declaration=True,
    )

    content_types = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
    <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
    <Default Extension="xml" ContentType="application/xml"/>
    <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
    <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>
"""

    root_relationships = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
    <Relationship Id="rId1"
        Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
        Target="word/document.xml"/>
</Relationships>
"""

    document_relationships = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
    <Relationship Id="rId1"
        Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
        Target="styles.xml"/>
</Relationships>
"""

    output = io.BytesIO()

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", content_types)
        docx.writestr("_rels/.rels", root_relationships)
        docx.writestr("word/document.xml", document_xml)
        docx.writestr("word/styles.xml", _build_word_styles())
        docx.writestr("word/_rels/document.xml.rels", document_relationships)

    output.seek(0)
    return output


def _markdown_to_pdf(title: str, content: str) -> io.BytesIO:
    output = io.BytesIO()
    styles = getSampleStyleSheet()

    styles.add(ParagraphStyle(
        name="StoryboardTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=23,
        textColor=colors.HexColor("#172554"),
        alignment=TA_CENTER,
        spaceAfter=18,
    ))

    styles.add(ParagraphStyle(
        name="ScreenHeading",
        parent=styles["Heading2"],
        fontSize=13,
        leading=17,
        textColor=colors.HexColor("#172554"),
        spaceBefore=12,
        spaceAfter=7,
    ))

    styles.add(ParagraphStyle(
        name="BodySmall",
        parent=styles["BodyText"],
        fontSize=9.5,
        leading=14,
        spaceAfter=6,
    ))

    story = [
        Paragraph(escape(title), styles["StoryboardTitle"])
    ]

    bullet_items = []

    def flush_bullets():
        nonlocal bullet_items

        if bullet_items:
            story.append(ListFlowable(
                [
                    ListItem(
                        Paragraph(item, styles["BodySmall"])
                    )
                    for item in bullet_items
                ],
                bulletType="bullet",
                leftIndent=16,
                bulletFontSize=7,
            ))

            story.append(Spacer(1, 4))
            bullet_items = []

    for raw_line in content.splitlines():
        line = raw_line.strip()

        if not line:
            continue

        if line == "---":
            flush_bullets()
            story.append(Spacer(1, 4))
            story.append(HRFlowable(
                width="100%",
                thickness=0.6,
                color=colors.HexColor("#cbd5e1"),
            ))
            story.append(Spacer(1, 6))

        elif line.startswith("### "):
            flush_bullets()
            story.append(Paragraph(
                _safe_inline_markdown(line[4:]),
                styles["Heading3"],
            ))

        elif line.startswith("## "):
            flush_bullets()
            story.append(Paragraph(
                _safe_inline_markdown(line[3:]),
                styles["ScreenHeading"],
            ))

        elif line.startswith("# "):
            flush_bullets()
            story.append(Paragraph(
                _safe_inline_markdown(line[2:]),
                styles["Heading1"],
            ))

        elif re.match(r"^[-*]\s+", line):
            bullet_items.append(
                _safe_inline_markdown(
                    re.sub(r"^[-*]\s+", "", line)
                )
            )

        elif re.match(r"^\d+\.\s+", line):
            flush_bullets()
            story.append(Paragraph(
                _safe_inline_markdown(line),
                styles["BodySmall"],
            ))

        elif line.startswith("> "):
            flush_bullets()
            story.append(Paragraph(
                _safe_inline_markdown(line[2:]),
                styles["Italic"],
            ))

        else:
            flush_bullets()
            story.append(Paragraph(
                _safe_inline_markdown(line),
                styles["BodySmall"],
            ))

    flush_bullets()

    pdf = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=17 * mm,
        bottomMargin=17 * mm,
        title=title,
        author="AI eLearning Storyboard Generator",
    )

    pdf.build(story)
    output.seek(0)
    return output


def export_storyboard(title: str, content: str, file_format: str):
    file_format = file_format.lower().lstrip(".")

    if file_format == "md":
        return (
            io.BytesIO(content.encode("utf-8")),
            "text/markdown; charset=utf-8",
            "md",
        )

    if file_format == "docx":
        return (
            _markdown_to_docx(content),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "docx",
        )

    if file_format == "pdf":
        return (
            _markdown_to_pdf(title, content),
            "application/pdf",
            "pdf",
        )

    raise ValueError(
        "Unsupported download format. Choose PDF, DOCX, or MD."
    )
