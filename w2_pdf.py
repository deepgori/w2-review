"""W-2s as PDFs, and the text a pipeline pulls back out of them.

Clients download W-2s from payroll portals as PDFs with a text layer. The app works
the same way: it draws each made-up W-2 as a PDF in its payroll company's layout,
pulls the text back out with pypdf, and the model reads that text. A PDF with no text
layer (a scan or a phone photo) yields almost no words, so the checks hold it as
unreadable instead of guessing; reading scans needs OCR, which this prototype doesn't do.
"""
import io
import re
from datetime import datetime, timezone

from fpdf import FPDF

PAGE = (216, 140)          # mm: one W-2 copy, about half a US Letter page
MARGIN = 8
ROW = 7.2
FOOTER = "Made-up W-2 for testing w2-review. Not a real tax document."


def _cells(line):
    """Split one line of a layout into cells of (label, value)."""
    if " | " in line:                                   # table layouts: labels in one row, amounts in the next
        return [(part.strip(), "") for part in line.split(" | ")]
    if "  " in line.strip():                            # "1 Wages, tips, other compensation  84,210.00"
        label, value = re.split(r"\s{2,}", line.strip(), maxsplit=1)
        return [(label, value)]
    if ": " in line:                                    # "Box 1 - Wages, tips, other compensation: 84,210.00"
        label, value = line.rsplit(": ", 1)
        return [(label + ":", value)]
    return [(line.strip(), "")]


def _latin(text):
    """The PDF's built-in fonts cover Latin-1 only."""
    return text.encode("latin-1", "replace").decode("latin-1")


def to_pdf(text):
    """The W-2 text drawn as a one-page form PDF. Same text, same PDF."""
    lines = text.splitlines()
    title, rest = (lines[0], lines[1:]) if lines else ("", [])
    row_height = ROW if len(rest) <= 16 else max(4.0, (PAGE[1] - 2 * MARGIN - 15) / len(rest))
    height = max(60, 2 * MARGIN + 9 + len(rest) * row_height + 7)          # the form, with no empty space below
    pdf = FPDF(orientation="L", unit="mm", format=(height, PAGE[0]))
    pdf.set_creation_date(datetime(2026, 1, 1, tzinfo=timezone.utc))   # same text, same bytes
    pdf.set_auto_page_break(False)
    pdf.set_margins(MARGIN, MARGIN, MARGIN)
    pdf.add_page()
    width = PAGE[0] - 2 * MARGIN

    pdf.set_fill_color(234, 238, 245)
    pdf.set_draw_color(70, 80, 100)
    pdf.set_line_width(0.3)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(width, 9, _latin(title), border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

    for line in rest:
        cells = _cells(line) if line.strip() else [("", "")]
        cell_width = width / len(cells)
        y = pdf.get_y()
        for i, (label, value) in enumerate(cells):
            x = MARGIN + i * cell_width
            pdf.rect(x, y, cell_width, row_height)
            is_amount = bool(re.fullmatch(r"[A-Z]{0,2}\s*\$?[\d,]*\.?\d*", label)) and any(c.isdigit() for c in label)
            pdf.set_xy(x + 1.5, y)
            pdf.set_font("Helvetica", "B" if is_amount else "", 9 if is_amount else 7.5)
            pdf.cell(cell_width - 3, row_height, _latin(label), align="R" if is_amount and not value else "L")
            if value:
                pdf.set_xy(x + 1.5, y)
                pdf.set_font("Helvetica", "B", 9)
                pdf.cell(cell_width - 3, row_height, _latin(value), align="R")
        pdf.set_xy(MARGIN, y + row_height)
    pdf.set_xy(MARGIN, pdf.get_y() + 1.5)
    pdf.set_font("Helvetica", "I", 6.5)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(width, 4, FOOTER, align="R")
    return bytes(pdf.output())


def text_of(pdf_bytes):
    """The text a pipeline pulls out of a PDF's text layer, page by page."""
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = [(page.extract_text() or "") for page in reader.pages[:4]]
    return "\n".join(p.strip() for p in pages if p.strip())


def to_png(pdf_bytes, scale=2.0):
    """The first page as a PNG, to show on the page."""
    import pypdfium2 as pdfium
    page = pdfium.PdfDocument(pdf_bytes)[0]
    image = page.render(scale=scale).to_pil()
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
