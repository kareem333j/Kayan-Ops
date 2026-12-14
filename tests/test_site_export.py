from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode, unquote
import unittest
from openpyxl import load_workbook
from core.store import Store, fingerprint
from core.import_preview import preview
from core.exports import xlsx, pdf
from app import create_server


class SiteExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root/'sample.sqlite3')
        source = next(Path('.').glob('*.xlsx'))
        self.store.commit_import(self.store.import_plan(preview(source),fingerprint(source)))
        self.snap = self.store.snapshot('2026-08-10')
        self.site = self.snap['rows'][0]['site_id']
        self.rows = [r for r in self.snap['rows'] if r['site_id']==self.site]

    def tearDown(self):
        self.temp.cleanup()

    def test_daily_only_selected_site_and_day_with_logo_and_total(self):
        data = xlsx(self.snap,'2026-08-10',self.site,period='daily')
        ws = load_workbook(BytesIO(data),data_only=True).active
        self.assertEqual(ws.max_column,3)
        self.assertEqual(ws.max_row,len(self.rows)+5)
        self.assertEqual([ws.cell(i+5,2).value for i in range(len(self.rows))],[r['label'] for r in self.rows])
        self.assertEqual([ws.cell(i+5,3).value for i in range(len(self.rows))],[r['values'][3] or 0 for r in self.rows])
        self.assertEqual(ws.cell(ws.max_row,3).value,33)
        self.assertEqual(len(ws._images),1)
        formulas = load_workbook(BytesIO(data)).active
        self.assertEqual(formulas.cell(ws.max_row,3).value,'=SUM(C5:C14)')
        self.assertEqual(self.store.snapshot('2026-08-10')['revision'],self.snap['revision'])

    def test_weekly_site_roundtrip_keeps_other_sites_and_future(self):
        file = self.root/'site.xlsx'
        file.write_bytes(xlsx(self.snap,'2026-08-10',self.site))
        imported = preview(file)
        self.assertEqual(len(imported['rows']),len(self.rows))
        self.assertEqual({r['site'] for r in imported['rows']},{self.rows[0]['site']})
        self.assertEqual(imported['daily'],[0,29,34,33,None,None,None])
        self.store.commit_import(self.store.import_plan(imported,fingerprint(file)))
        after = self.store.snapshot('2026-08-13')
        self.assertEqual(len(after['rows']),77)
        for before,new in zip(self.snap['rows'],after['rows']):
            self.assertEqual(before['values'][4:],new['values'][4:])
            if before['site_id']!=self.site:
                self.assertEqual(before['values'],new['values'])

    def test_daily_pdf_and_no_owner_site(self):
        site = next(r['site_id'] for r in self.snap['rows'] if r['owner'] is None)
        result = pdf(self.snap,'2026-08-10',site,period='daily')
        self.assertTrue(result.startswith(b'%PDF-'))
        self.assertIn(b'/Subtype /Image',result)
        ws = load_workbook(BytesIO(xlsx(self.snap,'2026-08-10',site,period='daily')),data_only=True).active
        self.assertIn('بدون جهة',ws['A2'].value)

    def test_invalid_site_period_or_day_rejected(self):
        for exporter in (xlsx,pdf):
            for site,day,period in [(None,'2026-08-10','daily'),('missing','2026-08-10','daily'),(self.site,'2026-08-20','daily'),(self.site,'2026-08-10','invalid')]:
                with self.subTest(exporter=exporter.__name__,site=site,day=day,period=period):
                    with self.assertRaises(ValueError):
                        exporter(self.snap,day,site,period=period)

    def test_http_export_modes_and_arabic_download_filename(self):
        server = create_server(0,self.root/'http')
        worker = Thread(target=server.serve_forever,daemon=True)
        worker.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            snap = server.store.snapshot('2026-08-10')
            site = snap['rows'][0]['site_id']
            for period in ('daily','weekly'):
                for fmt in ('xlsx','pdf'):
                    with urlopen(base+'/api/export/'+fmt+'?'+urlencode({'day':'2026-08-10','site':site,'period':period})) as response:
                        data = response.read()
                        name = unquote(response.headers['Content-Disposition'].split("filename*=UTF-8''")[1])
                        self.assertIn(snap['rows'][0]['site'],name)
                        self.assertIn('يومي' if period=='daily' else 'أسبوعي',name)
                        self.assertTrue(data.startswith(b'PK' if fmt=='xlsx' else b'%PDF-'))
            with self.assertRaises(HTTPError) as error:
                urlopen(base+'/api/export/xlsx?day=2026-08-10&period=daily')
            self.assertEqual(error.exception.code,400)
            error.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_weekly_pdf_summary_table_multi_site_and_dynamic_scaling(self):
        import copy, re
        snap = copy.deepcopy(self.snap)
        # Add extra sites to simulate 12 sites total
        for i in range(4):
            sid = f'extra_test_site_{i}'
            snap['sites'].append({'id': sid, 'name': f'موقع اختباري {i}', 'owner_id': None})
            snap['rows'].append({
                'id': f'extra_row_{i}',
                'site_id': sid,
                'site': f'موقع اختباري {i}',
                'owner': 'بدون جهة',
                'label': f'بند {i}',
                'values': [10, 10, 10, 10, 10, None, None],
                'position': 1,
                'assignment_id': f'extra_asg_{i}',
                'party': None,
                'ended': None,
                'aliases': [],
            })
        result = pdf(snap, '2026-08-10', period='weekly')
        self.assertTrue(result.startswith(b'%PDF-'))
        pages = len(re.findall(rb'/Type\s*/Page\b', result))
        self.assertGreater(pages, 1)

