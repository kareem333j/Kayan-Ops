"""Read-only preview for the supplied A:R weekly template.

Never trusts cached aggregate formulas, modifies the source, or merges people
based on names. Other worksheet layouts are listed but deliberately not imported.
"""
from datetime import date, timedelta
from pathlib import Path, PurePosixPath
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from core.domain import week_start

NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
COLS = ('D', 'F', 'H', 'J', 'L', 'N', 'P')


def read_book(path):
    if Path(path).stat().st_size > 20 * 1024 * 1024:
        raise ValueError('الملف أكبر من الحد المسموح: 20 MB')
    with zipfile.ZipFile(path) as z:
        if sum(info.file_size for info in z.infolist()) > 100 * 1024 * 1024:
            raise ValueError('حجم الملف بعد فك الضغط أكبر من الحد المسموح')
        strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            strings = [''.join(t.text or '' for t in node.findall('.//s:t', NS))
                       for node in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        rels = {node.get('Id'): node.get('Target') for node in
                ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
        result = []
        for sheet in ET.fromstring(z.read('xl/workbook.xml')).findall('s:sheets/s:sheet', NS):
            target = rels[sheet.get(REL)]
            member = target.lstrip('/') if target.startswith('/') else str(PurePosixPath('xl') / target)
            if '..' in PurePosixPath(member).parts:
                raise ValueError('مسار ورقة غير مدعوم')
            root = ET.fromstring(z.read(member))
            cells = {}
            for cell in root.findall('.//s:sheetData/s:row/s:c', NS):
                v, f = cell.find('s:v', NS), cell.find('s:f', NS)
                value = v.text if v is not None else None
                if cell.get('t') == 's' and value is not None:
                    value = strings[int(value)]
                elif cell.get('t') == 'inlineStr':
                    value = ''.join(t.text or '' for t in cell.findall('.//s:t', NS))
                cells[cell.get('r')] = {'value': value, 'formula': f.text if f is not None else None}
            result.append({'name': sheet.get('name'), 'cells': cells,
                           'merges': [m.get('ref') for m in root.findall('.//s:mergeCell', NS)]})
        return result


def quantity(value, ref):
    if value is None or not str(value).strip():
        return None
    value = str(value).strip()
    if value.casefold() in ('zero', 'zeroo'):
        return 0
    if not re.fullmatch(r'\d+', value):
        raise ValueError(f'{ref}: عدد غير صالح: {value}')
    result = int(value)
    if result > 1000000:
        raise ValueError(f'{ref}: العدد أكبر من الحد المسموح')
    return result


def preview(path, sheet_name=None):
    sheets = read_book(path)
    candidates = [s for s in sheets if s['cells'].get('C2', {}).get('value') == 'مقاولين متعاقدين للاعمال']
    if sheet_name:
        candidates = [s for s in candidates if s['name'] == sheet_name]
    if len(candidates) != 1:
        raise ValueError('اختر ورقة واحدة بتنسيق قوة المقاولين A:R')
    sheet = candidates[0]
    cells = sheet['cells']
    get = lambda ref: cells.get(ref, {}).get('value')
    warnings = []
    anchors = []
    for offset, col in enumerate(COLS):
        match = re.search(r'(\d{4})\s*/+\s*(\d{1,2})\s*/+\s*(\d{1,2})', get(f'{col}2') or '')
        if match:
            d = date(*map(int, match.groups()))
            anchors.append(d - timedelta(days=offset))
        else:
            warnings.append(f'{col}2: التاريخ غير مكتمل؛ تم استنتاجه من بقية الأسبوع')
    if not anchors or len(set(anchors)) != 1 or week_start(anchors[0]) != anchors[0]:
        raise ValueError('تواريخ الأسبوع مفقودة أو متعارضة أو لا تبدأ يوم الجمعة')
    start = anchors[0]
    cutoff = None
    if (get('S1') or '').startswith('kayan:v1:') and (get('S2') or '').startswith('kayan:cutoff:'):
        cutoff = date.fromisoformat(get('S2').removeprefix('kayan:cutoff:'))
        if not start <= cutoff <= start+timedelta(days=6):
            raise ValueError('تاريخ نهاية التقرير خارج الأسبوع')
    # Fill only actual merges. Blank unmerged owner/site cells stay blank.
    merged = {}
    for span in sheet['merges']:
        m = re.fullmatch(r'([AB])(\d+):\1(\d+)', span)
        if m:
            col, first, last = m.group(1), int(m.group(2)), int(m.group(3))
            if last - first > 10000:
                raise ValueError('نطاق دمج أكبر من الحد المسموح')
            for r in range(first, last + 1):
                merged[f'{col}{r}'] = get(f'{col}{first}')
    row_numbers = sorted({int(re.search(r'\d+', ref)[0]) for ref in cells if re.fullmatch(r'C\d+', ref)})
    rows = []
    seen = set()
    for r in row_numbers:
        label = get(f'C{r}')
        if r < 4 or not label or str(label).strip() in ('الإجمالي', 'الاجمالي'):
            continue
        site = merged.get(f'B{r}', get(f'B{r}'))
        owner = merged.get(f'A{r}', get(f'A{r}'))
        if not site:
            raise ValueError(f'B{r}: اسم الموقع مفقود')
        key = (owner, site, str(label).strip())
        if key in seen:
            warnings.append(f'C{r}: صف متكرر يحتاج تعيينًا يدويًا قبل الاستيراد')
        seen.add(key)
        values = []
        for i, col in enumerate(COLS):
            if cells.get(f'{col}{r}', {}).get('formula'):
                raise ValueError(f'{col}{r}: خانة العدد تحتوي معادلة؛ يلزم مراجعتها')
            value = quantity(get(f'{col}{r}'), f'{col}{r}')
            # Future display zeros in our exports must not erase saved later days.
            if cutoff and start+timedelta(days=i)>cutoff and value == 0:
                value = None
            values.append(value)
        rows.append({'source_row': r, 'assignment_id': get(f'S{r}'), 'owner': owner.strip() if owner else None,
                     'site': site.strip(), 'label': str(label).strip(), 'values': values})
    if not rows:
        raise ValueError('لا توجد صفوف قوة قابلة للاستيراد')
    if cutoff and cutoff < start+timedelta(days=6):
        warnings.append('أصفار الأيام بعد تاريخ التقرير للعرض فقط؛ لا تستبدل بيانات تلك الأيام عند الاستيراد.')
    daily = [sum(row['values'][i] or 0 for row in rows) if any(row['values'][i] is not None for row in rows)
             else None for i in range(7)]
    end_row = max(row['source_row'] for row in rows) + 1
    differences = []
    for i, col in enumerate(COLS):
        cached = quantity(get(f'{col}{end_row}'), f'{col}{end_row}')
        if cached is not None and cached != (daily[i] or 0):
            differences.append({'cell': f'{col}{end_row}', 'source': cached, 'calculated': daily[i]})
    total = sum(v or 0 for v in daily)
    cached = quantity(get(f'R{end_row}'), f'R{end_row}')
    if cached is not None and cached != total:
        differences.append({'cell': f'R{end_row}', 'source': cached, 'calculated': total})
    metadata = get('S1') or ''
    return {'database_id': metadata.removeprefix('kayan:v1:') if metadata.startswith('kayan:v1:') else None,
            'sheet': sheet['name'], 'start': start.isoformat(),
            'end': (start + timedelta(days=6)).isoformat(), 'rows': rows,
            'daily': daily, 'weekly': total, 'differences': differences, 'warnings': warnings,
            'other_sheets': [s['name'] for s in sheets if s is not sheet]}


if __name__ == '__main__':
    import sys
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else next(Path('.').glob('*.xlsx'))
    result = preview(source)
    Path('docs/import-preview.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"{len(result['rows'])} rows; weekly total {result['weekly']}; {len(result['differences'])} differences")
