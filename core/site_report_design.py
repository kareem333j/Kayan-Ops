"""Generate an A4 site-work daily report PDF matching the KAYAN GROUP reference design."""
import base64
import re
import unicodedata
from io import BytesIO
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageTemplate,
    Paragraph, Spacer, Table, TableStyle,
    Image as RLImage,
)
from reportlab.lib.utils import ImageReader
from xml.sax.saxutils import escape

# ── Brand colours ───────────────────────────────────────────────────────────
ORANGE  = colors.HexColor('#F26822')
NAVY    = colors.HexColor('#14394B')
LTGRAY  = colors.HexColor('#F2F4F7')
DKGRAY  = colors.HexColor('#687D8C')
WHITE   = colors.white
BLACK   = colors.HexColor('#1A1A1A')

LOGO_PATH = Path(__file__).resolve().parent.parent / 'assets' / 'company-logo.png'

# ── Page geometry ────────────────────────────────────────────────────────────
PW, PH = A4          # 595.27 x 841.89 pt
MARGIN  = 20 * mm    # left / right page margin
CONTENT_W = PW - 2 * MARGIN   # usable content width ≈ 455 pt
HEADER_H  = 120      # height of the header banner area
FOOTER_H  = 22       # height of the footer bar


# ── Arabic helpers ───────────────────────────────────────────────────────────
def _register_fonts():
    fonts_dir = Path(__file__).resolve().parent.parent / 'assets' / 'fonts'
    candidates_r = [
        fonts_dir / 'Dubai-Regular.ttf',
        Path('C:/Windows/Fonts/DUBAI-REGULAR.TTF'),
        Path('C:/Windows/Fonts/tahoma.ttf'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
    ]
    candidates_b = [
        fonts_dir / 'Dubai-Bold.ttf',
        Path('C:/Windows/Fonts/DUBAI-BOLD.TTF'),
        Path('C:/Windows/Fonts/tahomabd.ttf'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
    ]
    regular = next((p for p in candidates_r if p.exists()), None)
    bold    = next((p for p in candidates_b if p.exists()), regular)
    if regular is None:
        raise ValueError('خط عربي غير متاح لتصدير PDF')
    for name, path in [('SR', regular), ('SB', bold)]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(path)))


def ar(text: str) -> str:
    """Shape & bidi-flip Arabic text for ReportLab."""
    text = re.sub(r'\d{4}-\d{2}-\d{2}',
                  lambda m: '\u202a' + m[0] + '\u202c', str(text))
    shaped = get_display(arabic_reshaper.reshape(text))
    cmap = pdfmetrics.getFont('SR').face.charToGlyph
    return ''.join(
        ch if ord(ch) in cmap else unicodedata.normalize('NFKC', ch)
        for ch in shaped
    )


def para(text, font='SR', size=11, color=BLACK, align=2, leading=None):
    """Return a Paragraph with Arabic shaping."""
    if leading is None:
        leading = size * 1.7
    style = ParagraphStyle(
        'x', fontName=font, fontSize=size, leading=leading,
        alignment=align, textColor=color,
    )
    return Paragraph(escape(ar(str(text))), style)


# ── Decorative drawing helpers ───────────────────────────────────────────────
def _chevron(canvas, x, y, size, direction='right', fill=ORANGE):
    """Draw a small filled right-angle chevron/triangle corner decoration."""
    canvas.setFillColor(fill)
    p = canvas.beginPath()
    if direction == 'topleft':
        p.moveTo(x, y); p.lineTo(x + size, y); p.lineTo(x, y - size)
    elif direction == 'topright':
        p.moveTo(x, y); p.lineTo(x - size, y); p.lineTo(x, y - size)
    elif direction == 'bottomleft':
        p.moveTo(x, y); p.lineTo(x + size, y); p.lineTo(x, y + size)
    elif direction == 'bottomright':
        p.moveTo(x, y); p.lineTo(x - size, y); p.lineTo(x, y + size)
    p.close()
    canvas.drawPath(p, fill=1, stroke=0)


