"""Turns the plain-text Reddit reports (sentiment_notes.py) into Word and PDF files.

The text reports follow a few fixed habits, so the file is laid out by reading them: the first line is the title, a line
between two rows of "=" is a community heading, an all-capital line is a section heading, a line ending in ":" is a
sub-heading, "- " lines are bullets, "1. " lines are numbered posts, and what follows the row of "-" is the small print.
"""
import io
import re

from docx import Document
from docx.shared import Pt, RGBColor
from fpdf import FPDF

# (button label, file extension, mime type), in the order the menu shows them
FORMATS = {
    "txt": ("Text file (.txt)", "txt", "text/plain"),
    "docx": ("Word document (.docx)", "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "pdf": ("PDF (.pdf)", "pdf", "application/pdf"),
    "gdoc": ("Google Docs (.docx to upload)", "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
}
GOOGLE_NOTE = (
    "Google Docs: Tally cannot send a file to your Google account, so this saves a Word file that Google Docs opens. "
    "Upload it to Google Drive, then right-click it and choose Open with, Google Docs."
)
PLAIN_REPLACEMENTS = {"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "…": "...", "★": "*", " ": " "}


def blocks(text: str) -> list[tuple[str, str]]:
    """The report as (kind, text) pieces: title, meta, h1, h2, sub, bullet, item, row, para, footer."""
    lines = text.split("\n")
    out: list[tuple[str, str]] = []
    footer = False
    i = 0
    while i < len(lines):
        line, stripped = lines[i], lines[i].strip()
        i += 1
        if not stripped:
            continue
        if footer:
            out.append(("footer", stripped))
        elif not out:
            out.append(("title", stripped))
        elif set(stripped) == {"="}:
            if i < len(lines) and lines[i].strip() and set(lines[i].strip()) != {"="}:
                out.append(("h1", lines[i].strip()))
                i += 1
                if i < len(lines) and set(lines[i].strip()) == {"="}:
                    i += 1
        elif set(stripped) == {"-"}:
            footer = True
        elif stripped.startswith("- "):
            out.append(("bullet", stripped[2:]))
        elif re.match(r"^\d+\. ", stripped) and line.startswith(" "):
            item = stripped
            while i < len(lines) and lines[i].startswith("     ") and lines[i].strip():
                item += "\n" + lines[i].strip()
                i += 1
            out.append(("item", item))
        elif not line.startswith(" ") and stripped == stripped.upper() and any(c.isalpha() for c in stripped) and ":" not in stripped:
            out.append(("h2", stripped.capitalize() if len(stripped) > 3 else stripped))
        elif not line.startswith(" ") and stripped.endswith(":") and out[-1][0] != "title":
            out.append(("sub", stripped.rstrip(":")))
        elif line.startswith(" ") and re.search(r"\S {2,}\S", stripped):
            first, *rest = re.split(r" {2,}", stripped)
            out.append(("row", first + ": " + ", ".join(rest)))
        elif line.startswith(" "):
            out.append(("sub", stripped))
        else:
            out.append(("meta", stripped))
    return out


def as_docx(text: str) -> bytes:
    document = Document()
    styles = document.styles["Normal"]
    styles.font.name, styles.font.size = "Calibri", Pt(10.5)
    for kind, content in blocks(text):
        if kind == "title":
            document.add_heading(content, 0)
        elif kind == "h1":
            document.add_heading(content, 1)
        elif kind == "h2":
            document.add_heading(content, 2)
        elif kind == "sub":
            document.add_paragraph().add_run(content).bold = True
        elif kind == "bullet":
            document.add_paragraph(content, style="List Bullet")
        elif kind in ("item", "row"):
            paragraph = document.add_paragraph(content.replace("\n", " "))
            paragraph.paragraph_format.left_indent = Pt(18)
        elif kind == "footer":
            run = document.add_paragraph().add_run(content)
            run.italic, run.font.size, run.font.color.rgb = True, Pt(8.5), RGBColor(0x55, 0x55, 0x55)
        else:
            document.add_paragraph(content)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def plain(text: str) -> str:
    """Text the PDF's built-in font can draw: curly quotes and dashes made straight, anything else outside Latin-1 dropped."""
    for old, new in PLAIN_REPLACEMENTS.items():
        text = text.replace(old, new)
    return text.encode("latin-1", "ignore").decode("latin-1")


def as_pdf(text: str) -> bytes:
    pdf = FPDF(format="Letter", unit="pt")
    pdf.set_margins(54, 54, 54)
    pdf.set_auto_page_break(True, 54)
    pdf.add_page()
    width = pdf.w - 108

    def write(content: str, size: float, style: str = "", gap: float = 4, indent: float = 0, colour=(20, 20, 20)) -> None:
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*colour)
        pdf.set_x(54 + indent)
        pdf.multi_cell(width - indent, size * 1.35, plain(content), new_x="LMARGIN", new_y="NEXT", align="L")
        pdf.ln(gap)

    for kind, content in blocks(text):
        if kind == "title":
            write(content, 17, "B", 8)
        elif kind == "h1":
            pdf.ln(6)
            write(content, 14, "B", 4, colour=(42, 120, 214))
        elif kind == "h2":
            pdf.ln(4)
            write(content, 12, "B", 3)
        elif kind == "sub":
            write(content, 10.5, "B", 2)
        elif kind == "bullet":
            write("- " + content, 10, "", 3, indent=10)
        elif kind in ("item", "row"):
            write(content.replace("\n", " "), 9.5, "", 3, indent=18)
        elif kind == "footer":
            write(content, 8, "I", 2, colour=(90, 90, 90))
        else:
            write(content, 10, "", 3)
    return bytes(pdf.output())


def as_bytes(kind: str, text: str) -> bytes:
    """The report in one of the FORMATS."""
    if kind == "txt":
        return text.encode("utf-8")
    return as_pdf(text) if kind == "pdf" else as_docx(text)
