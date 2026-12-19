"""Template-matched RTL work reports: one data selection for Excel, print and PDF."""
import base64
import math
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from html import escape

ROOT=Path(__file__).resolve().parent.parent


def period(data):
    if data.get('title'):
        return data['title']
    return f"الأعمال المطلوبة من {data['from'] or 'بداية السجل'} إلى {data['to'] or 'نهاية السجل'}"


@lru_cache(maxsize=1)
def logo():
    from core.exports import report_logo
    result=report_logo()
    return result[0].getvalue() if result else b''


def chunks(value,width,lines=14):
    """Bound printed cell height without discarding even a character of long text."""
    width=max(3,int(width*.65));result=[];start=0;line=1;column=0
    for i,ch in enumerate(value):
        column+=1
        if ch=='\n' or column>=width:
            line+=1;column=0
        if line>lines:
            result.append(value[start:i+1]);start=i+1;line=1
    if start<len(value) or not result:result.append(value[start:])
    return result


def xlsx(data):
    # Application runtime uses the same installed export engine as other modules.
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter as col
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.drawing.image import Image
    wb=Workbook();ws=wb.active;ws.title='الفلاتر والمتابعة'
    ws.sheet_view.rightToLeft=True;ws.sheet_view.showGridLines=False
    columns=data['columns'];n=len(columns);end=col(n)
    ws.merge_cells(start_row=1,start_column=1,end_row=1,end_column=n)
    ws['A1']=period(data);ws['A1'].font=Font(name='Dubai',size=18,bold=True)
    ws['A1'].alignment=Alignment(horizontal='right',vertical='center',readingOrder=2)
    ws.row_dimensions[1].height=32
    ws.merge_cells(start_row=2,start_column=1,end_row=2,end_column=n)
    ws['A2']='تاريخ الطباعة: '+data['printed'];ws['A2'].font=Font(name='Dubai',size=12,bold=True)
    ws['A2'].alignment=Alignment(horizontal='center',vertical='center');ws.row_dimensions[2].height=28
    ws.row_dimensions[3].height=65
    pic=logo()
    if pic:
        im=Image(BytesIO(pic));ratio=im.width/im.height
        anchor=max(1,n-1);available=sum(c['width']*7 for c in columns[anchor-1:])-8
        im.width=min(78*ratio,max(25,available));im.height=im.width/ratio
        ws.add_image(im,f'{col(anchor)}3')
    lists=wb.create_sheet('القوائم');lists.sheet_state='hidden'
    border=Border(*( [Side(style='thin',color='9CA3AF')]*4 ))
    for j,c in enumerate(columns,1):
        ws.column_dimensions[col(j)].width=c['width']
        h=ws.cell(4,j,c['label']);h.font=Font(name='Dubai',size=13,bold=True)
        h.fill=PatternFill('solid',fgColor='FA9D8F');h.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True);h.border=border
        if c['kind']=='select' and c['options']:
            for i,opt in enumerate(c['options'],1):
                cell=lists.cell(i,j,opt['value']);cell.data_type='s'
            name=f'WorkOptions{j}';wb.defined_names.add(DefinedName(name,attr_text=f"'القوائم'!${col(j)}$1:${col(j)}${len(c['options'])}"))
            validation=DataValidation(type='list',formula1='='+name,allow_blank=True);validation.showErrorMessage=False
            ws.add_data_validation(validation);validation.add(f'{col(j)}5:{col(j)}{max(1000,len(data["rows"])+100)}')
    ws.row_dimensions[4].height=30
    i=5
    for source_index,row in enumerate(data['rows']):
        parts=[chunks(row['cells'].get(c['id'],''),c['width']) for c in columns]
        for part in range(max(map(len,parts))):
            lines=1
            for j,(c,pieces) in enumerate(zip(columns,parts),1):
                value=pieces[part] if part<len(pieces) else (pieces[0] if len(pieces)==1 else '')
                cell=ws.cell(i,j,value);cell.data_type='s'
                cell.font=Font(name='Dubai',size=12,bold=True,strike=row['completed'],color='52525B' if row['completed'] else '111827')
                cell.fill=PatternFill('solid',fgColor='E2F3DF' if row['created_on']==data['today'] else ('F2F2F2' if source_index%2 else 'FFFFFF'))
                cell.alignment=Alignment(horizontal='right' if c['id'] in ('description','notes') else 'center',vertical='center',wrap_text=True,readingOrder=2)
                cell.border=border
                lines=max(lines,sum(max(1,math.ceil(len(line)/max(3,c['width']*.65))) for line in value.split('\n')))
            ws.row_dimensions[i].height=min(409,max(36,lines*19+10));i+=1
    ws.freeze_panes='D5';ws.auto_filter.ref=f'A4:{end}{ws.max_row}'
    for r in range(i,i+data.get('blank_rows',0)):
        ws.row_dimensions[r].height=36
        for j in range(1,n+1):
            cell=ws.cell(r,j);cell.border=border
            cell.fill=PatternFill('solid',fgColor='FFFFFF')
            cell.font=Font(name='Dubai',size=12)
            cell.alignment=Alignment(horizontal='right',vertical='center',wrap_text=True,readingOrder=2)
    ws.print_title_rows='1:4';ws.print_area=f'A1:{end}{ws.max_row}'
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.orientation=data['orientation'];ws.page_setup.paperSize=ws.PAPERSIZE_A3 if data['paper']=='A3' else ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
    ws.page_margins.left=ws.page_margins.right=.2;ws.page_margins.top=ws.page_margins.bottom=.3
    ws.oddFooter.center.text='&P / &N';ws.oddFooter.right.text='كيان جروب — جدول الأعمال'
    ws.print_options.horizontalCentered=True
    out=BytesIO();wb.save(out);return out.getvalue()