def _draw_header(canvas, logo_reader, logo_aspect):
    """Draw the full-width header banner matching the reference."""
    # Background bar
    canvas.setFillColor(WHITE)
    canvas.rect(0, PH - HEADER_H, PW, HEADER_H, fill=1, stroke=0)

    # Orange top-right large triangle
    canvas.setFillColor(ORANGE)
    p = canvas.beginPath()
    p.moveTo(PW, PH); p.lineTo(PW - 170, PH); p.lineTo(PW, PH - 110); p.close()
    canvas.drawPath(p, fill=1, stroke=0)

    # Navy top-left large triangle
    canvas.setFillColor(NAVY)
    p = canvas.beginPath()
    p.moveTo(0, PH); p.lineTo(170, PH); p.lineTo(0, PH - 110); p.close()
    canvas.drawPath(p, fill=1, stroke=0)

    # Smaller orange accent on left (inner chevron)
    canvas.setFillColor(ORANGE)
    p = canvas.beginPath()
    p.moveTo(0, PH - 80); p.lineTo(50, PH - 110); p.lineTo(0, PH - 110); p.close()
    canvas.drawPath(p, fill=1, stroke=0)

    # Smaller navy accent on right (inner chevron)
    canvas.setFillColor(NAVY)
    p = canvas.beginPath()
    p.moveTo(PW, PH - 80); p.lineTo(PW - 50, PH - 110); p.lineTo(PW, PH - 110); p.close()
    canvas.drawPath(p, fill=1, stroke=0)

    # Thin orange stripe at bottom of header
    canvas.setFillColor(ORANGE)
    canvas.rect(0, PH - HEADER_H, PW, 3, fill=1, stroke=0)

    # Logo centered
    if logo_reader:
        lw = 155
        lh = lw / logo_aspect
        lx = (PW - lw) / 2
        ly = PH - HEADER_H + (HEADER_H - lh) / 2
        canvas.drawImage(logo_reader, lx, ly, width=lw, height=lh, mask='auto')


def _draw_footer(canvas):
    """Draw bottom footer bar."""
    # Navy base bar
    canvas.setFillColor(NAVY)
    canvas.rect(0, 0, PW, FOOTER_H, fill=1, stroke=0)

    # Orange diagonal accent bottom-right
    canvas.setFillColor(ORANGE)
    p = canvas.beginPath()
    p.moveTo(PW - 170, 0); p.lineTo(PW, 0); p.lineTo(PW, FOOTER_H + 10)
    p.lineTo(PW - 130, FOOTER_H + 10); p.close()
    canvas.drawPath(p, fill=1, stroke=0)

    # Orange small accent bottom-left (parallelograms)
    p = canvas.beginPath()
    p.moveTo(20, 0); p.lineTo(80, 0); p.lineTo(65, FOOTER_H); p.lineTo(5, FOOTER_H); p.close()
    canvas.drawPath(p, fill=1, stroke=0)

    p = canvas.beginPath()
    p.moveTo(90, 0); p.lineTo(140, 0); p.lineTo(125, FOOTER_H); p.lineTo(75, FOOTER_H); p.close()
    canvas.drawPath(p, fill=1, stroke=0)


def _draw_image_cell(canvas, img_reader, x, y, cell_w, cell_h, label=''):
    """
    Draw a single image cell: light-gray fill, rounded border,
    orange corner chevrons, the image centred, and a label below.
    """
    pad = 6
    r   = 6   # corner radius

    # Background fill
    canvas.setFillColor(LTGRAY)
    canvas.roundRect(x, y, cell_w, cell_h, r, fill=1, stroke=0)

    # Border (dashed navy)
    canvas.setStrokeColor(NAVY)
    canvas.setLineWidth(0.6)
    canvas.roundRect(x, y, cell_w, cell_h, r, fill=0, stroke=1)

    # Corner chevrons  (orange – top-left / bottom-right)
    sz = 12
    _chevron(canvas, x,          y + cell_h, sz, 'topleft',    ORANGE)
    _chevron(canvas, x + cell_w, y,          sz, 'bottomright', ORANGE)
    # Navy - top-right / bottom-left
    _chevron(canvas, x + cell_w, y + cell_h, sz, 'topright',    NAVY)
    _chevron(canvas, x,          y,          sz, 'bottomleft',  NAVY)

    # Draw image if available
    if img_reader:
        iw = cell_w - 2 * pad
        ih = cell_h - 2 * pad - (14 if label else 0)
        canvas.drawImage(img_reader, x + pad, y + (14 if label else 0) + pad,
                         width=iw, height=ih, preserveAspectRatio=True,
                         anchor='c', mask='auto')
    else:
        # Placeholder icon
        cx, cy = x + cell_w / 2, y + cell_h / 2 + (6 if label else 0)
        icon_w, icon_h = 48, 36
        canvas.setFillColor(colors.HexColor('#C8D4DB'))
        canvas.roundRect(cx - icon_w / 2, cy - icon_h / 2, icon_w, icon_h, 4, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor('#9AB0BC'))
        # Mountain silhouette simplified
        p2 = canvas.beginPath()
        p2.moveTo(cx - icon_w/2 + 4, cy - icon_h/2 + 8)
        p2.lineTo(cx - 4, cy + icon_h/2 - 6)
        p2.lineTo(cx + icon_w/2 - 4, cy - icon_h/2 + 8)
        p2.close()
        canvas.drawPath(p2, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor('#B0C8D4'))
        p3 = canvas.beginPath()
        p3.moveTo(cx - 2, cy - icon_h/2 + 8)
        p3.lineTo(cx + icon_w/2 - 4, cy + icon_h/2 - 6)
        p3.lineTo(cx + icon_w/2 - 4, cy - icon_h/2 + 8)
        p3.close()
        canvas.drawPath(p3, fill=1, stroke=0)
        # Sun circle
        canvas.setFillColor(colors.HexColor('#E0D090'))
        canvas.circle(cx - icon_w/2 + 12, cy + icon_h/2 - 10, 5, fill=1, stroke=0)

    # Label
    if label:
        canvas.setFillColor(NAVY)
        canvas.setFont('SR', 9)
        canvas.drawCentredString(x + cell_w / 2, y + 4, ar(label))


