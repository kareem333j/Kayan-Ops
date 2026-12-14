"""Presentation layer for branded fleet maintenance reports."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from functools import lru_cache
import re
import unicodedata
from xml.sax.saxutils import escape

INK='243746'
MUTED='73808A'
ORANGE='EE7026'
PALE='F5F7F8'
LINE='DFE5E8'


def xlsx(data):
    from core.fleet_exports import period
    from core.exports import report_logo
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.drawing.image import Image
    from openpyxl.utils import get_column_letter as col
    import textwrap
    import zipfile
    import xml.etree.ElementTree as ET
    if not data['vehicles']:raise ValueError('أضف سيارة أولًا لتصدير التقرير')
    wb=Workbook();wb.remove(wb.active);caches={}
    def cell(ws,r,c,value,bold=False,size=11,color=INK,fill=None):
        x=ws.cell(r,c,value)
        if isinstance(value,str):
            x.data_type='s';x.number_format='@'
        x.font=Font(name='Dubai',size=size,bold=bold,color=color)
        x.alignment=Alignment(horizontal='right',vertical='center',wrap_text=True,readingOrder=2)
        if fill:x.fill=PatternFill('solid',fgColor=fill)
        return x
    def band(ws,r,a,b,value,**style):
        ws.merge_cells(start_row=r,start_column=a,end_row=r,end_column=b)
        for c in range(a,b+1):cell(ws,r,c,None,**style)
        return cell(ws,r,a,value,**style)
    def setup(name):
        ws=wb.create_sheet(name);ws.sheet_view.rightToLeft=True;ws.sheet_view.showGridLines=False;ws.sheet_view.zoomScale=85
        for c,width in enumerate([12,12,12,12,16,16,16,18],1):ws.column_dimensions[col(c)].width=width
        for r in range(1,6):ws.row_dimensions[r].height=24
        band(ws,1,1,6,'كيان جروب  /  إدارة السيارات',color=MUTED,size=10)
        band(ws,2,1,6,'تقرير صيانة السيارات',bold=True,size=23)
        ws.row_dimensions[2].height=42
        band(ws,3,1,6,'الصيانة الدورية والتشغيلية',size=12,color=MUTED)
        band(ws,4,1,8,period(data)+'  |  تاريخ الإصدار: '+date.today().isoformat(),size=10,color=MUTED)
        for c in range(1,9):ws.cell(4,c).border=Border(bottom=Side(style='medium',color=ORANGE))
        logo=report_logo()
        if logo:
            pic=Image(logo[0]);pic.width=132;pic.height=132/logo[1];ws.add_image(pic,'G1')
        ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.page_setup.orientation='landscape';ws.page_setup.paperSize=ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
        ws.page_margins.left=ws.page_margins.right=.3
        ws.oddFooter.right.text='كيان جروب | صيانة السيارات';ws.oddFooter.center.text='&P / &N'
        return ws
    def finish(ws,header):
        ws.freeze_panes=f'E{header+1}';ws.print_title_rows=f'1:{header}';ws.print_area=ws.dimensions
        ws.print_options.horizontalCentered=True
    def formula(ws,r,c,value,result):
        x=cell(ws,r,c,value,True,12,ORANGE,'FFF4EC');x.data_type='f';x.number_format='#,##0.00'
        key=f'xl/worksheets/sheet{wb.index(ws)+1}.xml'
        caches.setdefault(key,{})[x.coordinate]=str(result)
    summary=setup('ملخص السيارات')
    band(summary,6,1,8,'ملخص تكاليف الأسطول',bold=True,size=14);summary.row_dimensions[6].height=32
    labels=['اسم السيارة','رقم اللوحة','النوع / الموديل','السائق','عدد الصيانات','التكلفة (ج.م)']
    spans=[(1,2),(3,3),(4,4),(5,6),(7,7),(8,8)]
    for (a,b),label in zip(spans,labels):band(summary,7,a,b,label,bold=True,color='FFFFFF',fill=INK)
    summary.row_dimensions[7].height=34
    for r,v in enumerate(data['vehicles'],8):
        for (a,b),value in zip(spans,[v['name'],v['plate'],v['model'],v['driver'],len(v['records']),v['total_cents']/100]):
            band(summary,r,a,b,value,fill=PALE if r%2==0 else 'FFFFFF')
        summary.cell(r,8).number_format='#,##0.00'
        summary.row_dimensions[r].height=max(44,max(len(v[k])//12+1 for k in ('name','plate','model','driver'))*17)
    last=summary.max_row+1;band(summary,last,1,6,'إجمالي جميع السيارات',bold=True,fill='FFF4EC')
    formula(summary,last,7,f'=SUM(G8:G{last-1})',sum(len(v['records']) for v in data['vehicles']))
    summary.cell(last,7).number_format='0'
    formula(summary,last,8,f'=SUM(H8:H{last-1})',Decimal(data['total_cents'])/100)
    summary.row_dimensions[last].height=38;finish(summary,7)
    for index,v in enumerate(data['vehicles'],1):
        ws=setup(f'سيارة {index}')
        band(ws,6,1,4,'بيانات السيارة',bold=True,color=ORANGE,fill=PALE)
        band(ws,6,5,8,'بيانات السائق',bold=True,color=ORANGE,fill=PALE)
        for j,((label,key),(driver_label,driver_key)) in enumerate(zip(
            [('اسم السيارة','name'),('رقم اللوحة','plate'),('النوع / الموديل','model'),('','')],
            [('اسم السائق','driver'),('رقم التواصل','phone'),('الرقم القومي','national_id'),('انتهاء رخصة القيادة','license_expiry')])):
            r=7+j*2
            band(ws,r,1,4,label,size=9,color=MUTED,fill=PALE);band(ws,r,5,8,driver_label,size=9,color=MUTED,fill=PALE)
            band(ws,r+1,1,4,v.get(key,''),bold=True,size=12,fill=PALE);band(ws,r+1,5,8,v[driver_key],bold=True,size=12,fill=PALE)
            ws.row_dimensions[r].height=21;ws.row_dimensions[r+1].height=max(29,(len(v.get(key,''))//40+1)*18,(len(v[driver_key])//48+1)*18)
        ws.row_dimensions[15].height=12
        band(ws,16,1,4,f"عدد عمليات الصيانة: {len(v['records'])}",bold=True,fill='FFF4EC')
        band(ws,16,5,8,f"إجمالي الفترة: {Decimal(v['total_cents'])/100:,.2f} ج.م",bold=True,fill='FFF4EC');ws.row_dimensions[16].height=34
        band(ws,18,1,8,'سجل الصيانة  |  '+v['name']+'  •  '+v['plate'],bold=True,size=12);ws.row_dimensions[18].height=32
        spans=[(1,2),(3,4),(5,7),(8,8)]
        for (a,b),label in zip(spans,['التاريخ','نوع الصيانة','الأعمال والتغييرات والتركيبات','التكلفة (ج.م)']):
            band(ws,19,a,b,label,bold=True,color='FFFFFF',fill=INK)
        ws.row_dimensions[19].height=34;r=20
        for record in v['records']:
            lines=[line for paragraph in record['details'].split('\n') for line in (textwrap.wrap(paragraph,48) or [''])]
            for j in range(0,len(lines),12):
                chunk='\n'.join(lines[j:j+12])
                values=[record['day'] if j==0 else '',record['kind'] if j==0 else 'تابع',chunk,record['cost_cents']/100 if j==0 else None]
                for (a,b),value in zip(spans,values):
                    band(ws,r,a,b,value,fill=PALE if r%2==0 else 'FFFFFF')
                ws.cell(r,8).number_format='#,##0.00'
                ws.row_dimensions[r].height=max(44,(chunk.count('\n')+2)*18,(len(record['kind'])//20+1)*18);r+=1
        if not v['records']:
            band(ws,r,1,8,'لا توجد أعمال صيانة مسجلة خلال هذه الفترة.',color=MUTED,fill=PALE);ws.row_dimensions[r].height=45;r+=1
        band(ws,r,1,7,'إجمالي تكلفة الصيانة  •  جنيه مصري',bold=True,fill='FFF4EC')
        formula(ws,r,8,f'=SUM(H20:H{r-1})',Decimal(v['total_cents'])/100);ws.row_dimensions[r].height=38
        finish(ws,19)
        if v.get('lifetimes'):
            life=setup(f'عمر افتراضي {index}')
            band(life,6,1,8,'العمر الافتراضي ومواعيد الاستبدال | '+v['name']+' • '+v['plate'],bold=True,size=13)
            life.row_dimensions[6].height=42
            band(life,7,1,8,'الحالة حتى '+data.get('as_of',date.today().isoformat())+' • جميع البنود؛ مستقلة عن فترة الصيانة',color=MUTED,size=10)
            life.row_dimensions[7].height=28
            spans_life=[(1,2),(3,3),(4,4),(5,5),(6,8)]
            for (a,b),label in zip(spans_life,['البند','تاريخ التركيب','الاستبدال المتوقع','الحالة','ملاحظات']):
                band(life,8,a,b,label,bold=True,color='FFFFFF',fill=INK)
            life.row_dimensions[8].height=40
            row=9
            for item in v['lifetimes']:
                lines=[line for paragraph in item['notes'].split('\n') for line in (textwrap.wrap(paragraph,48) or [''])]
                for offset in range(0,len(lines),12):
                    note='\n'.join(lines[offset:offset+12])
                    values=[item['name'],item['installed_on'] or 'غير محدد',item['due_on'],item['status_label'],note or '—']
                    for (a,b),value in zip(spans_life,values):
                        band(life,row,a,b,value,fill=PALE if row%2 else 'FFFFFF')
                    life.cell(row,5).font=Font(name='Dubai',size=11,bold=True,color={'expired':'A83432','soon':'AD681E','valid':'2D6B50'}[item['status']])
                    life.row_dimensions[row].height=max(55,(note.count('\n')+2)*18,(len(item['name'])//20+1)*18)
                    row+=1
            finish(life,8)
    stream=BytesIO();wb.save(stream);out=BytesIO()
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    with zipfile.ZipFile(stream) as src,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            content=src.read(item.filename)
            if item.filename in caches:
                root=ET.fromstring(content)
                for node in root.iter(ns+'c'):
                    if node.get('r') in caches[item.filename]:
                        val=node.find(ns+'v')
                        if val is None:val=ET.SubElement(node,ns+'v')
                        val.text=caches[item.filename][node.get('r')]
                content=ET.tostring(root,encoding='utf-8',xml_declaration=True)
            dst.writestr(item,content)
    return out.getvalue()


def pdf(data):
    from core.fleet_exports import period, money
    from core.exports import report_logo
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, Table, TableStyle, PageBreak, KeepTogether
    from reportlab.lib.utils import ImageReader
    import arabic_reshaper
    from bidi.algorithm import get_display
    if not data['vehicles']:
        raise ValueError('أضف سيارة أولًا لتصدير التقرير')
    regular=next((p for p in [Path('C:/Windows/Fonts/DUBAI-REGULAR.TTF'),Path('C:/Windows/Fonts/tahoma.ttf'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                     Path(__file__).resolve().parent.parent / 'assets' / 'fonts' / 'Dubai-Regular.ttf'] if p.exists()),None)
    bold=next((p for p in [Path('C:/Windows/Fonts/DUBAI-BOLD.TTF'),Path('C:/Windows/Fonts/tahomabd.ttf'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
                     Path(__file__).resolve().parent.parent / 'assets' / 'fonts' / 'Dubai-Bold.ttf'] if p.exists()),regular)
    if regular is None:raise ValueError('خط عربي غير متاح لتصدير PDF')
    for name,path in [('FleetRegular',regular),('FleetBold',bold)]:
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,str(path)))
    @lru_cache(maxsize=8192)
    def ar(value):
        value=re.sub(r'\d{4}-\d{2}-\d{2}',lambda m:'\u202a'+m[0]+'\u202c',str(value))
        shaped=get_display(arabic_reshaper.reshape(value))
        # Dubai maps isolated letters at their ordinary Unicode code points,
        # while contextual forms have presentation-form code points.
        cmap=pdfmetrics.getFont('FleetRegular').face.charToGlyph
        return ''.join(ch if ord(ch) in cmap else unicodedata.normalize('NFKC',ch) for ch in shaped)
    def p(value,width=490,size=10.5,bold=False,color=INK,align=2):
        font='FleetBold' if bold else 'FleetRegular'
        lines=[]
        for block in str(value).split('\n'):
            line=''
            for word in block.split():
                candidate=(line+' '+word).strip()
                if pdfmetrics.stringWidth(ar(candidate),font,size)>width and line:
                    lines.append(line);line=''
                for ch in word:
                    if pdfmetrics.stringWidth(ar(line+ch),font,size)>width and line:
                        lines.append(line);line=''
                    line+=ch
                line+=' '
            lines.append(line.strip())
        return Paragraph('<br/>'.join(escape(ar(x)) for x in lines),ParagraphStyle('Fleet',fontName=font,fontSize=size,leading=size*1.65,alignment=align,textColor=colors.HexColor('#'+color)))
    w,h=A4; width=w-72
    out=BytesIO();doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=36,rightMargin=36,topMargin=126,bottomMargin=49)
    logo=report_logo(); artwork=ImageReader(logo[0]) if logo else None
    def page(c,d):
        c.setTitle('كيان | تقرير صيانة السيارات');c.setAuthor('Kayan Group')
        c.setFillColor(colors.HexColor('#'+ORANGE));c.rect(w-91,h-12,55,4,fill=1,stroke=0)
        if artwork:c.drawImage(artwork,36,h-90,width=112,height=112/logo[1],mask='auto')
        c.setFillColor(colors.HexColor('#'+MUTED));c.setFont('FleetRegular',9)
        c.drawRightString(w-36,h-37,ar('إدارة السيارات  /  التقارير التشغيلية'))
        c.setFillColor(colors.HexColor('#'+INK));c.setFont('FleetBold',20)
        c.drawRightString(w-36,h-67,ar('تقرير صيانة السيارات'))
        c.setFont('FleetRegular',9.5);c.setFillColor(colors.HexColor('#'+MUTED))
        c.drawRightString(w-36,h-89,ar('الصيانة الدورية والتشغيلية  •  '+period(data)))
        c.setStrokeColor(colors.HexColor('#'+LINE));c.line(36,h-106,w-36,h-106);c.line(36,37,w-36,37)
        c.setFont('FleetRegular',8);c.drawRightString(w-36,22,ar('كيان جروب  |  إدارة السيارات والصيانة'))
        c.drawString(36,22,f'{d.page:02d}');c.drawCentredString(w/2,22,ar('تاريخ الإصدار: '+date.today().isoformat()))
    def cards(v):
        # Two equal panels: vehicle information on the right; driver on the left.
        gap=14;cw=(width-gap)/2
        def card(title,fields):
            parts=[p(title,cw-28,11,True,ORANGE),Spacer(1,9)]
            for label,value in fields:
                parts += [p(label,cw-28,8.5,False,MUTED),p(value,cw-28,11,True),Spacer(1,7)]
            return parts
        left=card('بيانات السائق',[('اسم السائق',v['driver']),('رقم التواصل',v['phone']),('الرقم القومي',v['national_id']),('انتهاء رخصة القيادة',v['license_expiry'])])
        right=card('بيانات السيارة',[('اسم السيارة',v['name']),('رقم اللوحة',v['plate']),('النوع / الموديل',v['model'])])
        t=Table([[left,'',right]],colWidths=[cw,gap,cw])
        t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BACKGROUND',(0,0),(0,0),colors.HexColor('#'+PALE)),('BACKGROUND',(2,0),(2,0),colors.HexColor('#'+PALE)),('BOX',(0,0),(0,0),.5,colors.HexColor('#'+LINE)),('BOX',(2,0),(2,0),.5,colors.HexColor('#'+LINE)),('LEFTPADDING',(0,0),(-1,-1),14),('RIGHTPADDING',(0,0),(-1,-1),14),('TOPPADDING',(0,0),(-1,-1),12),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
        return t
    story=[]
    for i,v in enumerate(data['vehicles']):
        if i:story.append(PageBreak())
        story += [cards(v),Spacer(1,17)]
        kpi=Table([[p(money(v['total_cents'])+'  ج.م',240,15,True,INK),p(str(len(v['records']))+'  عملية صيانة',235,13,True)], [p('إجمالي تكلفة الفترة',240,8.5,False,MUTED),p('سجلات الفترة المختارة',235,8.5,False,MUTED)]],colWidths=[width/2]*2)
        kpi.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#FFF4EC')),('TOPPADDING',(0,0),(-1,0),10),('BOTTOMPADDING',(0,1),(-1,1),10),('LEFTPADDING',(0,0),(-1,-1),14),('RIGHTPADDING',(0,0),(-1,-1),14)]))
        story += [kpi,Spacer(1,18)]
        widths=[78,width-78-85-80,85,80]
        rows=[[p('سجل الصيانة  |  '+v['name']+'  •  '+v['plate'],width-20,10,True),'','',''],[p(label,widths[j]-18,9,True,'FFFFFF') for j,label in enumerate(['التكلفة (ج.م)','الأعمال والتغييرات والتركيبات','نوع الصيانة','التاريخ'])]]
        for r in v['records']:
            rows.append([p(money(r['cost_cents']),widths[0]-18,10,True),p(r['details'],widths[1]-18),p(r['kind'],widths[2]-18,9.5),p(r['day'],widths[3]-18,9)])
        if not v['records']:rows.append([p('—'),p('لا توجد أعمال صيانة مسجلة خلال هذه الفترة.'),p('—'),p('—')])
        table=LongTable(rows,colWidths=widths,repeatRows=2,splitInRow=1)
        table.setStyle(TableStyle([('SPAN',(0,0),(-1,0)),('BACKGROUND',(0,0),(-1,0),colors.white),('BACKGROUND',(0,1),(-1,1),colors.HexColor('#'+INK)),('ROWBACKGROUNDS',(0,2),(-1,-1),[colors.white,colors.HexColor('#'+PALE)]),('LINEBELOW',(0,1),(-1,1),2,colors.HexColor('#'+ORANGE)),('LINEBELOW',(0,2),(-1,-1),.4,colors.HexColor('#'+LINE)),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),9),('RIGHTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
        story.append(table)
        total=Table([[p(money(v['total_cents']),widths[0]-18,11,True,ORANGE),p('إجمالي تكلفة الصيانة  •  جنيه مصري',width-widths[0]-18,10,True)]],colWidths=[widths[0],width-widths[0]])
        total.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#FFF4EC')),('LEFTPADDING',(0,0),(-1,-1),9),('RIGHTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),11),('BOTTOMPADDING',(0,0),(-1,-1),11)]))
        story += [Spacer(1,7),total]
        if v.get('lifetimes'):
            story += [PageBreak(),p('العمر الافتراضي ومواعيد الاستبدال',width,17,True),Spacer(1,5),
                      p('جميع البنود • الحالة حتى '+data.get('as_of',date.today().isoformat())+' • مستقلة عن فترة الصيانة',width,9,False,MUTED),Spacer(1,15)]
            life_widths=[width-90-78-78-90,90,78,78,90]
            life_rows=[[p(v['name']+' • '+v['plate'],width-18,11,True),'','','',''],
                       [p(label,life_widths[j]-16,9,True,'FFFFFF') for j,label in enumerate(['ملاحظات','الحالة','الاستبدال المتوقع','تاريخ التركيب','البند'])]]
            for item in v['lifetimes']:
                values=[item['notes'] or '—',item['status_label'],item['due_on'],item['installed_on'] or 'غير محدد',item['name']]
                life_rows.append([p(value,life_widths[j]-16,9.5,j in (1,4),{'expired':'A83432','soon':'AD681E','valid':'2D6B50'}[item['status']] if j==1 else INK) for j,value in enumerate(values)])
            life_table=LongTable(life_rows,colWidths=life_widths,repeatRows=2,splitInRow=1)
            life_table.setStyle(TableStyle([('SPAN',(0,0),(-1,0)),('BACKGROUND',(0,1),(-1,1),colors.HexColor('#'+INK)),('ROWBACKGROUNDS',(0,2),(-1,-1),[colors.white,colors.HexColor('#'+PALE)]),('LINEBELOW',(0,1),(-1,1),2,colors.HexColor('#'+ORANGE)),('LINEBELOW',(0,2),(-1,-1),.4,colors.HexColor('#'+LINE)),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
            story += [life_table,Spacer(1,12),p('المواعيد مدخلة يدويًا. البنود القريبة تستحق خلال 30 يومًا؛ حدّث تواريخها بعد الاستبدال.',width,9,False,MUTED)]
    if len(data['vehicles'])>1:
        story += [Spacer(1,18),p('إجمالي جميع السيارات: '+money(data['total_cents'])+' ج.م',width,13,True)]
    doc.build(story,onFirstPage=page,onLaterPages=page)
    return out.getvalue()