def html(data, *, embed_assets=True):
    def asset(path, mime):
        if not embed_assets:
            return '/assets/' + path
        raw = logo() if mime == 'image/png' else (ROOT / 'assets' / path).read_bytes()
        return f'data:{mime};base64,' + base64.b64encode(raw).decode()

    font = asset('fonts/Dubai-Regular.ttf', 'font/ttf')
    bold = asset('fonts/Dubai-Bold.ttf', 'font/ttf')
    pic = asset('company-logo.png', 'image/png')
    columns=data['columns']
    # Extra-wide custom schemas continue on another horizontal panel, repeating identity.
    capacity=(340 if data['paper']=='A3' else 250) if data['orientation']=='landscape' else (240 if data['paper']=='A3' else 165)
    anchors=[c for c in columns if c['id'] in ('serial','description')]
    panels=[];current=[];weight=0
    for c in columns:
        if current and weight+c['width']>capacity:
            panels.append(current);current=list(anchors);weight=sum(a['width'] for a in current)
        if c not in current:current.append(c);weight+=c['width']
    if current:panels.append(current)
    sections=[]
    for index,cols in enumerate(panels):
        weights=sum(c['width'] for c in cols)
        header=f'<tr><td colspan="{len(cols)}" class="report-head"><div class="mast"><div>{escape(period(data))}</div><div class="print-date">تاريخ الطباعة<br><b>{escape(data["printed"])}</b></div><img src="{pic}" alt="كيان جروب"></div></td></tr>'
        header+='<tr>'+''.join(f'<th>{escape(c["label"])}</th>' for c in cols)+'</tr>'
        rows=[]
        for row in data['rows']:
            classes=('new ' if row['created_on']==data['today'] else '')+('done' if row['completed'] else '')
            rows.append(f'<tr class="{classes}">'+''.join('<td>'+escape(row['cells'].get(c['id'],''))+'</td>' for c in cols)+'</tr>')
        rows.extend('<tr class="blank-row" style="height:36px;background:white">'+''.join('<td style="height:36px;background:white"></td>' for c in cols)+'</tr>' for _ in range(data.get('blank_rows',0)))
        widths=''.join(f'<col style="width:{c["width"]/weights*100:.3f}%">' for c in cols)
        sections.append(f'<section><table><colgroup>{widths}</colgroup><thead>{header}</thead><tbody>{"".join(rows)}</tbody></table><footer>كيان جروب · {len(data["rows"])} عمل'+(f' · مجموعة أعمدة {index+1} / {len(panels)}' if len(panels)>1 else '')+'</footer></section>')
    content=f'''<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>جدول الأعمال — كيان</title><style>
    @font-face{{font-family:Dubai;src:url({font})}}@font-face{{font-family:Dubai;src:url({bold});font-weight:700}}
    @page{{size:{data['paper']} {data['orientation']};margin:10mm 7mm 12mm}}
    *{{box-sizing:border-box}}body{{margin:0;color:#111827;font:12px Dubai,Arial;background:white}}table{{width:100%;border-collapse:collapse;table-layout:fixed;direction:rtl}}thead{{display:table-header-group}}th,td{{border:1px solid #929292;padding:7px 6px;text-align:center;vertical-align:middle;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.5}}th{{background:#fa9d8f;font-weight:700;font-size:13px}}tbody tr:nth-child(even){{background:#f2f2f2}}tbody tr.new{{background:#e2f3df}}tr.done td{{text-decoration:line-through;color:#52525b}}tr{{break-inside:avoid}}.report-head{{border:0;padding:0 0 14px}}.mast{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:15px;align-items:center;text-align:right;font-size:17px;font-weight:bold;min-height:90px}}.mast img{{width:130px;height:85px;object-fit:contain;justify-self:end}}.print-date{{text-align:center;font-size:12px;font-weight:normal}}footer{{text-align:center;color:#777;padding:9px}}section+section{{break-before:page}}@media screen{{body{{padding:24px;max-width:1500px;margin:auto}}}}@media print{{*{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}}}
    </style><body>{''.join(sections)}</body></html>'''
    return content.encode('utf-8')