def _draw_details_box(canvas, details_lines, x, y, box_w, box_h):
    """
    Draw the 'تفاصيل الأعمال' box:
    - light background with dashed border
    - orange tab on the right showing the section title
    - bullet points inside
    """
    tab_w  = 140
    tab_h  = 28
    r      = 6

    # Main box background
    canvas.setFillColor(WHITE)
    canvas.roundRect(x, y, box_w, box_h, r, fill=1, stroke=0)
    # Dashed border
    canvas.setStrokeColor(ORANGE)
    canvas.setLineWidth(0.8)
    canvas.setDash(4, 3)
    canvas.roundRect(x, y, box_w, box_h, r, fill=0, stroke=1)
    canvas.setDash()  # reset dash

    # Orange corner chevrons on detail box
    sz = 12
    _chevron(canvas, x,         y + box_h, sz, 'topleft',    ORANGE)
    _chevron(canvas, x + box_w, y,         sz, 'bottomright', ORANGE)
    _chevron(canvas, x + box_w, y + box_h, sz, 'topright',    NAVY)
    _chevron(canvas, x,         y,         sz, 'bottomleft',  NAVY)

    # Orange tab on top-right corner
    tab_x = x + box_w - tab_w
    tab_y = y + box_h - tab_h
    canvas.setFillColor(ORANGE)
    canvas.roundRect(tab_x, tab_y, tab_w, tab_h, r, fill=1, stroke=0)
    # Clip the left corners of tab to be square (orange overlapping gray area)
    canvas.setFillColor(ORANGE)
    canvas.rect(tab_x, tab_y, tab_w / 2, tab_h, fill=1, stroke=0)

    # Tab icon (📋) – use text symbol
    canvas.setFillColor(WHITE)
    canvas.setFont('SR', 10)
    canvas.drawRightString(x + box_w - 8, tab_y + 9, ar('📋 تفاصيل الأعمال'))

    # Bullet points
    canvas.setFillColor(BLACK)
    canvas.setFont('SR', 11)
    line_h = 18
    text_y = y + box_h - tab_h - 8
    for line in details_lines:
        if text_y < y + 10:
            break
        bullet = ar('• ' + line)
        canvas.drawRightString(x + box_w - 14, text_y, bullet)
        text_y -= line_h


