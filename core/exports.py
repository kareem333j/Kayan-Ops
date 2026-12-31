"""One report dataset, two local export formats."""
from collections import OrderedDict
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
import colorsys
import hashlib
import re

DAYS = ('الجمعة','السبت','الأحد','الإثنين','الثلاثاء','الأربعاء','الخميس')
TOTAL_FILL = 'FCE3A4'
TOTAL_EDGE = 'B78224'
GRID_COLOR = '8D9DAE'
LOGO_PATH = Path(__file__).resolve().parent.parent / 'assets' / 'company-logo.png'


def report_logo():
    """Trim transparent padding for placement; preserve the supplied artwork."""
    from PIL import Image
    if not LOGO_PATH.is_file():
        return None
    with Image.open(LOGO_PATH) as source:
        logo = source.convert('RGBA')
        bounds = logo.getchannel('A').getbbox()
        if not bounds:
            return None
        logo = logo.crop(bounds)
        logo.thumbnail((1200,1200),Image.Resampling.LANCZOS)
        stream = BytesIO()
        logo.save(stream,format='PNG')
        stream.seek(0)
        return stream, logo.width / logo.height


def owner_theme(owner):
    """Stable colors across formats, filters and weeks, without database writes."""
    key = re.sub(r'\s+', ' ', owner or '').strip()
    accents = {
        'شركه ميلي': '176B87', 'معمار المرشدي': '6D4AA0',
        'بالمير': '147568', 'دريم هيلز': 'A45819',
        'محطه المنيا (غاز مصر)': 'A33D60', '': '526579',
    }
    accent = accents.get(key)
    if accent is None:
        hue = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % 360
        accent = ''.join(f'{round(c*255):02X}' for c in colorsys.hls_to_rgb(hue/360, .32, .58))
    rgb = [int(accent[i:i+2],16) for i in (0,2,4)]
    def tint(amount):
        return ''.join(f'{round(c+(255-c)*amount):02X}' for c in rgb)
    return {'accent':accent, 'light':tint(.85), 'stripe':tint(.85), 'total':tint(.68)}


def prepare(snapshot, cutoff, site_id=None, owner_id=None):
    if cutoff not in snapshot['days']:
        raise ValueError('تاريخ التقرير خارج الأسبوع')
    limit = snapshot['days'].index(cutoff)
    sites = {s['id']: s for s in snapshot['sites']}
    groups = OrderedDict()
    for row in snapshot['rows']:
        if site_id and row['site_id'] != site_id:
            continue
        if owner_id and (sites[row['site_id']]['owner_id'] or 'none') != owner_id:
            continue
        row = {**row, 'values': [(0 if v is None else v) if i <= limit else None for i,v in enumerate(row['values'])]}
        groups.setdefault((row['site_id'],row['owner'],row['site']),[]).append(row)
    if not groups:
        raise ValueError('لا توجد صفوف لتصديرها')
    rows = [r for group in groups.values() for r in group]
    daily = [sum(r['values'][i] or 0 for r in rows) if any(r['values'][i] is not None for r in rows) else None for i in range(7)]
    return groups,daily


