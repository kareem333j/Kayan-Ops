from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from core.store import Store, fingerprint
from core.import_preview import preview
from core.exports import xlsx, pdf, prepare


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root/'db.sqlite3')
        self.source = next(Path('.').glob('*.xlsx'))
        self.parsed = preview(self.source)
        self.store.commit_import(self.store.import_plan(self.parsed,fingerprint(self.source)))

    def tearDown(self):
        self.temp.cleanup()

    def test_durable_import_idempotency_and_totals(self):
        store = Store(self.root/'db.sqlite3')
        plan = store.import_plan(self.parsed,fingerprint(self.source))
        self.assertTrue(plan['already_imported'])
        store.commit_import(plan)
        snap = store.snapshot('2026-08-13')
        self.assertEqual(len(snap['rows']),77)
        self.assertEqual(prepare(snap,'2026-08-13')[1],[0,139,144,153,156,165,138])

    def test_save_atomic_conflict_and_invalid_values(self):
        snap = self.store.snapshot('2026-08-13')
        row = snap['rows'][0]
        self.store.save('2026-08-13',[{'id':row['id'],'value':19}],snap['revision'])
        with self.assertRaises(ValueError):
            self.store.save('2026-08-13',[{'id':row['id'],'value':20}],snap['revision'])
        snap = self.store.snapshot('2026-08-13')
        with self.assertRaises(ValueError):
            self.store.save('2026-08-13',[{'id':row['id'],'value':30},{'id':snap['rows'][1]['id'],'value':-3}],snap['revision'])
        self.assertEqual(self.store.snapshot('2026-08-13')['rows'][0]['values'][6],19)

    def test_add_monday_rollover_archive_and_alias(self):
        snap = self.store.snapshot('2026-08-10')
        self.store.manage({'kind':'party','name':'محمد أحمد','aliases':['أبو علي'],'revision':snap['revision']})
        snap = self.store.snapshot('2026-08-10')
        self.store.manage({'kind':'row','site_id':snap['sites'][0]['id'],'party_id':snap['parties'][0]['id'],'label':'محمد (نجارة)','day':'2026-08-10','revision':snap['revision']})
        snap = self.store.snapshot('2026-08-10')
        row = snap['rows'][-1]
        self.assertEqual(row['values'],[0,0,0,None,None,None,None])
        self.assertEqual(row['aliases'],['أبو علي'])
        nxt = self.store.snapshot('2026-08-14')
        self.assertEqual(len(nxt['rows']),78)
        self.assertTrue(all(all(v is None for v in r['values']) for r in nxt['rows']))
        self.store.manage({'kind':'archive','id':row['id'],'revision':nxt['revision']})
        self.assertEqual(len(self.store.snapshot('2026-08-14')['rows']),77)
        self.assertEqual(len(self.store.snapshot('2026-08-10')['rows']),78)

    def test_xlsx_cutoff_and_roundtrip(self):
        snap = self.store.snapshot('2026-08-10')
        path = self.root/'report.xlsx'
        path.write_bytes(xlsx(snap,'2026-08-10'))
        result = preview(path)
        self.assertEqual(result['database_id'],snap['database_id'])
        self.assertEqual(result['daily'],[0,139,144,153,None,None,None])
        self.assertEqual(result['rows'][0]['assignment_id'],snap['rows'][0]['assignment_id'])
        plan = self.store.import_plan(result,fingerprint(path))
        self.assertEqual(plan['additions'],0)
        # Exported default zeros become explicit values when imported again.
        self.assertEqual(plan['updates'],77)
        self.store.commit_import(plan)
        self.assertEqual(self.store.snapshot('2026-08-13')['rows'][0]['values'][6],16)

    def test_import_conflict_requires_review(self):
        changed = preview(self.source)
        changed['rows'][0]['values'][6] = 99
        plan = self.store.import_plan(changed,'changed-hash')
        self.assertEqual(len(plan['conflicts']),1)
        with self.assertRaises(ValueError):
            self.store.commit_import(plan)
        self.store.commit_import(plan,overwrite=True)
        self.assertEqual(self.store.snapshot('2026-08-13')['rows'][0]['values'][6],99)

    def test_backup_restore_preserves_original(self):
        backup = self.store.backup(self.root/'backups')
        snap = self.store.snapshot('2026-08-13')
        self.store.save('2026-08-13',[{'id':snap['rows'][0]['id'],'value':999}],snap['revision'])
        self.store.restore(backup,self.root/'backups')
        self.assertEqual(self.store.snapshot('2026-08-13')['rows'][0]['values'][6],16)
        self.assertEqual(len(list((self.root/'backups').glob('*.sqlite3'))),2)

    def test_pdf_is_real_pdf(self):
        data = pdf(self.store.snapshot('2026-08-13'),'2026-08-13')
        self.assertTrue(data.startswith(b'%PDF-'))
        self.assertGreater(len(data),10000)

    def test_default_zeros_export_without_changing_stored_blanks(self):
        from io import BytesIO
        from openpyxl import load_workbook
        snap = self.store.snapshot('2026-08-10')
        groups, daily = prepare(snap,'2026-08-10')
        self.assertEqual(daily,[0,139,144,153,None,None,None])
        for rows in groups.values():
            for row in rows:
                self.assertTrue(all(v is not None for v in row['values'][:4]))
                self.assertEqual(row['values'][4:],[None,None,None])
        workbook = load_workbook(BytesIO(xlsx(snap,'2026-08-10')),data_only=True)
        self.assertEqual(workbook.active['D4'].value,0)
        self.assertEqual(workbook.active['D4'].data_type,'n')
        self.assertEqual(workbook.active['L4'].value,0)
        self.assertIsNone(snap['rows'][0]['values'][0])
        self.assertIsNone(self.store.snapshot('2026-08-10')['rows'][0]['values'][0])

    def test_export_theme_stable_with_filters_and_numeric_totals(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from core.exports import owner_theme
        snap = self.store.snapshot('2026-08-13')
        full = load_workbook(BytesIO(xlsx(snap,'2026-08-13')),data_only=True).active
        site_id = snap['rows'][0]['site_id']
        selected = load_workbook(BytesIO(xlsx(snap,'2026-08-13',site_id)),data_only=True).active
        self.assertEqual(full['A4'].fill.fgColor.rgb,selected['A4'].fill.fgColor.rgb)
        self.assertEqual(full['C4'].fill.fgColor.rgb,full['C5'].fill.fgColor.rgb)
        self.assertEqual(full['C4'].fill.fgColor.rgb,full['C14'].fill.fgColor.rgb)
        self.assertNotEqual(full['C4'].fill.fgColor.rgb,full['C16'].fill.fgColor.rgb)
        self.assertEqual(full['E4'].fill.fgColor.rgb,full['E16'].fill.fgColor.rgb)
        self.assertNotEqual(full['E4'].fill.fgColor.rgb,full['D4'].fill.fgColor.rgb)
        self.assertEqual(full['C5'].border.bottom.style,'thin')
        self.assertEqual(full['D5'].border.left.style,'thin')
        self.assertEqual(full['R81'].value,895)
        self.assertFalse(full.sheet_view.showGridLines)
        self.assertTrue(full.sheet_view.rightToLeft)
        self.assertEqual(full.freeze_panes,'D4')
        owners = {r['owner'] for r in snap['rows']}
        self.assertEqual(len({owner_theme(o)['accent'] for o in owners}),len(owners))
        self.assertEqual(owner_theme('جهة جديدة'),owner_theme('جهة جديدة'))

    def test_export_future_display_zeros_do_not_erase_saved_future(self):
        from io import BytesIO
        from openpyxl import load_workbook
        snap = self.store.snapshot('2026-08-10')
        path = self.root/'styled.xlsx'
        path.write_bytes(xlsx(snap,'2026-08-10'))
        book = load_workbook(BytesIO(path.read_bytes()),data_only=True)
        for row in range(4,81):
            for col in (4,6,8,10,12,14,16):
                self.assertIsInstance(book.active.cell(row,col).value,int)
        parsed = preview(path)
        self.assertEqual(parsed['rows'][0]['values'][4:],[None,None,None])
        self.store.commit_import(self.store.import_plan(parsed,fingerprint(path)))
        after = self.store.snapshot('2026-08-13')
        for before_row,after_row in zip(snap['rows'],after['rows']):
            self.assertEqual(before_row['values'][4:],after_row['values'][4:])

    def test_restore_rejects_edits_from_page_open_before_restore(self):
        backup = self.store.backup(self.root/'backups')
        snap = self.store.snapshot('2026-08-13')
        row_id = snap['rows'][0]['id']
        self.store.save('2026-08-13',[{'id':row_id,'value':999}],snap['revision'])
        stale = self.store.snapshot('2026-08-13')
        self.store.restore(backup,self.root/'backups')
        with self.assertRaises(ValueError):
            self.store.save('2026-08-13',[{'id':row_id,'value':998}],stale['revision'])
        self.assertEqual(self.store.snapshot('2026-08-13')['rows'][0]['values'][6],16)

    def test_zero_is_recorded_data_and_cannot_be_deleted(self):
        snap = self.store.snapshot('2026-08-14')
        row = snap['rows'][0]
        self.store.save('2026-08-14',[{'id':row['id'],'value':0}],snap['revision'])
        snap = self.store.snapshot('2026-08-14')
        with self.assertRaises(ValueError):
            self.store.manage({'kind':'delete_row','id':row['id'],'revision':snap['revision']})
        self.assertEqual(self.store.snapshot('2026-08-14')['rows'][0]['values'][0],0)

    def test_empty_row_can_be_deleted_without_changing_history(self):
        before = self.store.snapshot('2026-08-13')
        snap = self.store.snapshot('2026-08-14')
        self.store.manage({'kind':'delete_row','id':snap['rows'][0]['id'],'revision':snap['revision']})
        self.assertEqual(len(self.store.snapshot('2026-08-14')['rows']),76)
        self.assertEqual([r['values'] for r in self.store.snapshot('2026-08-13')['rows']], [r['values'] for r in before['rows']])

    def test_site_and_organization_can_be_edited(self):
        snap = self.store.snapshot('2026-08-13')
        org = snap['organizations'][0]
        site = next(s for s in snap['sites'] if s['owner_id'] == org['id'])
        self.store.manage({'kind': 'organization_edit', 'id': org['id'], 'name': 'جهة معدلة', 'revision': snap['revision']})
        snap2 = self.store.snapshot('2026-08-13')
        self.assertEqual(next(o['name'] for o in snap2['organizations'] if o['id'] == org['id']), 'جهة معدلة')
        self.assertEqual(next(r['owner'] for r in snap2['rows'] if r['site_id'] == site['id']), 'جهة معدلة')
        self.store.manage({'kind': 'site_edit', 'id': site['id'], 'name': 'موقع معدل', 'owner_id': '', 'revision': snap2['revision']})
        snap3 = self.store.snapshot('2026-08-13')
        updated_site = next(s for s in snap3['sites'] if s['id'] == site['id'])
        self.assertEqual(updated_site['name'], 'موقع معدل')
        self.assertIsNone(updated_site['owner_id'])
        self.assertEqual(next(r['site'] for r in snap3['rows'] if r['site_id'] == site['id']), 'موقع معدل')
        self.assertIsNone(next(r['owner'] for r in snap3['rows'] if r['site_id'] == site['id']))

    def test_force_delete_row_removes_zero_and_future_weeks_preserving_nonzero_history(self):
        # Week 1 (2026-08-07..2026-08-13) has positive values on row 0.
        snap1 = self.store.snapshot('2026-08-13')
        target_aid = snap1['rows'][0]['assignment_id']
        # Week 2 (2026-08-14..2026-08-20): record 0
        snap2 = self.store.snapshot('2026-08-14')
        row_w2 = next(r for r in snap2['rows'] if r['assignment_id'] == target_aid)
        self.store.save('2026-08-14', [{'id': row_w2['id'], 'value': 0}], snap2['revision'])
        # Week 3 (2026-08-21..2026-08-27): record 0
        snap3 = self.store.snapshot('2026-08-21')
        row_w3 = next(r for r in snap3['rows'] if r['assignment_id'] == target_aid)
        self.store.save('2026-08-21', [{'id': row_w3['id'], 'value': 0}], snap3['revision'])
        snap2_latest = self.store.snapshot('2026-08-14')
        self.store.manage({'kind': 'delete_row', 'id': row_w2['id'], 'force': True, 'revision': snap2_latest['revision']})
        # Week 1 positive history is preserved
        self.assertTrue(any(r['assignment_id'] == target_aid for r in self.store.snapshot('2026-08-13')['rows']))
        # Week 2, Week 3, and newly opened Week 4 do not show the deleted row
        self.assertFalse(any(r['assignment_id'] == target_aid for r in self.store.snapshot('2026-08-14')['rows']))
        self.assertFalse(any(r['assignment_id'] == target_aid for r in self.store.snapshot('2026-08-21')['rows']))
        self.assertFalse(any(r['assignment_id'] == target_aid for r in self.store.snapshot('2026-08-28')['rows']))


if __name__ == '__main__':
    unittest.main()