def _browserless_pdf(html_bytes, paper='A4', is_landscape=True):
    import json
    import os
    from urllib.request import Request, urlopen

    token = os.environ.get('BROWSERLESS_TOKEN', '').strip()
    base_url = os.environ.get('BROWSERLESS_URL', 'https://production-sfo.browserless.io/pdf').strip()
    if not token and 'token=' not in base_url:
        return None
    url = f'{base_url}?token={token}' if 'token=' not in base_url else base_url
    payload = {
        'html': html_bytes.decode('utf-8'),
        'options': {
            'format': paper,
            'landscape': is_landscape,
            'preferCSSPageSize': True,
            'printBackground': True,
            'displayHeaderFooter': True,
            'headerTemplate': '<span></span>',
            'footerTemplate': '<div style="width:100%;text-align:center;font-size:9px"><span class="pageNumber"></span> / <span class="totalPages"></span></div>',
        },
    }
    req = Request(url, data=json.dumps(payload).encode('utf-8'), headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=25) as resp:
        return resp.read()


def pdf_reportlab(data):
    import arabic_reshaper
    from bidi.algorithm import get_display
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A3, A4, landscape, portrait
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image as RLImage, LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    reshaper = arabic_reshaper.ArabicReshaper()

    @lru_cache(maxsize=2048)
    def ar(line):
        return get_display(reshaper.reshape(str(line)))

    def para(value, char_limit, style, strike=False):
        out_lines = []
        for raw in str(value or '').split('\n'):
            words = raw.split()
            if not words:
                out_lines.append('')
                continue
            cur = ''
            for word in words:
                if len(cur) + len(word) + 1 > char_limit and cur:
                    out_lines.append(cur)
                    cur = ''
                cur = (cur + ' ' + word).strip()
            if cur:
                out_lines.append(cur)
        if not out_lines:
            out_lines = ['']
        rendered = '<br/>'.join(
            (f'<strike>{escape(ar(ln))}</strike>' if strike and ln else escape(ar(ln)))
            for ln in out_lines
        )
        return Paragraph(rendered, style)

    fonts_dir = ROOT / 'assets' / 'fonts'
    if 'WorkDubai' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('WorkDubai', str(fonts_dir / 'Dubai-Regular.ttf')))
    if 'WorkDubaiBold' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('WorkDubaiBold', str(fonts_dir / 'Dubai-Bold.ttf')))

    base_size = A3 if data.get('paper') == 'A3' else A4
    pagesize = landscape(base_size) if data.get('orientation', 'landscape') == 'landscape' else portrait(base_size)
    page_w, _ = pagesize
    margin = 8 * mm
    avail_w = page_w - 2 * margin

    columns = data['columns']
    capacity = (340 if data.get('paper') == 'A3' else 250) if data.get('orientation', 'landscape') == 'landscape' else (240 if data.get('paper') == 'A3' else 165)
    anchors = [c for c in columns if c['id'] in ('serial', 'description')]
    panels, current, weight = [], [], 0
    for c in columns:
        if current and weight + c['width'] > capacity:
            panels.append(current)
            current = list(anchors)
            weight = sum(a['width'] for a in current)
        if c not in current:
            current.append(c)
            weight += c['width']
    if current:
        panels.append(current)

    th_style = ParagraphStyle('wth', fontName='WorkDubaiBold', fontSize=9.5, leading=13, alignment=TA_CENTER, textColor=colors.HexColor('#111827'))
    td_center = ParagraphStyle('wtdc', fontName='WorkDubai', fontSize=8.5, leading=12, alignment=TA_CENTER, textColor=colors.HexColor('#111827'))
    td_right = ParagraphStyle('wtdr', fontName='WorkDubai', fontSize=8.5, leading=12, alignment=TA_RIGHT, textColor=colors.HexColor('#111827'))
    td_done_c = ParagraphStyle('wtddc', fontName='WorkDubai', fontSize=8.5, leading=12, alignment=TA_CENTER, textColor=colors.HexColor('#52525b'))
    td_done_r = ParagraphStyle('wtddr', fontName='WorkDubai', fontSize=8.5, leading=12, alignment=TA_RIGHT, textColor=colors.HexColor('#52525b'))
    mast_title = ParagraphStyle('wmast', fontName='WorkDubaiBold', fontSize=12, leading=16, alignment=TA_RIGHT, textColor=colors.HexColor('#111827'))
    mast_date = ParagraphStyle('wdate', fontName='WorkDubai', fontSize=9, leading=13, alignment=TA_CENTER, textColor=colors.HexColor('#111827'))

    logo_bytes = logo()
    story = []
    for p_idx, cols in enumerate(panels):
        if p_idx > 0:
            story.append(PageBreak())
        rtl_cols = list(reversed(cols))
        weights = sum(c['width'] for c in rtl_cols) or 1
        col_widths = [max(26, avail_w * (c['width'] / weights)) for c in rtl_cols]

        logo_flow = ''
        if logo_bytes:
            ir = ImageReader(BytesIO(logo_bytes))
            iw, ih = ir.getSize()
            h = 44
            w = h * (iw / ih) if ih else 65
            logo_flow = RLImage(BytesIO(logo_bytes), width=min(w, 110), height=h)
        mast = Table(
            [[logo_flow, para(f"تاريخ الطباعة\n{data['printed']}", 25, mast_date), para(period(data), 55, mast_title)]],
            colWidths=[avail_w * 0.22, avail_w * 0.23, avail_w * 0.55],
        )
        mast.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(mast)
        story.append(Spacer(1, 6))

        table_rows = [[para(c['label'], max(6, int(cw / 5.2)), th_style) for c, cw in zip(rtl_cols, col_widths)]]
        row_styles = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#fa9d8f')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#929292')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]
        for r_idx, row in enumerate(data['rows'], start=1):
            is_new = row['created_on'] == data['today']
            is_done = row['completed']
            bg = colors.HexColor('#e2f3df') if is_new else (colors.HexColor('#f2f2f2') if r_idx % 2 == 0 else colors.white)
            row_styles.append(('BACKGROUND', (0, r_idx), (-1, r_idx), bg))
            cells_out = []
            for c, cw in zip(rtl_cols, col_widths):
                char_limit = max(6, int((cw - 8) / 4.4))
                is_right = c['id'] in ('description', 'notes')
                st = (td_done_r if is_right else td_done_c) if is_done else (td_right if is_right else td_center)
                cells_out.append(para(row['cells'].get(c['id'], ''), char_limit, st, strike=is_done))
            table_rows.append(cells_out)

        for _ in range(data.get('blank_rows', 0)):
            r_idx = len(table_rows)
            table_rows.append([Paragraph('', td_center) for _ in rtl_cols])
            row_styles.append(('BACKGROUND', (0, r_idx), (-1, r_idx), colors.white))

        tbl = LongTable(table_rows, colWidths=col_widths, repeatRows=1, splitInRow=1)
        tbl.setStyle(TableStyle(row_styles))
        story.append(tbl)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=pagesize,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=8 * mm,
        bottomMargin=11 * mm,
        title='جدول الأعمال — كيان',
    )

    def draw_page_num(canvas, _doc):
        canvas.saveState()
        canvas.setFont('WorkDubai', 8.5)
        canvas.setFillColor(colors.HexColor('#687d8c'))
        canvas.drawCentredString(page_w / 2, 5 * mm, f'{canvas.getPageNumber()}')
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_page_num, onLaterPages=draw_page_num)
    return buf.getvalue()


def pdf(data):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        remote = _browserless_pdf(html(data), data.get('paper', 'A4'), data.get('orientation', 'landscape') == 'landscape')
        if remote is not None:
            return remote
        return pdf_reportlab(data)
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        try:
            page=browser.new_page()
            page.set_content(html(data).decode('utf-8'),wait_until='load')
            page.evaluate('document.fonts.ready')
            return page.pdf(format=data['paper'],landscape=data['orientation']=='landscape',prefer_css_page_size=True,print_background=True,
                            display_header_footer=True,header_template='<span></span>',
                            footer_template='<div style="width:100%;text-align:center;font-size:9px"><span class="pageNumber"></span> / <span class="totalPages"></span></div>')
        finally:browser.close()
