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


def xlsx(snapshot, cutoff, site_id=None, owner_id=None):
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


def pdf(snapshot, cutoff, site_id=None, owner_id=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate,LongTable,TableStyle,Paragraph,Spacer
    from reportlab.lib.styles import ParagraphStyle
    import arabic_reshaper
    from bidi.algorithm import get_display
    groups,daily = prepare(snapshot,cutoff,site_id,owner_id)
    logo = report_logo()
    if logo:
        from reportlab.lib.utils import ImageReader
        logo_image = ImageReader(logo[0])
    font = next((p for p in [Path('C:/Windows/Fonts/arial.ttf'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')] if p.exists()),None)
    if not font:
        raise ValueError('خط عربي غير متاح لتصدير PDF')
    if 'KayanArabic' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('KayanArabic',str(font)))
    def ar(value):
        return get_display(arabic_reshaper.reshape(str(value)))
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
        return Paragraph('<br/>'.join(escape(ar(line)) for line in lines),ParagraphStyle('Cell',parent=style,textColor=colors.HexColor('#'+color)))
    stream = BytesIO()
    doc = SimpleDocTemplate(stream,pagesize=landscape(A4),rightMargin=24,leftMargin=24,topMargin=100,bottomMargin=38)
    header = [ar('الأسبوع')]+[ar(DAYS[i])+'\n'+snapshot['days'][i][5:] for i in reversed(range(7))]+[ar('الصف / المقاول / المعدة')]
    story = []
    for (_,owner,site),group in groups.items():
        theme = owner_theme(owner)
        color = lambda key: colors.HexColor('#'+theme[key])
        rows = [[para((owner or 'بدون جهة')+' / '+site,95,'FFFFFF')]+['']*8,header]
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
            rows.append([total]+[v if v is not None else 0 for v in reversed(values)]+[para(row['label'])])
            idx = len(rows)-1
            commands += [('BACKGROUND',(0,idx),(-1,idx),color('light')),
                         ('BACKGROUND',(0,idx),(0,idx),colors.HexColor('#'+TOTAL_FILL))]
        totals = [sum(r['values'][i] or 0 for r in group) for i in range(7)]
        idx = len(rows)
        rows.append([sum(v or 0 for v in totals)]+list(reversed(totals))+[ar('إجمالي الموقع')])
        commands += [('BACKGROUND',(0,idx),(-1,idx),colors.HexColor('#'+TOTAL_FILL)),('TEXTCOLOR',(0,idx),(-1,idx),colors.HexColor('#203648')),
                     ('LINEABOVE',(0,idx),(-1,idx),1.2,colors.HexColor('#'+TOTAL_EDGE)),
                     ('NOSPLIT',(0,idx-1),(-1,idx)),('FONTSIZE',(0,idx),(-1,idx),11)]
        table = LongTable(rows,colWidths=[62]+[62]*7+[297],repeatRows=2,hAlign='CENTER')
        table.setStyle(TableStyle(commands))
        story += [table,Spacer(1,12)]
    final = LongTable([[sum(v or 0 for v in daily)]+[v if v is not None else 0 for v in reversed(daily)]+[ar('الإجمالي العام')]],colWidths=[62]+[62]*7+[297])
    final.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),'KayanArabic'),('FONTSIZE',(0,0),(-1,-1),12),
        ('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#163B50')),('TEXTCOLOR',(0,0),(-1,-1),colors.white),
        ('GRID',(0,0),(-1,-1),.6,colors.HexColor('#'+GRID_COLOR)),
        ('ALIGN',(0,0),(-1,-1),'CENTER'),('TOPPADDING',(0,0),(-1,-1),12),('BOTTOMPADDING',(0,0),(-1,-1),12)]))
    story.append(final)
    def page_header(c,document):
        c.setTitle('قوة المواقع والمعدات')
        if logo:
            c.drawImage(logo_image,24,509,width=124,height=124/logo[1],mask='auto')
        c.setFillColor(colors.HexColor('#163B50'))
        c.rect(0,landscape(A4)[1]-8,landscape(A4)[0],8,fill=1,stroke=0)
        c.setFont('KayanArabic',17)
        c.setFillColor(colors.HexColor('#163B50'))
        c.drawRightString(817,561,ar('قوة المواقع والمعدات'))
        c.setFont('KayanArabic',10)
        c.drawRightString(817,539,ar(f"الأسبوع {snapshot['week']} إلى {snapshot['days'][-1]} | البيانات حتى {cutoff}"))
        c.setFillColor(colors.HexColor('#526579'))
        c.drawRightString(817,519,ar(f"{len(groups)} مواقع    {sum(len(g) for g in groups.values())} صف    إجمالي الأعداد اليومية: {sum(v or 0 for v in daily):,}"))
        c.setStrokeColor(colors.HexColor('#CBD5E1'))
        c.line(24,32,817,32)
        c.drawString(26,18,str(document.page))
        c.drawRightString(817,18,ar('الخانات غير المدخلة تظهر صفرًا | الأصفار بعد تاريخ التقرير للعرض فقط'))
    doc.build(story,onFirstPage=page_header,onLaterPages=page_header)
    return stream.getvalue()