# ── Main generator ────────────────────────────────────────────────────────────
def generate_site_report_pdf(data: dict) -> bytes:
    _register_fonts()

    # Load logo
    logo_reader = logo_aspect = None
    if LOGO_PATH.is_file():
        from PIL import Image as PILImage
        with PILImage.open(LOGO_PATH) as img:
            img2 = img.convert('RGBA')
            bounds = img2.getchannel('A').getbbox()
            if bounds:
                img2 = img2.crop(bounds)
                logo_aspect = img2.width / img2.height
                buf = BytesIO()
                img2.save(buf, format='PNG')
                buf.seek(0)
                logo_reader = ImageReader(buf)

    # Parse inputs
    site_name   = data.get('site_name', '')
    report_date = data.get('date', '')
    raw_details = data.get('details', '')
    images_b64  = data.get('images', [])

    # Format date  2026-09-30  →  2026 / 09 / 30
    try:
        y, m, d = report_date.split('-')
        fmt_date = f'{y} / {m} / {d}'
    except Exception:
        fmt_date = report_date

    # Bullet lines from details
    detail_lines = [ln.strip() for ln in raw_details.split('\n') if ln.strip()]

    # Decode images
    img_readers = []
    for b64 in images_b64[:6]:
        if not b64:
            img_readers.append(None)
            continue
        try:
            raw = b64.split('base64,')[-1]
            img_readers.append(ImageReader(BytesIO(base64.b64decode(raw))))
        except Exception:
            img_readers.append(None)

    # ── Build PDF ────────────────────────────────────────────────────────────
    buf = BytesIO()

    # We use a custom canvas approach via onPage callbacks
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(buf, pagesize=A4)
    c.setTitle(ar('تقرير الأعمال اليومي'))
    c.setAuthor('Kayan Group')

    def draw_page_chrome():
        _draw_header(c, logo_reader, logo_aspect or 1)
        _draw_footer(c)

    draw_page_chrome()

    # ── Content start Y (below header) ──────────────────────────────────────
    cy = PH - HEADER_H - 18   # current y cursor

    # ── Title ────────────────────────────────────────────────────────────────
    # Two orange dashes + title text
    dash_w = 30
    dash_h = 2.5
    title_font_size = 18
    c.setFillColor(ORANGE)
    # We'll draw title via string, measuring width manually
    title_ar = ar(f'تقرير يومي بالأعمال لموقع:  {site_name}')
    full_title_w = pdfmetrics.stringWidth(title_ar, 'SB', title_font_size)

    # Title centered
    title_x = (PW - full_title_w) / 2
    # Draw left orange dash
    c.setFillColor(ORANGE)
    c.rect(title_x - dash_w - 8, cy - title_font_size / 2 + 1, dash_w, dash_h, fill=1, stroke=0)
    # Draw right orange dash
    c.rect(title_x + full_title_w + 8, cy - title_font_size / 2 + 1, dash_w, dash_h, fill=1, stroke=0)

    # Draw title text – site name part in orange, rest in navy
    c.setFillColor(NAVY)
    prefix_ar = ar('تقرير يومي بالأعمال لموقع:')
    prefix_w  = pdfmetrics.stringWidth(prefix_ar, 'SB', title_font_size)
    space_w   = pdfmetrics.stringWidth(' ', 'SB', title_font_size)
    site_ar   = ar(f'  {site_name}')
    # draw right-to-left: site name (orange) then prefix (navy)
    # In bidi, the whole string is already flipped by ar(), so draw as one string
    # But we want site_name orange → use two drawString calls
    c.setFont('SB', title_font_size)
    c.setFillColor(ORANGE)
    c.drawString(title_x, cy, title_ar)   # full string orange first as base
    # Overdraw the prefix part in navy
    # Re-measure prefix inside full title
    site_only_ar = ar(site_name)
    site_only_w  = pdfmetrics.stringWidth(site_only_ar, 'SB', title_font_size)
    # The prefix appears to the right in RTL output; draw navy over it
    c.setFillColor(NAVY)
    c.drawString(title_x + site_only_w + space_w * 2, cy, ar('تقرير يومي بالأعمال لموقع:'))

    cy -= title_font_size + 6

    # ── Date ─────────────────────────────────────────────────────────────────
    date_str = ar(f'التاريخ:  {fmt_date}')
    c.setFont('SB', 13)
    c.setFillColor(NAVY)
    c.drawCentredString(PW / 2, cy, date_str)
    cy -= 22

    # ── Details Box ──────────────────────────────────────────────────────────
    # Height: header tab (28) + lines*18 + padding (20), min 90
    box_h = max(90, 28 + len(detail_lines) * 18 + 24)
    box_x = MARGIN
    box_w = CONTENT_W
    box_y = cy - box_h
    _draw_details_box(c, detail_lines, box_x, box_y, box_w, box_h)
    cy = box_y - 18

    # ── Images Grid ──────────────────────────────────────────────────────────
    if img_readers or True:  # always draw 6 slots
        cols    = 2
        gap     = 12
        cell_w  = (CONTENT_W - gap) / cols
        cell_h  = cell_w * 0.65   # ~landscape ratio

        # How many rows needed
        n_images = max(len(img_readers), 6)   # always 6 slots shown
        while len(img_readers) < n_images:
            img_readers.append(None)

        rows = (n_images + cols - 1) // cols

        # Check if images fit on current page
        grid_h = rows * (cell_h + gap)
        if cy - grid_h < FOOTER_H + 10:
            # Start new page
            c.showPage()
            draw_page_chrome()
            cy = PH - HEADER_H - 18

        for idx in range(n_images):
            row = idx // cols
            col = idx % cols
            # Right-to-left column order (RTL)
            col_rtl = cols - 1 - col
            cell_x = MARGIN + col_rtl * (cell_w + gap)
            cell_y = cy - (row + 1) * (cell_h + gap) + gap

            reader = img_readers[idx] if idx < len(img_readers) else None
            label  = ar(f'صورة {idx + 1}')
            _draw_image_cell(c, reader, cell_x, cell_y, cell_w, cell_h, label)

    c.save()
    buf.seek(0)
    return buf.read()
