import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook
from core.store import Store
from core import work_register as works, work_exports


class WorkRegisterTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'test.sqlite3')

    def mutate(self,**payload):
        return works.mutate(self.store,dict(revision=works.snapshot(self.store)['revision'],**payload))

    def add(self,**cells):
        return self.mutate(action='save',cells={'description':'عمل للاختبار','status':'لم يبدأ',**cells})

    def report(self,ids,**options):
        snap=works.snapshot(self.store)
        return works.report(self.store,dict(revision=snap['revision'],ids=ids,columns=[c['id'] for c in snap['columns']],**options))

    def test_dynamic_fields_options_completion_and_stale_edits(self):
        key=self.mutate(action='column',label='الأولوية',kind='select',options=['عاجل'])
        ident=self.add(**{key:'متوسط','site':'موقع جديد'})
        snap=works.snapshot(self.store)
        self.assertEqual(snap['rows'][0]['cells'][key],'متوسط')
        self.assertIn('متوسط',[o['value'] for c in snap['columns'] if c['id']==key for o in c['options']])
        self.mutate(action='option',column='status',value='تم الاعتماد',completed=True)
        self.mutate(action='bulk_status',ids=[ident],status='تم الاعتماد')
        self.assertTrue(works.snapshot(self.store)['rows'][0]['completed'])
        with self.assertRaises(ValueError):works.mutate(self.store,dict(action='save',id=ident,cells={'description':'lost'},revision=snap['revision']))
        with self.assertRaises(ValueError):self.report([ident],unfinished=True)
        self.mutate(action='archive',ids=[ident]);self.assertTrue(works.snapshot(self.store)['rows'][0]['archived'])
        self.mutate(action='restore',ids=[ident]);self.assertFalse(works.snapshot(self.store)['rows'][0]['archived'])

    def test_import_exactly_once_and_roundtrip_backup(self):
        self.mutate(action='import_reference')
        snap=works.snapshot(self.store)
        self.assertEqual(len(snap['rows']),188)
        self.assertFalse(any(r['completed'] for r in snap['rows']))
        with self.assertRaises(ValueError):self.mutate(action='import_reference')
        backup=self.store.backup(Path(self.temp.name)/'backups')
        ident=self.add(description='بعد النسخة')
        self.store.restore(backup,Path(self.temp.name)/'restores')
        self.assertEqual(len(works.snapshot(self.store)['rows']),188)
        self.assertNotIn(ident,[r['id'] for r in works.snapshot(self.store)['rows']])

    def test_exports_preserve_selection_order_new_color_and_safe_text(self):
        a=self.add(description='=HYPERLINK("http://example.com")',site='ألف')
        b=self.add(description='<script>alert(1)</script>',site='باء',status='مكتمل')
        c=self.add(description='مستبعد')
        report=self.report([b,a],**{'from':'2026-10-17','to':'2026-10-22','printed':'2025-01-01'})
        wb=load_workbook(BytesIO(work_exports.xlsx(report)))
        ws=wb.active
        self.assertEqual(ws['D5'].value,'<script>alert(1)</script>')
        self.assertEqual(ws['D6'].data_type,'s')
        self.assertTrue(ws['D5'].font.strike)
        self.assertEqual(ws['D6'].fill.fgColor.rgb,'00E2F3DF')
        self.assertEqual(ws.auto_filter.ref,'A4:H6')
        self.assertEqual(ws.page_setup.orientation,'landscape')
        self.assertEqual(len(ws.data_validations.dataValidation),2)
        self.assertEqual(len(ws._images),1)
        self.assertIn('2025-01-01',ws['A2'].value)
        self.assertIn('2026-10-17',ws['A1'].value)
        html=work_exports.html(report).decode()
        self.assertNotIn('<script>alert',html);self.assertIn('&lt;script&gt;',html)
        self.assertNotIn('مستبعد',html)
        self.assertEqual([r['id'] for r in self.report([b,a],unfinished=True)['rows']],[a])

    def test_atomic_bulk_reorder_and_validations(self):
        a=self.add(description='أ');b=self.add(description='ب')
        self.mutate(action='reorder',ids=[b,a])
        self.assertEqual([r['id'] for r in works.snapshot(self.store)['rows']],[b,a])
        with self.assertRaises(ValueError):self.mutate(action='bulk_status',ids=[a,'missing'],status='مكتمل')
        self.assertFalse(any(r['completed'] for r in works.snapshot(self.store)['rows']))
        with self.assertRaises(ValueError):self.report([a,a])
        with self.assertRaises(ValueError):self.report([a],**{'from':'2026-11-01','to':'2026-10-01'})
        with self.assertRaises(ValueError):self.add(description='')
        with self.assertRaises(ValueError):self.add(description='x\x01')

    def test_serial_per_site_manual_override_archive_and_edit_preservation(self):
        a=self.add(site='أ');b=self.add(site='أ');self.add(site='ب')
        self.add(site='أ',serial='١٢')
        c=self.add(site='أ',serial='نص يدوي')
        self.mutate(action='archive',ids=[a,b,c])
        self.add(site='أ')
        self.mutate(action='save',cells={'description':'تلقائي','site':'أ','serial':'999'},auto_serial=True)
        rows=works.snapshot(self.store)['rows']
        self.assertEqual(sorted(r['cells']['serial'] for r in rows),sorted(['1','2','1','١٢','نص يدوي','13','14']))
        self.mutate(action='save',id=a,cells={'description':'تعديل','site':'ب','serial':'7'})
        self.assertEqual(works.snapshot(self.store)['rows'][0]['cells']['serial'],'7')
        self.add(site='ب')
        self.assertEqual(works.snapshot(self.store)['rows'][-1]['cells']['serial'],'8')

    def test_insert_after_site_preserves_other_order_and_numbering(self):
        a=self.add(site='أ');b=self.add(site='ب');c=self.add(site='ج')
        new=self.add(site='أ')
        self.assertEqual([r['id'] for r in works.snapshot(self.store)['rows']],[a,new,b,c])
        self.mutate(action='reorder',ids=[b,a,c,new])
        last=self.add(site='أ')
        self.assertEqual([r['id'] for r in works.snapshot(self.store)['rows']],[b,a,c,new,last])
        self.mutate(action='archive',ids=[new,last])
        active=self.add(site='أ')
        self.assertEqual([r['id'] for r in works.snapshot(self.store)['rows']],[b,a,active,c,new,last])
        self.assertEqual(next(r for r in works.snapshot(self.store)['rows'] if r['id']==active)['cells']['serial'],'4')

    def test_rename_updates_archive_views_and_merges_collisions(self):
        a=self.add(site='قديم',status='مكتمل');b=self.add(site='قديم');self.add(site='آخر')
        self.mutate(action='archive',ids=[b])
        self.mutate(action='view',name='عرض',settings={'filters':{'site':'قديم'}})
        before=works.snapshot(self.store)
        self.mutate(action='option_rename',column='site',old_value='قديم',value='جديد')
        after=works.snapshot(self.store)
        self.assertEqual([r['id'] for r in before['rows']],[r['id'] for r in after['rows']])
        self.assertEqual([r['cells']['serial'] for r in before['rows']],[r['cells']['serial'] for r in after['rows']])
        self.assertEqual(after['views'][0]['settings']['filters']['site'],'جديد')
        self.assertTrue(all(r['cells']['site']=='جديد' for r in after['rows'] if r['id'] in (a,b)))
        self.mutate(action='option_rename',column='site',old_value='جديد',value='آخر')
        self.mutate(action='option_rename',column='status',old_value='مكتمل',value='تم التسليم')
        self.assertTrue(next(r for r in works.snapshot(self.store)['rows'] if r['id']==a)['completed'])
        restarted=Store(self.store.path)
        statuses=next(c for c in works.snapshot(restarted)['columns'] if c['id']=='status')['options']
        self.assertNotIn('مكتمل',[o['value'] for o in statuses])
        self.assertIn('تم التسليم',[o['value'] for o in statuses])

    def test_merge_preserves_records_other_fields_and_destination_status(self):
        for source_done, target_done in [(True, False), (False, True)]:
            with self.subTest(source_done=source_done, target_done=target_done):
                source=f'source-{source_done}'
                target=f'target-{target_done}'
                self.mutate(action='option',column='status',value=source,completed=source_done)
                self.mutate(action='option',column='status',value=target,completed=target_done)
                a=self.add(status=source,notes='Preserve notes',site='A')
                b=self.add(status=source,site='B')
                c=self.add(status=target,site='C')
                self.mutate(action='archive',ids=[b])
                self.mutate(action='view',name=source,settings={'filters':{'status':source,'site':'A'},'hidden':['notes']})
                before=works.snapshot(self.store)
                self.mutate(action='option_rename',column='status',old_value=source,value=target,completed=source_done)
                after=works.snapshot(self.store)
                self.assertEqual(len(before['rows']),len(after['rows']))
                for old,new in zip(before['rows'],after['rows']):
                    self.assertEqual(old['id'],new['id'])
                    if old['id'] in (a,b):
                        self.assertEqual(new['cells'],{**old['cells'],'status':target})
                        for key in ('position','created_on','archived'):
                            self.assertEqual(old[key],new[key])
                        self.assertEqual(new['completed'],target_done)
                    else:
                        self.assertEqual(old,new)
                options=next(col for col in after['columns'] if col['id']=='status')['options']
                self.assertNotIn(source,[o['value'] for o in options])
                self.assertEqual(next(o for o in options if o['value']==target)['completed'],int(target_done))
                view=next(v for v in after['views'] if v['name']==source)
                self.assertEqual(view['settings'],{'filters':{'status':target,'site':'A'},'hidden':['notes']})
                with self.assertRaises(ValueError):
                    works.mutate(self.store,dict(revision=before['revision'],action='option_rename',column='status',old_value=target,value='stale'))
                self.assertEqual(after,works.snapshot(self.store))

    def test_merge_rolls_back_if_later_update_fails(self):
        import sqlite3
        self.add(site='Source');self.add(site='Target')
        self.mutate(action='view',name='view',settings={'filters':{'site':'Source'}})
        before=works.snapshot(self.store)
        with self.store.connect() as db:
            db.execute("CREATE TRIGGER fail_merge BEFORE UPDATE ON work_views BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.mutate(action='option_rename',column='site',old_value='Source',value='Target')
        self.assertEqual(before,works.snapshot(self.store))

    def test_delete_option_clears_tasks_and_views(self):
        a=self.add(department='كهرباء',site='موقع 1',status='مكتمل')
        b=self.add(department='كهرباء',site='موقع 2')
        c=self.add(department='ميكانيكا',site='موقع 1')
        self.mutate(action='view',name='عرض الكهرباء',settings={'filters':{'department':'كهرباء'}})
        dept_options=[o['value'] for c in works.snapshot(self.store)['columns'] if c['id']=='department' for o in c['options']]
        self.assertIn('كهرباء',dept_options)
        self.mutate(action='option_delete',column='department',value='كهرباء')
        snap=works.snapshot(self.store)
        dept_options_after=[o['value'] for c in snap['columns'] if c['id']=='department' for o in c['options']]
        self.assertNotIn('كهرباء',dept_options_after)
        rows={r['id']:r for r in snap['rows']}
        self.assertEqual(rows[a]['cells']['department'],'')
        self.assertEqual(rows[b]['cells']['department'],'')
        self.assertEqual(rows[c]['cells']['department'],'ميكانيكا')
        self.assertNotIn('department',snap['views'][0]['settings']['filters'])
        with self.assertRaises(ValueError):self.mutate(action='option_delete',column='department',value='كهرباء')
        with self.assertRaises(ValueError):self.mutate(action='option_delete',column='description',value='نص')

    def test_blank_report_rows_are_empty_unfiltered_and_not_persisted(self):
        ident=self.add(site='أ',status='مكتمل')
        report=self.report([ident],blank_rows=3)
        wb=load_workbook(BytesIO(work_exports.xlsx(report)));ws=wb.active
        self.assertEqual(ws.max_row,8)
        self.assertEqual(ws.auto_filter.ref,'A4:H5')
        self.assertIn('$H$8',str(ws.print_area))
        for row in ws.iter_rows(min_row=6,max_row=8):
            self.assertTrue(all(c.value is None and not c.font.strike and c.fill.fgColor.rgb=='00FFFFFF' for c in row))
        self.assertEqual(work_exports.html(report).decode().count('class="blank-row"'),3)
        self.assertEqual(len(works.snapshot(self.store)['rows']),1)
        self.assertEqual(work_exports.html(self.report([ident])).decode().count('class="blank-row"'),0)
        for invalid in [-1,201,1.5,'3',True]:
            with self.assertRaises(ValueError):self.report([ident],blank_rows=invalid)

    def test_grid_save_is_atomic_and_long_excel_text_is_not_lost(self):
        a=self.add(description='الأول');b=self.add(description='الثاني')
        with self.assertRaises(ValueError):self.mutate(action='save_many',changes=[{'id':a,'cells':{'description':'تعديل'}},{'id':b,'cells':{'description':''}}])
        self.assertEqual(works.snapshot(self.store)['rows'][0]['cells']['description'],'الأول')
        long=('نص طويل جدًا مع تفاصيل أعمال وملاحظات متعددة\n'*110)
        self.mutate(action='save_many',changes=[{'id':a,'cells':{'description':long}},{'id':b,'cells':{'description':'تعديل ثان'}}])
        wb=load_workbook(BytesIO(work_exports.xlsx(self.report([a]))))
        self.assertEqual(''.join(wb.active.cell(i,4).value or '' for i in range(5,wb.active.max_row+1)),long.strip())
        self.assertTrue(all(v.height<=409 for v in wb.active.row_dimensions.values()))
    def test_delete_tasks_single_and_bulk(self):
        a=self.add(description='مهمة 1');b=self.add(description='مهمة 2');c=self.add(description='مهمة 3')
        self.assertEqual(len(works.snapshot(self.store)['rows']),3)
        self.mutate(action='delete',ids=[a])
        snap=works.snapshot(self.store)
        self.assertEqual(len(snap['rows']),2)
        self.assertNotIn(a,[r['id'] for r in snap['rows']])
        self.mutate(action='delete',ids=[b,c])
        self.assertEqual(len(works.snapshot(self.store)['rows']),0)
        with self.assertRaises(ValueError):self.mutate(action='delete',ids=['non_existent'])
        with self.assertRaises(ValueError):self.mutate(action='delete',ids=[])

    def test_custom_report_title(self):
        a=self.add(description='مهمة اختبار العنوان')
        custom_text='الاعمال المطلوبة (17/10 حتي 22/10)'
        rep=self.report([a],title=custom_text)
        self.assertEqual(rep['title'],custom_text)
        self.assertEqual(work_exports.period(rep),custom_text)
        html_out=work_exports.html(rep).decode('utf-8')
        self.assertIn(custom_text,html_out)
        self.assertNotIn('بداية السجل',html_out)
        wb=load_workbook(BytesIO(work_exports.xlsx(rep)))
        self.assertEqual(wb.active['A1'].value,custom_text)
        # Verify fallback when title is not provided
        default_rep=self.report([a])
        self.assertEqual(default_rep['title'],'')
        self.assertEqual(work_exports.period(default_rep),'الأعمال المطلوبة من بداية السجل إلى نهاية السجل')


if __name__=='__main__':unittest.main()