def xlsx(snapshot, cutoff, site_id=None, owner_id=None, period='weekly'):
    if period == 'daily':
        return daily_xlsx(snapshot,cutoff,site_id,owner_id)
    if period != 'weekly':
        raise ValueError('نوع التقرير غير مدعوم')
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter as letter
    groups,daily = prepare(snapshot,cutoff,site_id,owner_id)
    logo = report_logo()
    wb = Workbook()
    ws = wb.active
    ws.title = 'متابعه قوه المقاولين'
    ws.sheet_view.rightToLeft = True
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 85
    ws.freeze_panes = 'D4'
    if logo:
        ws.merge_cells('A1:B1')
        ws.merge_cells('C1:R1')
        from openpyxl.drawing.image import Image as ExcelImage
        from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor, AnchorMarker
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU
        picture = ExcelImage(logo[0])
        picture.width, picture.height = 142, 142/logo[1]
        picture.anchor = OneCellAnchor(_from=AnchorMarker(col=0,row=0,colOff=pixels_to_EMU(10),rowOff=pixels_to_EMU(6)),
            ext=XDRPositiveSize2D(pixels_to_EMU(picture.width),pixels_to_EMU(picture.height)))
        ws.add_image(picture)
    else:
        ws.merge_cells('A1:R1')
    ws['C1' if logo else 'A1'] = f"قوة المواقع والمعدات\nالأسبوع {snapshot['week']} إلى {snapshot['days'][-1]}    حتى {cutoff}"
    for col,label in [('A','الجهه المالكه للمشروع'),('B','المشروع'),('C','مقاولين متعاقدين للاعمال'),('R','الإجمالي الأسبوعي')]:
        ws.merge_cells(f'{col}2:{col}3')
        ws[f'{col}2'] = label
    for i,(day,name) in enumerate(zip(snapshot['days'],DAYS)):
        col = 4+i*2
        ws.merge_cells(start_row=2,start_column=col,end_row=2,end_column=col+1)
        ws.cell(2,col,name+'\n'+day.replace('-','/'))
        ws.cell(3,col,'العدد')
        ws.cell(3,col+1,'إجمالي الموقع')
    ws['S1'] = 'kayan:v1:'+snapshot['database_id']
    ws['S2'] = 'kayan:cutoff:'+cutoff
    ws.column_dimensions['S'].hidden = True
    for col,width in [('A',22),('B',30),('C',40)]:
        ws.column_dimensions[col].width = width
    for col in range(4,19):
        ws.column_dimensions[letter(col)].width = 9
    cached = {}
    sections = []
    current = 4
    for (_,owner,site),rows in groups.items():
        first,last = current,current+len(rows)-1
        sections.append((first,last,owner_theme(owner)))
        for offset,row in enumerate(rows):
            r = current+offset
            # Force user supplied labels to text, preventing formula injection.
            ws.cell(r,3,row['label']).data_type = 's'
            ws.cell(r,19,row['assignment_id']).data_type = 's'
            for i,value in enumerate(row['values']):
                ws.cell(r,4+i*2,0 if value is None else value)
        ws.cell(first,1,owner).data_type = 's'
        ws.cell(first,2,site).data_type = 's'
        for col in [1,2,5,7,9,11,13,15,17,18]:
            if last > first:
                ws.merge_cells(start_row=first,end_row=last,start_column=col,end_column=col)
        for i in range(7):
            c = letter(4+i*2)
            rng = f'{c}{first}:{c}{last}'
            ws.cell(first,5+i*2,f'=IF(COUNT({rng})=0,"",SUM({rng}))')
            vals = [r['values'][i] for r in rows if r['values'][i] is not None]
            cached[f'{letter(5+i*2)}{first}'] = sum(vals)
        refs = ','.join(f'{letter(c)}{first}' for c in range(5,18,2))
        ws.cell(first,18,f'=IF(COUNT({refs})=0,"",SUM({refs}))')
        vals = [v for r in rows for v in r['values'] if v is not None]
        cached[f'R{first}'] = sum(vals) if vals else None
        current = last+1
    ws.merge_cells(start_row=current,end_row=current,start_column=1,end_column=3)
    ws.cell(current,1,'الإجمالي')
    for i in range(7):
        c = 4+i*2
        source = f'{letter(c)}4:{letter(c)}{current-1}'
        ws.merge_cells(start_row=current,end_row=current,start_column=c,end_column=c+1)
        ws.cell(current,c,f'=IF(COUNT({source})=0,"",SUM({source}))')
        cached[f'{letter(c)}{current}'] = daily[i] or 0
    refs = ','.join(f'{letter(c)}{current}' for c in range(4,17,2))
    ws.cell(current,18,f'=IF(COUNT({refs})=0,"",SUM({refs}))')
    cached[f'R{current}'] = sum(v or 0 for v in daily) if any(v is not None for v in daily) else None
    thin = Side(style='thin',color=GRID_COLOR)
    for row in ws.iter_rows(min_row=1,max_row=current,max_col=18):
        for cell in row:
            head = cell.row <= 3 or cell.row == current
            cell.font = Font(name='Arial',size=11 if cell.row>1 else 15,bold=head,color='14293E')
            cell.fill = PatternFill('solid',fgColor='CDDFE9' if head else ('F0F6FA' if cell.row%2==0 else 'FFFFFF'))
            cell.alignment = Alignment(horizontal='center',vertical='center',wrap_text=True,readingOrder=2)
            cell.border = Border(left=thin,right=thin,top=thin,bottom=thin)
            if cell.column >= 4:
                cell.number_format = '#,##0'
    # Preserve A:R, merged groups and formulas for the existing import workflow.
    for first,last,theme in sections:
        for r in range(first,last+1):
            for col in range(1,19):
                cell = ws.cell(r,col)
                strong = col == 18
                subtotal = col in range(5,18,2)
                fill = TOTAL_FILL if strong or subtotal else theme['total'] if col in (1,2) else theme['light']
                cell.fill = PatternFill('solid',fgColor=fill)
                cell.font = Font(name='Arial',size=12 if strong or subtotal else 11,
                                 bold=strong or subtotal or col in (1,2),color='203648')
                cell.alignment = Alignment(horizontal='right' if col==3 else 'center',vertical='center',wrap_text=True,readingOrder=2)
                edge = Side(style='medium',color=theme['accent'])
                cell.border = Border(left=thin,right=thin,top=edge if r==first else thin,bottom=edge if r==last else thin)
    for cell in ws[current]:
        if cell.column <= 18:
            cell.fill = PatternFill('solid',fgColor='EAC46A')
            cell.font = Font(name='Arial',size=12,bold=True,color='203648')
            cell.border = Border(left=thin,right=thin,top=Side(style='medium',color=TOTAL_EDGE),bottom=Side(style='medium',color=TOTAL_EDGE))
    for r in range(4,current+1):
        label = str(ws.cell(r,3).value or '')
        ws.row_dimensions[r].height = max(28, 17*((len(label)+29)//30))
    ws.row_dimensions[current].height = 36
    for r,height in [(1,74 if logo else 60),(2,44),(3,30)]:
        ws.row_dimensions[r].height = height
    if logo:
        for row in ws.iter_rows(min_row=1,max_row=1,max_col=18):
            for cell in row:
                cell.fill = PatternFill('solid',fgColor='FFFFFF')
    ws.print_title_rows = '1:3'
    ws.print_area = f'A1:R{current}'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_properties.pageSetUpPr.autoPageBreaks = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = .25
    ws.page_margins.top = ws.page_margins.bottom = .4
    ws.page_margins.footer = .15
    ws.oddFooter.right.text = 'الأصفار بعد تاريخ التقرير للعرض فقط'
    ws.oddFooter.right.size = 8
    ws.oddFooter.center.text = 'Page &P / &N'
    stream = BytesIO()
    wb.save(stream)
    # Supply accurate cached formula values for viewers that do not recalculate.
    import zipfile
    import xml.etree.ElementTree as ET
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    output = BytesIO()
    with zipfile.ZipFile(stream) as source, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == 'xl/worksheets/sheet1.xml':
                root = ET.fromstring(content)
                for cell in root.iter(ns+'c'):
                    if cell.get('r') in cached:
                        value = cached[cell.get('r')]
                        node = cell.find(ns+'v')
                        if node is None:
                            node = ET.SubElement(cell, ns+'v')
                        if value is None:
                            cell.set('t','str')
                            node.text = None
                        else:
                            cell.attrib.pop('t',None)
                            node.text = str(value)
                content = ET.tostring(root,encoding='utf-8',xml_declaration=True)
            target.writestr(item,content)
    return output.getvalue()


def daily_xlsx(snapshot, day, site_id, owner_id=None):
    """Compact presentation report; weekly files retain the import template."""
    if not site_id:
        raise ValueError('اختر موقعًا للتقرير اليومي')
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.drawing.image import Image as ExcelImage
    from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor, AnchorMarker
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils.units import pixels_to_EMU
    groups,_ = prepare(snapshot,day,site_id,owner_id)
    (_,owner,site),rows = next(iter(groups.items()))
    index = snapshot['days'].index(day)
    theme = owner_theme(owner)
    wb = Workbook()
    ws = wb.active
    ws.title = 'قوة الموقع اليومية'
    ws.sheet_view.rightToLeft = True
    ws.sheet_view.showGridLines = False
    for col,width in [('A',8),('B',62),('C',24)]:
        ws.column_dimensions[col].width = width
    ws.merge_cells('A1:B1')
    ws['A1'] = 'قوة الموقع\nتقرير يومي'
    logo = report_logo()
    if logo:
        picture = ExcelImage(logo[0])
        picture.width,picture.height = 142,142/logo[1]
        picture.anchor = OneCellAnchor(_from=AnchorMarker(col=2,row=0,colOff=pixels_to_EMU(6),rowOff=pixels_to_EMU(6)),
            ext=XDRPositiveSize2D(pixels_to_EMU(picture.width),pixels_to_EMU(picture.height)))
        ws.add_image(picture)
    for row,text in [(2,f'{site} / {owner or "بدون جهة"}'),(3,f'{DAYS[index]}  {day}')]:
        ws.merge_cells(start_row=row,start_column=1,end_row=row,end_column=3)
        ws.cell(row,1,text).data_type = 's'
    ws.append(['م','الصف / المقاول / المعدة','العدد'])
    for serial,row in enumerate(rows,1):
        ws.append([serial,row['label'],row['values'][index] or 0])
        ws.cell(serial+4,2).data_type = 's'
    last = 5+len(rows)
    ws.merge_cells(start_row=last,start_column=1,end_row=last,end_column=2)
    ws.cell(last,1,'إجمالي الموقع لليوم')
    ws.cell(last,3,f'=SUM(C5:C{last-1})')
    edge = Side(style='thin',color=GRID_COLOR)
    for row in ws.iter_rows(min_row=1,max_row=last,max_col=3):
        for cell in row:
            fill = 'FFFFFF' if cell.row==1 else TOTAL_FILL if cell.row==last else theme['total'] if cell.row in (2,4) else theme['light']
            cell.fill = PatternFill('solid',fgColor=fill)
            cell.font = Font(name='Arial',size=16 if cell.row==1 else 12,bold=cell.row<=4 or cell.row==last,color='203648')
            cell.alignment = Alignment(horizontal='right' if cell.column==2 and 4<cell.row<last else 'center',vertical='center',wrap_text=True,readingOrder=2)
            cell.border = Border(left=edge,right=edge,top=edge,bottom=edge)
            if cell.column==3 and cell.row>=5:
                cell.number_format = '#,##0'
    for row in range(1,last+1):
        ws.row_dimensions[row].height = 30
    ws.row_dimensions[1].height = 74
    ws.row_dimensions[2].height = 44
    for row in range(5,last):
        ws.row_dimensions[row].height = max(30,18*((len(str(ws.cell(row,2).value))+44)//45))
    ws.freeze_panes = 'C5'
    ws.print_title_rows = '1:4'
    ws.print_area = f'A1:C{last}'
    ws.page_setup.orientation = 'portrait'
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = .3
    ws.oddFooter.center.text = 'Page &P / &N'
    ws.oddFooter.right.text = 'الخانات غير المدخلة تظهر صفرًا'
    stream = BytesIO()
    wb.save(stream)
    # Cache the SUM so previewers show the same total before Excel recalculates.
    import zipfile
    import xml.etree.ElementTree as ET
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    output = BytesIO()
    with zipfile.ZipFile(stream) as source, zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as dest:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename=='xl/worksheets/sheet1.xml':
                root = ET.fromstring(content)
                for cell in root.iter(ns+'c'):
                    if cell.get('r')==f'C{last}':
                        cell.find(ns+'v').text = str(sum(row['values'][index] or 0 for row in rows))
                content = ET.tostring(root,encoding='utf-8',xml_declaration=True)
            dest.writestr(item,content)
    return output.getvalue()


def _site_heading_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    name = 'KayanSiteBold'
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, str(LOGO_PATH.parent / 'fonts' / 'Dubai-Bold.ttf')))
    return name


def _pdf_arabic(value, font='KayanArabic'):
    import arabic_reshaper
    from bidi.algorithm import get_display
    from reportlab.pdfbase import pdfmetrics
    from unicodedata import normalize

    shaped = get_display(arabic_reshaper.reshape(str(value)))
    cmap = pdfmetrics.getFont(font).face.charToGlyph
    # Dubai stores isolated letters at their base Unicode code points.
    # Preserve contextual forms and every glyph already supported by Arial.
    return ''.join(ch if cmap.get(ord(ch)) else normalize('NFKC', ch)
                   for ch in shaped)


def pdf(snapshot, cutoff, site_id=None, owner_id=None, period='weekly'):
    if period not in ('daily','weekly'):
        raise ValueError('نوع التقرير غير مدعوم')
    is_daily = period == 'daily'
    if is_daily and not site_id:
        raise ValueError('اختر موقعًا للتقرير اليومي')
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate,LongTable,TableStyle,Paragraph,Spacer,KeepTogether
    from reportlab.lib.styles import ParagraphStyle
    groups,daily = prepare(snapshot,cutoff,site_id,owner_id)
    day_index = snapshot['days'].index(cutoff)
    report_total = (daily[day_index] or 0) if is_daily else sum(v or 0 for v in daily)
    logo = report_logo()
    if logo:
        from reportlab.lib.utils import ImageReader
        logo_image = ImageReader(logo[0])
    font = next((p for p in [Path('C:/Windows/Fonts/arial.ttf'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                     Path(__file__).resolve().parent.parent / 'assets' / 'fonts' / 'Dubai-Regular.ttf'] if p.exists()),None)
    if not font:
        raise ValueError('خط عربي غير متاح لتصدير PDF')
    if 'KayanArabic' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('KayanArabic',str(font)))
    ar = _pdf_arabic
    style = ParagraphStyle('Arabic',fontName='KayanArabic',fontSize=10,leading=15,alignment=2)
    def para(value,limit=34,color='203648'):
        lines,line = [],''
        for word in str(value).split():
            if len(line)+len(word)>limit and line:
                lines.append(line)
                line = ''
            line = (line+' '+word).strip()
        if line:
            lines.append(line)
        return Paragraph('<br/>'.join(escape(ar(line)) for line in lines),ParagraphStyle(
            'Cell', parent=style, textColor=colors.HexColor('#'+color),
            fontName=_site_heading_font() if color == 'FFFFFF' else style.fontName,
            fontSize=13 if color == 'FFFFFF' else 10, leading=18 if color == 'FFFFFF' else 15))
    stream = BytesIO()
    page_size = A4 if is_daily else landscape(A4)
    page_width,page_height = page_size
    right = page_width-24
    widths = [90,page_width-138] if is_daily else [62]+[62]*7+[297]
    doc = SimpleDocTemplate(stream,pagesize=page_size,rightMargin=24,leftMargin=24,topMargin=100,bottomMargin=38)
    header = [ar('العدد'),ar('الصف / المقاول / المعدة')] if is_daily else [ar('الأسبوع')]+[ar(DAYS[i])+'\n'+snapshot['days'][i][5:] for i in reversed(range(7))]+[ar('الصف / المقاول / المعدة')]
    story = []
    for (_,owner,site),group in groups.items():
        theme = owner_theme(owner)
        color = lambda key: colors.HexColor('#'+theme[key])
        rows = [[para((owner or 'بدون جهة')+' / '+site,65 if is_daily else 95,'FFFFFF')]+['']*(len(header)-1),header]
        commands = [('FONTNAME',(0,0),(-1,-1),'KayanArabic'),('FONTSIZE',(0,0),(-1,-1),10),
            ('LEADING',(0,0),(-1,-1),15),('ALIGN',(0,0),(-1,-1),'CENTER'),('VALIGN',(0,0),(-1,-1),'MIDDLE'),
            ('TEXTCOLOR',(0,0),(-1,-1),colors.HexColor('#203648')),
            ('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7),
            ('SPAN',(0,0),(-1,0)),('BACKGROUND',(0,0),(-1,0),color('accent')),
            ('BACKGROUND',(0,1),(-1,1),color('total')),
            ('LINEBELOW',(0,1),(-1,1),1,color('accent')),
            ('GRID',(0,1),(-1,-1),.6,colors.HexColor('#'+GRID_COLOR)),
            ('NOSPLIT',(0,0),(-1,2)),('BOX',(0,0),(-1,-1),.7,color('accent'))]
        for offset,row in enumerate(group):
            values = row['values']
            total = sum(v or 0 for v in values) if any(v is not None for v in values) else ''
            rows.append([values[day_index] or 0,para(row['label'],55)] if is_daily else [total]+[v if v is not None else 0 for v in reversed(values)]+[para(row['label'])])
            idx = len(rows)-1
            commands += [('BACKGROUND',(0,idx),(-1,idx),color('light'))]
            if not is_daily:
                commands.append(('BACKGROUND',(0,idx),(0,idx),colors.HexColor('#'+TOTAL_FILL)))
        totals = [sum(r['values'][i] or 0 for r in group) for i in range(7)]
        idx = len(rows)
        rows.append([totals[day_index],ar('إجمالي الموقع لليوم')] if is_daily else [sum(v or 0 for v in totals)]+list(reversed(totals))+[ar('إجمالي الموقع')])
        commands += [('BACKGROUND',(0,idx),(-1,idx),colors.HexColor('#'+TOTAL_FILL)),('TEXTCOLOR',(0,idx),(-1,idx),colors.HexColor('#203648')),
                     ('LINEABOVE',(0,idx),(-1,idx),1.2,colors.HexColor('#'+TOTAL_EDGE)),
                     ('NOSPLIT',(0,idx-1),(-1,idx)),('FONTSIZE',(0,idx),(-1,idx),11)]
        table = LongTable(rows,colWidths=widths,repeatRows=2,hAlign='CENTER')
        table.setStyle(TableStyle(commands))
        story += [table,Spacer(1,12)]
    # الترتيب المخصص لصفحة الملخص الأخيرة فقط
    SUMMARY_SITE_ORDER = [
        'زهره',
        'مشروع بلس اسكوير',
        'تريو',
        'ايليت',
        'أفنيو',
        'ريزيدانس',
        'مشروع نمق',
        'البراجيل',
        'محطه المنيا',
        'مشروع فيينا',
        'مشروح فيينا',
    ]

    def _find_site(name, available):
        """مطابقة دقيقة أولاً، ثم مطابقة موحدة للأحرف العربية، ثم جزئية."""
        if name in available:
            return name
        def _norm(s):
            t = re.sub(r'[\s\-_()]+', '', str(s or ''))
            t = re.sub(r'[أإآٱ]', 'ا', t)
            return t.replace('ة', 'ه').replace('ى', 'ي')
        norm_name = _norm(name)
        for key in available:
            if norm_name == _norm(key):
                return key
        for key in available:
            norm_key = _norm(key)
            if norm_name in norm_key or norm_key in norm_name:
                return key
        return None

    # حساب ديناميكي ذكي للحشو وحجم الخط ليناسب جدول الإجماليات صفحة واحدة مهما زاد عدد المواقع
    total_summary_rows = len(groups) + 1  # المواقع + الإجمالي العام
    if total_summary_rows <= 8:
        summary_pad, summary_font_sz, summary_leading = 10, 11.5, 15
    elif total_summary_rows <= 10:
        summary_pad, summary_font_sz, summary_leading = 9, 11, 14
    elif total_summary_rows <= 12:
        summary_pad, summary_font_sz, summary_leading = 7, 10.5, 13
    elif total_summary_rows <= 15:
        summary_pad, summary_font_sz, summary_leading = 5.5, 10, 12
    elif total_summary_rows <= 18:
        summary_pad, summary_font_sz, summary_leading = 4, 9.5, 11
    elif total_summary_rows <= 22:
        summary_pad, summary_font_sz, summary_leading = 3, 8.5, 10
    else:
        summary_pad, summary_font_sz, summary_leading = 2.5, 8, 9.5

    def summary_para(value, limit=38):
        lines, line = [], ''
        for word in str(value).split():
            if len(line) + len(word) > limit and line:
                lines.append(line)
                line = ''
            line = (line + ' ' + word).strip()
        if line:
            lines.append(line)
        p_style = ParagraphStyle(
            'SummaryCell',
            fontName='KayanArabic',
            fontSize=summary_font_sz,
            leading=summary_leading,
            alignment=2,
            textColor=colors.HexColor('#203648')
        )
        return Paragraph('<br/>'.join(escape(ar(l)) for l in lines), p_style)

    summary_data = {}
    for (_,owner,site),group in groups.items():
        totals = [sum(row['values'][i] or 0 for row in group) for i in range(7)]
        summary_data[site] = [sum(totals)]+list(reversed(totals))+[summary_para('إجمالي '+site)]

    summary_rows = []
    for name in SUMMARY_SITE_ORDER:
        matched = _find_site(name, summary_data)
        if matched:
            summary_rows.append(summary_data.pop(matched))
    # أي موقع جديد غير موجود في القائمة يُضاف تلقائياً في النهاية
    for row in summary_data.values():
        summary_rows.append(row)
    summary_rows.append([sum(v or 0 for v in daily)]+[v if v is not None else 0 for v in reversed(daily)]+[ar('الإجمالي العام')])

    num_sites = len(summary_rows) - 1
    summary_commands = [
        ('FONTNAME', (0, 0), (-1, -1), 'KayanArabic'),
        ('FONTSIZE', (0, 0), (-1, -1), summary_font_sz),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), summary_pad),
        ('BOTTOMPADDING', (0, 0), (-1, -1), summary_pad),
        ('GRID', (0, 0), (-1, -1), 0.6, colors.HexColor('#' + GRID_COLOR)),
    ]
    if num_sites > 0:
        summary_commands += [
            ('BACKGROUND', (0, 0), (-1, num_sites - 1), colors.HexColor('#' + TOTAL_FILL)),
            ('TEXTCOLOR', (0, 0), (-1, num_sites - 1), colors.HexColor('#203648')),
        ]
    summary_commands += [
        ('BACKGROUND', (0, num_sites), (-1, num_sites), colors.HexColor('#163B50')),
        ('TEXTCOLOR', (0, num_sites), (-1, num_sites), colors.white),
        ('FONTSIZE', (0, num_sites), (-1, num_sites), summary_font_sz + 1),
        ('LINEABOVE', (0, num_sites), (-1, num_sites), 1.5, colors.HexColor('#' + TOTAL_EDGE)),
    ]

    final = LongTable(summary_rows, colWidths=[62] + [62] * 7 + [297])
    final.setStyle(TableStyle(summary_commands))
    if not is_daily:
        if len(groups) > 1:
            from reportlab.platypus import PageBreak
            story.append(PageBreak())
        story.append(KeepTogether([final]))
    def page_header(c,document):
        c.setTitle('قوة المواقع والمعدات')
        if logo:
            c.drawImage(logo_image,24,page_height-86,width=124,height=124/logo[1],mask='auto')
        c.setFillColor(colors.HexColor('#163B50'))
        c.rect(0,page_height-8,page_width,8,fill=1,stroke=0)
        c.setFont('KayanArabic',17)
        c.setFillColor(colors.HexColor('#163B50'))
        c.drawRightString(right,page_height-34,ar('قوة الموقع - تقرير يومي' if is_daily else 'قوة المواقع والمعدات'))
        c.setFont('KayanArabic',10)
        c.drawRightString(right,page_height-56,ar(f"{DAYS[day_index]}  {cutoff}" if is_daily else f"الأسبوع {snapshot['week']} إلى {snapshot['days'][-1]} | البيانات حتى {cutoff}"))
        c.setFillColor(colors.HexColor('#526579'))
        c.drawRightString(right,page_height-76,ar(f"{sum(len(g) for g in groups.values())} صف    إجمالي اليوم: {report_total:,}" if is_daily else f"{len(groups)} مواقع    {sum(len(g) for g in groups.values())} صف    إجمالي الأعداد اليومية: {report_total:,}"))
        c.setStrokeColor(colors.HexColor('#CBD5E1'))
        c.line(24,32,right,32)
        c.drawString(26,18,str(document.page))
        c.drawRightString(right,18,ar('الخانات غير المدخلة تظهر صفرًا' if is_daily else 'الخانات غير المدخلة تظهر صفرًا | الأصفار بعد تاريخ التقرير للعرض فقط'))
    doc.build(story,onFirstPage=page_header,onLaterPages=page_header)
    return stream.getvalue()


# ─────────────────────────── Range helpers ──────────────────────────────────

def _range_groups(rng_snapshot):
    """Group range rows by (site_id, owner, site) in order of first appearance."""
    from collections import OrderedDict
    groups = OrderedDict()
    for row in rng_snapshot['rows']:
        key = (row['site_id'], row['owner'], row['site'])
        groups.setdefault(key, []).append(row)
    return groups


def _day_label(day_str):
    """Return short Arabic weekday + MM/DD from an ISO date string."""
    from datetime import date
    d = date.fromisoformat(day_str)
    # weekday(): Mon=0 … Sun=6; Fri=4 → index 0 in DAYS tuple
    idx = (d.weekday() - 4) % 7
    return DAYS[idx] + '\n' + day_str[5:].replace('-', '/')


# ─────────────────────────── Range XLSX ─────────────────────────────────────

def range_xlsx(rng_snapshot):
    """Multi-day range report — one table per site, one column per day, auto-fit."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter as letter

    days = rng_snapshot['days']
    n = len(days)
    groups = _range_groups(rng_snapshot)
    logo = report_logo()

    wb = Workbook()
    ws = wb.active
    ws.title = 'قوة المواقع'
    ws.sheet_view.rightToLeft = True
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 105 if n <= 9 else 90

    # ── Column widths ──────────────────────────────────────────────────────
    # Label column A = fixed 40, day columns shrink by count, total col last.
    DAY_MAX_WIDTH = 14 if n <= 9 else 11
    DAY_MIN_WIDTH = 5.5
    day_col_width = max(DAY_MIN_WIDTH, min(DAY_MAX_WIDTH, 200 / n))
    ws.column_dimensions['A'].width = 40
    for c in range(2, n + 2):
        ws.column_dimensions[letter(c)].width = day_col_width
    total_col = n + 2
    ws.column_dimensions[letter(total_col)].width = 14

    thin = Side(style='thin', color=GRID_COLOR)

    # ── Logo / Title row ───────────────────────────────────────────────────
    HEADER_ROWS = 2   # row 1 = title/logo, row 2 = day headers
    DATA_START   = HEADER_ROWS + 1

    total_cols = total_col
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    ws['A1'] = (f"قوة المواقع والمعدات\n"
                f"من {rng_snapshot['from_day']} إلى {rng_snapshot['to_day']}")
    ws.row_dimensions[1].height = 52 if logo else 44

    if logo:
        from openpyxl.drawing.image import Image as ExcelImage
        from openpyxl.drawing.spreadsheet_drawing import OneCellAnchor, AnchorMarker
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU
        picture = ExcelImage(logo[0])
        picture.width, picture.height = 100, 100 / logo[1]
        picture.anchor = OneCellAnchor(
            _from=AnchorMarker(col=0, row=0, colOff=pixels_to_EMU(6), rowOff=pixels_to_EMU(4)),
            ext=XDRPositiveSize2D(pixels_to_EMU(picture.width), pixels_to_EMU(picture.height)))
        ws.add_image(picture)

    # ── Day header row (row 2) ─────────────────────────────────────────────
    ws.cell(2, 1, 'المقاول / العامل / المعدة')
    for i, d in enumerate(days):
        ws.cell(2, 2 + i, _day_label(d))
    ws.cell(2, total_col, 'الإجمالي')
    ws.row_dimensions[2].height = 36

    # ── Style header rows ──────────────────────────────────────────────────
    for row_idx in (1, 2):
        for col_idx in range(1, total_cols + 1):
            cell = ws.cell(row_idx, col_idx)
            cell.font = Font(name='Arial', size=12 if row_idx == 2 else 15, bold=True, color='14293E')
            cell.fill = PatternFill('solid', fgColor='CDDFE9')
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True, readingOrder=2)
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws.freeze_panes = f'B{DATA_START}'

    # ── Site tables ────────────────────────────────────────────────────────
    current_row = DATA_START
    cached = {}

    for (_sid, owner, site), rows in groups.items():
        theme = owner_theme(owner)
        edge_top = Side(style='medium', color=theme['accent'])
        edge_bot = Side(style='medium', color=theme['accent'])

        # Site heading row
        ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=total_cols)
        heading_cell = ws.cell(current_row, 1, f'{site}  ·  {owner or "بدون جهة"}')
        heading_cell.font = Font(name='Arial', size=15, bold=True, color='FFFFFF')
        heading_cell.fill = PatternFill('solid', fgColor=theme['accent'])
        heading_cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True, readingOrder=2)
        heading_cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
        ws.row_dimensions[current_row].height = 28
        heading_row = current_row
        current_row += 1

        data_first = current_row
        # Data rows
        for row in rows:
            ws.cell(current_row, 1, row['label']).data_type = 's'
            for i, val in enumerate(row['values']):
                ws.cell(current_row, 2 + i, 0 if val is None else val)
            row_total = sum(v or 0 for v in row['values'])
            ws.cell(current_row, total_col, row_total)
            cached[f"{letter(total_col)}{current_row}"] = row_total
            ws.row_dimensions[current_row].height = max(30, 21 * ((len(row['label']) + 25) // 26))
            current_row += 1
        data_last = current_row - 1

        # Subtotal row
        ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row, end_column=1)
        ws.cell(current_row, 1, 'إجمالي الموقع')
        for i in range(n):
            col_let = letter(2 + i)
            site_vals = [r['values'][i] or 0 for r in rows]
            col_sum = sum(site_vals)
            ws.cell(current_row, 2 + i, col_sum)
            cached[f"{col_let}{current_row}"] = col_sum
        grand_site = sum(v or 0 for v in
                         [r['values'][i] for r in rows for i in range(n)])
        ws.cell(current_row, total_col, grand_site)
        cached[f"{letter(total_col)}{current_row}"] = grand_site
        ws.row_dimensions[current_row].height = 30
        subtotal_row = current_row
        current_row += 1

        # Style data + subtotal rows
        for r in range(data_first, subtotal_row + 1):
            is_sub = (r == subtotal_row)
            for col in range(1, total_cols + 1):
                cell = ws.cell(r, col)
                is_total_col = (col == total_col)
                if is_sub:
                    fgColor = TOTAL_FILL
                elif col == 1:
                    fgColor = theme['total']
                elif is_total_col:
                    fgColor = TOTAL_FILL
                else:
                    fgColor = theme['light'] if r % 2 == 0 else 'FFFFFF'
                cell.fill = PatternFill('solid', fgColor=fgColor)
                cell.font = Font(name='Arial', size=13 if n <= 9 else 11,
                                 bold=(is_sub or is_total_col or col == 1),
                                 color='203648')
                cell.alignment = Alignment(
                    horizontal='right' if col == 1 and not is_sub else 'center',
                    vertical='center', wrap_text=True, readingOrder=2)
                top_side = edge_top if r == data_first else thin
                bot_side = edge_bot if r == subtotal_row else thin
                cell.border = Border(left=thin, right=thin, top=top_side, bottom=bot_side)
                if col > 1:
                    cell.number_format = '#,##0'

    # ── Grand total row ────────────────────────────────────────────────────
    total_row = current_row
    ws.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=1)
    ws.cell(total_row, 1, 'الإجمالي العام')
    for i in range(n):
        col_let = letter(2 + i)
        day_total = sum(
            (r['values'][i] or 0)
            for rows_in_site in groups.values()
            for r in rows_in_site
        )
        ws.cell(total_row, 2 + i, day_total)
        cached[f"{col_let}{total_row}"] = day_total
    all_total = sum(
        v or 0
        for rows_in_site in groups.values()
        for r in rows_in_site
        for v in r['values']
    )
    ws.cell(total_row, total_col, all_total)
    cached[f"{letter(total_col)}{total_row}"] = all_total
    ws.row_dimensions[total_row].height = 36

    med = Side(style='medium', color=TOTAL_EDGE)
    for col in range(1, total_cols + 1):
        cell = ws.cell(total_row, col)
        cell.fill = PatternFill('solid', fgColor='EAC46A')
        cell.font = Font(name='Arial', size=12, bold=True, color='203648')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True, readingOrder=2)
        cell.border = Border(left=thin, right=thin, top=med, bottom=med)
        if col > 1:
            cell.number_format = '#,##0'

    # ── Print setup ────────────────────────────────────────────────────────
    ws.print_title_rows = '1:2'
    ws.print_area = f'A1:{letter(total_cols)}{total_row}'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.print_title_cols = "A:A"
    ws.page_setup.fitToWidth = (n + 23) // 24
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_properties.pageSetUpPr.autoPageBreaks = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = .2
    ws.page_margins.top = ws.page_margins.bottom = .35
    ws.oddFooter.center.text = 'Page &P / &N'
    ws.oddFooter.right.text = f"من {rng_snapshot['from_day']} إلى {rng_snapshot['to_day']}"
    ws.oddFooter.right.size = 8

    # ── Bake cached values ─────────────────────────────────────────────────
    stream = BytesIO()
    wb.save(stream)
    import zipfile
    import xml.etree.ElementTree as ET
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    output = BytesIO()
    with zipfile.ZipFile(stream) as src, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as tgt:
        for item in src.infolist():
            content = src.read(item.filename)
            if item.filename == 'xl/worksheets/sheet1.xml':
                root = ET.fromstring(content)
                for cell in root.iter(ns + 'c'):
                    if cell.get('r') in cached:
                        val = cached[cell.get('r')]
                        node = cell.find(ns + 'v')
                        if node is None:
                            node = ET.SubElement(cell, ns + 'v')
                        cell.attrib.pop('t', None)
                        node.text = str(val)
                content = ET.tostring(root, encoding='utf-8', xml_declaration=True)
            tgt.writestr(item, content)
    return output.getvalue()


# ─────────────────────────── Range PDF ──────────────────────────────────────

def range_report_pdf(snapshot, totals, period):
    if not totals:
        return range_pdf(snapshot)
    from datetime import date
    from .domain import week_days
    weekly = period == 'week'
    if weekly and snapshot['days'] != [d.isoformat() for d in week_days(date.fromisoformat(snapshot['from_day']))]:
        raise ValueError('الأسبوع يبدأ الجمعة وينتهي الخميس')
    return contractor_pdf(snapshot, weekly)


def contractor_summary(snapshot):
    """Sum each assignment separately, preserving site and row order."""
    sites = []
    for (_, owner, site), rows in _range_groups(snapshot).items():
        items = []
        for row in rows:
            total = sum(value or 0 for value in row['values'])
            if total:
                items.append((row['label'], total))
        if items:
            sites.append((' / '.join(filter(None, (owner, site))), items,
                          sum(total for _, total in items)))
    if not sites:
        raise ValueError('لا توجد أعداد مسجلة في الفترة المحددة')
    return sites


def contractor_pdf(snapshot, weekly=False):
    from datetime import date
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import Paragraph, Table, TableStyle

    sites = contractor_summary(snapshot)
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=A4)
    width, height = A4
    margin, bottom = 28, 38
    usable = width - 2 * margin
    navy, ink = '#183A52', '#141414'
    regular, bold = 'KayanDubai', _site_heading_font()
    if regular not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(regular, str(LOGO_PATH.parent / 'fonts' / 'Dubai-Regular.ttf')))

    def ar(text, font=bold):
        return _pdf_arabic(text, font)

    def cell(text, font=regular, size=15, color=ink, alignment=2):
        style = ParagraphStyle('cell', fontName=font, fontSize=size, leading=20,
                               textColor=HexColor(color), alignment=alignment)
        return Paragraph(escape(ar(text, font)), style)

    def make_table(name, items, total, summary=False):
        data = [[cell(name, bold, 17, '#FFFFFF', 1), '', '']]
        if not summary:
            data.append([ar('إجمالي الأسبوع' if weekly else 'إجمالي الفترة'),
                         ar('المقاول / البند'), ar('م')])
        first = len(data)
        for index, (label, value) in enumerate(items, 1):
            data.append([str(value), cell(label), str(index)])
        data.append([str(total), ar('الإجمالي العام' if summary else 'إجمالي الموقع'), ''])
        commands = [
            ('FONTNAME', (0, 0), (-1, -1), bold),
            ('FONTNAME', (2, first), (2, -2), regular),
            ('FONTSIZE', (0, 0), (-1, -1), 15),
            ('LEADING', (0, 0), (-1, -1), 20),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('ALIGN', (1, 1), (1, -1), 'RIGHT'),
            ('TEXTCOLOR', (0, 1), (-1, -1), HexColor(ink)),
            ('GRID', (0, 0), (-1, -1), .45, HexColor('#8094AB')),
            ('SPAN', (0, 0), (-1, 0)),
            ('BACKGROUND', (0, 0), (-1, 0), HexColor(navy)),
            ('ROWBACKGROUNDS', (0, first), (-1, -2), [HexColor('#FFFFFF'), HexColor('#F2F5F7')]),
            ('SPAN', (1, -1), (2, -1)),
            ('BACKGROUND', (0, -1), (-1, -1), HexColor('#E96619' if summary else '#FCE4A5')),
            ('NOSPLIT', (0, -2), (-1, -1)),
        ]
        if summary:
            commands.append(('TEXTCOLOR', (0, -1), (-1, -1), HexColor('#FFFFFF')))
        else:
            commands.append(('BACKGROUND', (0, 1), (-1, 1), HexColor('#D6E3EB')))
        return Table(data, colWidths=[124, usable - 171, 47], repeatRows=first,
                     style=TableStyle(commands))

    # Plan page breaks before drawing so the footer can include the page count.
    pages = [[]]
    top = height - 120
    full = height - 35 - bottom
    tables = [make_table(*site) for site in sites]
    tables.append(make_table('ملخص المواقع', [(name, total) for name, _, total in sites],
                             sum(total for _, _, total in sites), True))
    for index, table in enumerate(tables):
        _, size = table.wrapOn(canvas, usable, full)
        if index == len(sites) or (size > top - bottom and size <= full and pages[-1]):
            pages.append([])
            top = height - 35
        while table is not None:
            _, size = table.wrapOn(canvas, usable, full)
            if size <= top - bottom:
                pages[-1].append((table, top - size))
                top -= size + 12
                break
            parts = table.splitOn(canvas, usable, top - bottom)
            if parts:
                part, table = parts
                pages[-1].append((part, top - part.wrapOn(canvas, usable, full)[1]))
            elif not pages[-1]:
                raise ValueError('اسم البند أطول من مساحة صفحة الطباعة')
            pages.append([])
            top = height - 35

    title = 'إجمالي المقاولين الأسبوعي' if weekly else 'إجمالي المقاولين خلال الفترة'
    canvas.setTitle(title)
    logo = report_logo()
    start, end = (date.fromisoformat(snapshot[key]).strftime('%d-%m-%Y')
                  for key in ('from_day', 'to_day'))
    for number, page in enumerate(pages, 1):
        if number == 1:
            if logo:
                from reportlab.lib.utils import ImageReader
                canvas.drawImage(ImageReader(logo[0]), margin, height - 102,
                                 width=112, height=112 / logo[1], mask='auto')
            canvas.setFillColor(HexColor(navy))
            canvas.setFont(bold, 22)
            canvas.drawRightString(width - margin, height - 66, ar(title))
            canvas.setFont(regular, 14)
            period = 'الأسبوع' if weekly else 'الفترة'
            canvas.drawRightString(width - margin, height - 85,
                                   f"{end} {ar('إلى', regular)} {start} {ar(period + ' من', regular)}")
            canvas.setStrokeColor(HexColor(navy))
            canvas.setLineWidth(2)
            canvas.line(margin, height - 108, width - margin, height - 108)
        for table, y in page:
            table.drawOn(canvas, margin, y)
        canvas.setFont(bold, 8)
        canvas.drawCentredString(width / 2, 16, f'{number} / {len(pages)}')
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


def range_pdf(rng_snapshot):
    """Multi-day range PDF — one table per site, auto-scaled to A3 landscape."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A3, A4, landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, LongTable, TableStyle, Spacer, KeepTogether, PageBreak
    from reportlab.lib.styles import ParagraphStyle
    from xml.sax.saxutils import escape as xml_escape

    days = rng_snapshot['days']
    n    = len(days)
    groups = _range_groups(rng_snapshot)
    logo = report_logo()

    if logo:
        from reportlab.lib.utils import ImageReader
        logo_image = ImageReader(logo[0])

    font_path = next(
        (p for p in [Path('C:/Windows/Fonts/arial.ttf'),
                     Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                     Path(__file__).resolve().parent.parent / 'assets' / 'fonts' / 'Dubai-Regular.ttf'] if p.exists()), None)
    if not font_path:
        raise ValueError('خط عربي غير متاح لتصدير PDF')
    if 'KayanArabic' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('KayanArabic', str(font_path)))

    ar = _pdf_arabic

    # Balance panels so a long range never ends with a single compressed column.
    panels = (n + 15) // 16
    count = (n + panels - 1) // panels
    page_size = landscape(A4 if n <= 9 else A3)
    page_width, page_height = page_size
    margin = 24
    usable_width = page_width - 2 * margin - 12  # SimpleDocTemplate frame padding
    data_font_sz = 14 if count <= 7 else 12 if count <= 12 else 11
    hdr_font_sz = data_font_sz
    leading = data_font_sz + 5
    base_style = ParagraphStyle('ArabicBase', fontName='KayanArabic',
                                fontSize=data_font_sz, leading=leading, alignment=2)

    from reportlab.platypus import Paragraph

    def para(text, color='203648', limit=60):
        words, line, lines = str(text).split(), '', []
        for w in words:
            if len(line) + len(w) > limit and line:
                lines.append(line); line = ''
            line = (line + ' ' + w).strip()
        if line:
            lines.append(line)
        return Paragraph('<br/>'.join(xml_escape(ar(l)) for l in lines),
                         ParagraphStyle('Cell', parent=base_style,
                                        textColor=colors.HexColor('#' + color),
                                        fontName=_site_heading_font() if color == 'FFFFFF' else base_style.fontName,
                                        fontSize=data_font_sz + 2 if color == 'FFFFFF' else data_font_sz,
                                        leading=leading + 2 if color == 'FFFFFF' else leading))

    def _pdf_day_label(day_str):
        from datetime import date
        d = date.fromisoformat(day_str)
        idx = (d.weekday() - 4) % 7
        return ar(DAYS[idx]) + '\n' + day_str[5:].replace('-', '/')

    def append_panels(rows, commands, summary=False):
        # Keep the full-range total, RTL dates and site label on every panel.
        for panel in range(panels):
            start = panel * n // panels
            stop = (panel + 1) * n // panels
            width = stop - start
            total_w = 82
            label_w = usable_width * max(.30, .54 - .027 * width)
            day_w = (usable_width - label_w - total_w) / width
            subset = [[row[0], *row[1+n-stop:1+n-start], row[-1]] for row in rows]
            if panels > 1:
                subset[0 if summary else 1][0] = ar('إجمالي') + '\n' + ar('الفترة')
            table = LongTable(subset, colWidths=[total_w] + [day_w]*width + [label_w],
                              repeatRows=1 if summary else 2, hAlign='CENTER')
            table.setStyle(TableStyle(commands + [
                ('LEADING', (0, 0), (-1, -1), leading),
                ('LEFTPADDING', (0, 0), (-1, -1), 3),
                ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ]))
            if panel:
                story.append(PageBreak())
            story.append(KeepTogether([table]) if summary else table)
            story.append(Spacer(1, 10))

    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=page_size,
                            rightMargin=margin, leftMargin=margin,
                            topMargin=90, bottomMargin=36)

    story = []

    for (_sid, owner, site), rows in groups.items():
        theme = owner_theme(owner)
        color = lambda key: colors.HexColor('#' + theme[key])

        # Site header row
        site_header_text = para(f'{owner or "بدون جهة"}  ·  {site}', color='FFFFFF', limit=90)

        # RTL Day headers: [الإجمالي] + [reversed days...] + [الصف / المقاول / المعدة]
        day_headers = [ar('الإجمالي')] + \
                      [_pdf_day_label(d) for d in reversed(days)] + \
                      [ar('الصف / المقاول / المعدة')]

        table_rows = [
            [site_header_text] + [''] * (n + 1),
            day_headers,
        ]

        commands = [
            ('FONTNAME',    (0, 0), (-1, -1), 'KayanArabic'),
            ('FONTSIZE',    (0, 0), (-1, -1), data_font_sz),
            ('ALIGN',       (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN',      (0, 0), (-1, -1), 'MIDDLE'),
            ('TEXTCOLOR',   (0, 0), (-1, -1), colors.HexColor('#203648')),
            ('TOPPADDING',  (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('SPAN',        (0, 0), (-1, 0)),
            ('BACKGROUND',  (0, 0), (-1, 0), color('accent')),
            ('TEXTCOLOR',   (0, 0), (-1, 0), colors.white),
            ('FONTSIZE',    (0, 0), (-1, 0), 10),
            ('BACKGROUND',  (0, 1), (-1, 1), color('total')),
            ('FONTSIZE',    (0, 1), (-1, 1), hdr_font_sz),
            ('LINEBELOW',   (0, 1), (-1, 1), 0.8, color('accent')),
            ('GRID',        (0, 1), (-1, -1), 0.5, colors.HexColor('#' + GRID_COLOR)),
            ('NOSPLIT',     (0, 0), (-1, 2)),
            ('BOX',         (0, 0), (-1, -1), 0.8, color('accent')),
        ]

        for row in rows:
            vals = row['values']
            row_total = sum(v or 0 for v in vals)
            rev_data = [v if v is not None else 0 for v in reversed(vals)]
            table_rows.append([row_total] + rev_data + [para(row['label'], limit=32)])
            idx = len(table_rows) - 1
            commands.append(('BACKGROUND', (0, idx), (-1, idx), color('light')))
            commands.append(('BACKGROUND', (0, idx), (0, idx), colors.HexColor('#' + TOTAL_FILL)))

        # Subtotal row
        col_sums = [sum(r['values'][i] or 0 for r in rows) for i in range(n)]
        site_grand = sum(col_sums)
        table_rows.append([site_grand] + list(reversed(col_sums)) + [ar('إجمالي الموقع')])
        idx = len(table_rows) - 1
        commands += [
            ('BACKGROUND',  (0, idx), (-1, idx), colors.HexColor('#' + TOTAL_FILL)),
            ('TEXTCOLOR',   (0, idx), (-1, idx), colors.HexColor('#203648')),
            ('LINEABOVE',   (0, idx), (-1, idx), 1.0, colors.HexColor('#' + TOTAL_EDGE)),
            ('FONTSIZE',    (0, idx), (-1, idx), hdr_font_sz + 1),
            ('NOSPLIT',     (0, idx - 1), (-1, idx)),
        ]

        append_panels(table_rows, commands)

    # ── Summary table ──────────────────────────────────────────────────────
    SUMMARY_SITE_ORDER = [
        'زهره',
        'مشروع بلس اسكوير',
        'تريو',
        'ايليت',
        'أفنيو',
        'ريزيدانس',
        'مشروع نمق',
        'البراجيل',
        'محطه المنيا',
        'مشروع فيينا',
        'مشروح فيينا',
    ]
    def _find_site(name, available):
        if name in available:
            return name
        def _norm(s):
            t = re.sub(r'[\s\-_()]+', '', str(s or ''))
            t = re.sub(r'[أإآٱ]', 'ا', t)
            return t.replace('ة', 'ه').replace('ى', 'ي')
        norm_name = _norm(name)
        for key in available:
            if norm_name == _norm(key):
                return key
        for key in available:
            norm_key = _norm(key)
            if norm_name in norm_key or norm_key in norm_name:
                return key
        return None

    summary_map = {}
    for (_sid, owner, site), rows in groups.items():
        col_sums = [sum(r['values'][i] or 0 for r in rows) for i in range(n)]
        site_grand = sum(col_sums)
        summary_map[site] = [site_grand] + list(reversed(col_sums)) + [para(f'إجمالي {site}', limit=32)]

    summary_rows = []
    summary_header = [ar('الإجمالي')] + [_pdf_day_label(d) for d in reversed(days)] + [ar('الموقع')]
    summary_rows.append(summary_header)

    for name in SUMMARY_SITE_ORDER:
        matched = _find_site(name, summary_map)
        if matched:
            summary_rows.append(summary_map.pop(matched))
    for row in summary_map.values():
        summary_rows.append(row)

    # Grand total
    grand_sums = [
        sum(
            r['values'][i] or 0
            for rows_in_site in groups.values()
            for r in rows_in_site
        )
        for i in range(n)
    ]
    grand_total = sum(grand_sums)
    summary_rows.append([grand_total] + list(reversed(grand_sums)) + [ar('الإجمالي العام')])

    last_idx = len(summary_rows) - 1
    summary_commands = [
        ('FONTNAME',    (0, 0), (-1, -1), 'KayanArabic'),
        ('FONTSIZE',    (0, 0), (-1, -1), data_font_sz),
        ('ALIGN',       (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN',      (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING',  (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('GRID',        (0, 0), (-1, -1), 0.5, colors.HexColor('#' + GRID_COLOR)),
        ('BACKGROUND',  (0, 0), (-1, 0), colors.HexColor('#CDDFE9')),
        ('TEXTCOLOR',   (0, 0), (-1, 0), colors.HexColor('#14293E')),
        ('FONTSIZE',    (0, 0), (-1, 0), hdr_font_sz),
    ]
    if last_idx > 1:
        summary_commands += [
            ('BACKGROUND',  (0, 1), (-1, last_idx - 1), colors.HexColor('#' + TOTAL_FILL)),
            ('TEXTCOLOR',   (0, 1), (-1, last_idx - 1), colors.HexColor('#203648')),
        ]
    summary_commands += [
        ('BACKGROUND',  (0, last_idx), (-1, last_idx), colors.HexColor('#163B50')),
        ('TEXTCOLOR',   (0, last_idx), (-1, last_idx), colors.white),
        ('FONTSIZE',    (0, last_idx), (-1, last_idx), hdr_font_sz + 1),
        ('BOX',         (0, 0), (-1, -1), 1.0, colors.HexColor('#' + TOTAL_EDGE)),
    ]

    if len(groups) > 1 or panels > 1:
        story.append(PageBreak())
    append_panels(summary_rows, summary_commands, summary=True)

    # ── Page header callback ───────────────────────────────────────────────
    right = page_width - margin
    total_rows_count = sum(len(r) for r in groups.values())

    def page_header(c, document):
        c.setTitle('قوة المواقع والمعدات')
        if logo:
            c.drawImage(logo_image, margin, page_height - 76,
                        width=100, height=100 / logo[1], mask='auto')
        c.setFillColor(colors.HexColor('#163B50'))
        c.rect(0, page_height - 6, page_width, 6, fill=1, stroke=0)
        c.setFont('KayanArabic', 16)
        c.setFillColor(colors.HexColor('#163B50'))
        c.drawRightString(right, page_height - 28, ar('قوة المواقع والمعدات'))
        c.setFont('KayanArabic', 11)
        c.setFillColor(colors.HexColor('#526579'))
        c.drawRightString(right, page_height - 46,
                          ar(f"من {rng_snapshot['from_day']} إلى {rng_snapshot['to_day']}"
                             f"  ({n} يوم)"))
        c.drawRightString(right, page_height - 62,
                          ar(f"{len(groups)} مواقع  ·  {total_rows_count} صف"))
        c.setStrokeColor(colors.HexColor('#CBD5E1'))
        c.line(margin, 30, right, 30)
        c.setFont('KayanArabic', 8)
        c.setFillColor(colors.HexColor('#526579'))
        c.drawString(margin + 4, 18, str(document.page))
        c.drawRightString(right, 18, ar('الخانات غير المدخلة تظهر صفرًا'))

    doc.build(story, onFirstPage=page_header, onLaterPages=page_header)
    return stream.getvalue()
