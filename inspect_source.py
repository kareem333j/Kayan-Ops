from pathlib import Path
import importlib.util, json, zipfile, xml.etree.ElementTree as ET
print({x:bool(importlib.util.find_spec(x)) for x in ['openpyxl','flask','reportlab']})
p=next(Path('.').glob('*.xlsx'))
ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
with zipfile.ZipFile(p) as z:
    strings=[]
    if 'xl/sharedStrings.xml' in z.namelist():
        strings=[''.join(t.itertext()) for t in ET.fromstring(z.read('xl/sharedStrings.xml'))]
    print(z.read('xl/workbook.xml').decode())
    for name in z.namelist():
        if name.startswith('xl/worksheets/sheet') and name.endswith('.xml'):
            root=ET.fromstring(z.read(name))
            rows=[]
            for r in root.findall('.//s:sheetData/s:row',ns):
                cells=[]
                for c in r:
                    v=c.find('s:v',ns); f=c.find('s:f',ns)
                    val=v.text if v is not None else ''.join(c.find('s:is',ns).itertext()) if c.find('s:is',ns) is not None else ''
                    if c.get('t')=='s': val=strings[int(val)]
                    if val or f is not None: cells.append([c.get('r'),val,f.text if f is not None else None])
                if cells: rows.append(cells)
            Path('source-inspection.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
            print(name, 'rows',len(rows), 'merges',[x.get('ref') for x in root.findall('.//s:mergeCell',ns)])
            for r in rows: print(json.dumps(r,ensure_ascii=False))
