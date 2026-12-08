"""Convert the Chris Creamer methodology Markdown into a formatted DOCX.

Usage: python md2docx.py <input.md> <output.docx>
"""
import re
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

LATIN = "Segoe UI"
EAST = "微软雅黑"
MONO = "Consolas"

INLINE_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\*[^*\s][^*]*\*|<https?://[^>]+>|https?://\S+)")


def force_font(run, latin=LATIN, east=EAST):
    run.font.name = latin
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), east)


def style_font(style, latin=LATIN, east=EAST, size=None):
    style.font.name = latin
    if size:
        style.font.size = size
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), east)


ZWSP = "\u200b"


def soften(text):
    """Insert zero-width break opportunities inside long unbroken tokens."""
    out = []
    for token in re.split(r"(\s+)", text):
        if len(token) > 20 and " " not in token:
            token = re.sub(r"([/.\-?&=_])", r"\1" + ZWSP, token)
        out.append(token)
    return "".join(out)


def add_inline(paragraph, text):
    text = text.replace("\\|", "|")
    for piece in INLINE_RE.split(text):
        if not piece:
            continue
        piece = soften(piece) if piece.strip() and " " not in piece.strip() else piece
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            run = paragraph.add_run(piece[2:-2])
            run.bold = True
            force_font(run)
        elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            run = paragraph.add_run(piece[1:-1])
            force_font(run, MONO, MONO)
            run.font.size = Pt(9.5)
        elif piece.startswith("<http") and piece.endswith(">"):
            run = paragraph.add_run(piece[1:-1])
            force_font(run)
            run.font.color.rgb = RGBColor(0x0B, 0x5C, 0xAB)
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            run = paragraph.add_run(piece[1:-1])
            run.italic = True
            force_font(run)
        else:
            run = paragraph.add_run(piece)
            force_font(run)


def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    cells = []
    buf = ""
    i = 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line):
            buf += line[i:i + 2]
            i += 2
            continue
        if line[i] == "|":
            cells.append(buf.strip())
            buf = ""
        else:
            buf += line[i]
        i += 1
    cells.append(buf.strip())
    return cells


def is_sep_row(cells):
    return all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) or c == "" for c in cells)


TEXT_WIDTH_TWIPS = 9972  # Letter (12240) minus 2 x 2cm margins (1134)


def disp_len(text):
    text = re.sub(r"\*\*|`|<|>", "", text)
    return sum(2 if ord(ch) > 0x2E80 else 1 for ch in text)


def apply_widths(table, rows, ncols):
    from docx.shared import Twips

    weights = []
    for c in range(ncols):
        vals = sorted(disp_len(r[c]) for r in rows if c < len(r))
        if not vals:
            vals = [8]
        p85 = vals[min(len(vals) - 1, int(len(vals) * 0.85))]
        weights.append(max(8, min(p85, 140)))
    total = sum(weights)
    widths = [max(700, int(TEXT_WIDTH_TWIPS * w / total)) for w in weights]
    scale = TEXT_WIDTH_TWIPS / sum(widths)
    widths = [int(w * scale) for w in widths]

    table.autofit = False
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    table._tbl.tblPr.append(layout)
    for i, w in enumerate(widths):
        table.columns[i].width = Twips(w)
        for cell in table.columns[i].cells:
            cell.width = Twips(w)
    return widths


def build(md_path, out_path):
    lines = open(md_path, encoding="utf-8").read().replace("\r\n", "\n").split("\n")

    doc = Document()
    normal = doc.styles["Normal"]
    style_font(normal, size=Pt(10.5))
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.25

    for name, size in (("Heading 1", 17), ("Heading 2", 14), ("Heading 3", 12), ("Heading 4", 11)):
        try:
            st = doc.styles[name]
            style_font(st, size=Pt(size))
            st.font.color.rgb = RGBColor(0x14, 0x2A, 0x4A)
            st.font.bold = True
        except KeyError:
            pass
    try:
        style_font(doc.styles["Title"], size=Pt(24))
    except KeyError:
        pass

    sec = doc.sections[0]
    from docx.shared import Cm
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin = sec.bottom_margin = Cm(2.0)

    i = 0
    n = len(lines)
    while i < n:
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()

        # fenced code block
        if stripped.startswith("```"):
            i += 1
            block = []
            while i < n and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            for cl in block:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.line_spacing = 1.0
                run = p.add_run(cl if cl.strip() else " ")
                force_font(run, MONO, MONO)
                run.font.size = Pt(8)
            doc.add_paragraph()
            continue

        # table
        if stripped.startswith("|") and stripped.count("|") >= 2:
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            if len(rows) >= 2 and is_sep_row(rows[1]):
                header, body = rows[0], rows[2:]
            else:
                header, body = None, rows
            ncols = max(len(r) for r in rows)
            table = doc.add_table(rows=0, cols=ncols)
            table.style = "Table Grid"
            table.autofit = True
            if header is not None:
                cells = table.add_row().cells
                for c, txt in enumerate(header[:ncols]):
                    para = cells[c].paragraphs[0]
                    para.paragraph_format.space_after = Pt(2)
                    add_inline(para, txt)
                    for r in para.runs:
                        r.bold = True
            for row in body:
                cells = table.add_row().cells
                for c in range(ncols):
                    txt = row[c] if c < len(row) else ""
                    para = cells[c].paragraphs[0]
                    para.paragraph_format.space_after = Pt(2)
                    add_inline(para, txt)
            apply_widths(table, rows, ncols)
            doc.add_paragraph()
            continue

        # headings
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            if level == 1:
                p = doc.add_heading(level=0)
            else:
                p = doc.add_heading(level=min(level - 1, 4))
            add_inline(p, text)
            for r in p.runs:
                r.bold = True
            i += 1
            continue

        # horizontal rule
        if re.fullmatch(r"-{3,}", stripped):
            i += 1
            continue

        # blockquote
        if stripped.startswith(">"):
            text = stripped.lstrip(">").strip()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(18)
            p.paragraph_format.space_after = Pt(4)
            add_inline(p, text)
            for r in p.runs:
                r.italic = True
                r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
            i += 1
            continue

        # bullets
        m = re.match(r"^(\s*)[-*]\s+(.*)$", line)
        if m:
            indent = len(m.group(1))
            text = m.group(2)
            style = "List Bullet 2" if indent >= 2 else "List Bullet"
            try:
                p = doc.add_paragraph(style=style)
            except KeyError:
                p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
            add_inline(p, text)
            i += 1
            continue

        # numbered list
        m = re.match(r"^(\s*)\d+[.)]\s+(.*)$", line)
        if m:
            indent = len(m.group(1))
            style = "List Number 2" if indent >= 2 else "List Number"
            try:
                p = doc.add_paragraph(style=style)
            except KeyError:
                p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
            add_inline(p, m.group(2))
            i += 1
            continue

        if not stripped:
            i += 1
            continue

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        add_inline(p, stripped)
        i += 1

    doc.save(out_path)
    print(f"saved {out_path}")
    print(f"paragraphs={len(doc.paragraphs)} tables={len(doc.tables)} sections={len(doc.sections)}")


build(sys.argv[1], sys.argv[2])
