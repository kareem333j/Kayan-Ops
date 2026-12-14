from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO
import unittest
from core.store import Store, fingerprint
from core.import_preview import preview
from core.exports import xlsx
from openpyxl import load_workbook

class RowOrderTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.store=Store(Path(self.temp.name)/'test.sqlite3')
        source=next(Path('.').glob('*.xlsx'))
        self.store.commit_import(self.store.import_plan(preview(source),fingerprint(source)))
        self.day='2026-08-13'
        self.snap=self.store.snapshot(self.day)
        self.site=self.snap['rows'][0]['site_id']
        self.ids=[r['id'] for r in self.snap['rows'] if r['site_id']==self.site]
    def tearDown(self): self.temp.cleanup()
    def test_order_persists_exports_preserves_entries_and_other_sites(self):
        before={r['id']:r['values'] for r in self.snap['rows']}
        ids=list(reversed(self.ids))
        result=self.store.reorder_rows(self.day,self.site,ids,self.snap['revision'])
        new=Store(self.store.path).snapshot(self.day)
        self.assertEqual(result['revision'],new['revision'])
        self.assertEqual([r['id'] for r in new['rows'] if r['site_id']==self.site],ids)
        self.assertEqual({r['id']:r['values'] for r in new['rows']},before)
        self.assertEqual([r['id'] for r in new['rows'] if r['site_id']!=self.site],[r['id'] for r in self.snap['rows'] if r['site_id']!=self.site])
        labels=[r['label'] for r in new['rows'] if r['site_id']==self.site]
        ws=load_workbook(BytesIO(xlsx(new,self.day,self.site,period='daily'))).active
        self.assertEqual([ws.cell(i+5,2).value for i in range(len(ids))],labels)
        out=Path(self.temp.name)/'out.xlsx';out.write_bytes(xlsx(new,self.day,self.site))
        self.assertEqual([r['label'] for r in preview(out)['rows']],labels)
    def test_future_and_past_and_duplicate_positions(self):
        past=self.store.snapshot('2026-07-30')
        future=self.store.snapshot('2026-08-20')
        self.store.save('2026-08-20',[{'id':future['rows'][0]['id'],'value':57}],future['revision'])
        snap=self.store.snapshot(self.day)
        with self.store.connect() as db: db.execute('UPDATE week_rows SET position=0 WHERE week=?',(snap['week'],))
        ids=[r['id'] for r in self.store.snapshot(self.day)['rows'] if r['site_id']==self.site][::-1]
        self.store.reorder_rows(self.day,self.site,ids,snap['revision'])
        expected=[r['assignment_id'] for r in self.store.snapshot(self.day)['rows'] if r['site_id']==self.site]
        for day in ('2026-08-20','2026-08-27'):
            self.assertEqual([r['assignment_id'] for r in self.store.snapshot(day)['rows'] if r['site_id']==self.site],expected)
        self.assertEqual(self.store.snapshot('2026-07-30')['rows'],past['rows'])
        self.assertEqual(next(r for r in self.store.snapshot('2026-08-20')['rows'] if r['id']==future['rows'][0]['id'])['values'][6],57)
    def test_rejects_stale_duplicate_missing_and_foreign_rows_atomically(self):
        foreign=next(r['id'] for r in self.snap['rows'] if r['site_id']!=self.site)
        for ids,revision in [(self.ids,self.snap['revision']-1),(self.ids,None),(self.ids[:-1],self.snap['revision']),([self.ids[0]]*len(self.ids),self.snap['revision']),([foreign]+self.ids[1:],self.snap['revision'])]:
            with self.assertRaises(ValueError):self.store.reorder_rows(self.day,self.site,ids,revision)
            self.assertEqual(self.store.snapshot(self.day),self.snap)

if __name__=='__main__':unittest.main()
