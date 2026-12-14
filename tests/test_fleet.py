from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import unittest
from threading import Thread
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from openpyxl import load_workbook
from core.store import Store
from core import fleet, fleet_exports
from app import create_server


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/'test.sqlite3')

    def write(self, **data):
        return fleet.mutate(self.store,{'revision':fleet.snapshot(self.store)['revision'],**data})

    def vehicle(self, **extra):
        return self.write(action='vehicle_save',**dict(name='سيارة الخدمة',plate='أ ب ج ١٢٣',model='تويوتا 2024',driver='أحمد محمد',phone='01012345678',national_id='٢٩٠٠١٠١١٢٣٤٥٦٧',license_expiry='2027-10-15',**extra))

    def record(self, vid, day='2026-09-25', cost='120.35', **extra):
        return self.write(action='record_save',vehicle_id=vid,day=day,cost=cost,kind='دورية',details='تغيير الزيت والفلاتر وتركيب قطع غيار أصلية',**extra)

    def test_crud_filter_totals_and_cascade(self):
        vid=self.vehicle(); rid=self.record(vid);self.record(vid,'2026-09-30','0.10')
        self.assertEqual(fleet.snapshot(self.store)['total_cents'],12045)
        self.assertEqual(fleet.snapshot(self.store,start='2026-09-25',end='2026-09-25')['total_cents'],12035)
        self.record(vid,cost='5.25',id=rid)
        self.assertEqual(fleet.snapshot(self.store)['total_cents'],535)
        self.write(action='record_delete',id=rid)
        self.write(action='vehicle_delete',id=vid)
        with self.store.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM maintenance').fetchone()[0],0)

    def test_validation_and_stale_revision(self):
        vid=self.vehicle()
        with self.assertRaises(ValueError):self.vehicle()
        for cost in ['-1','NaN','Infinity','1.001','1000000000','bad']:
            with self.subTest(cost=cost),self.assertRaises(ValueError):self.record(vid,cost=cost)
        with self.assertRaises(ValueError):self.record(vid,day='2026-02-30')
        with self.assertRaises(ValueError):fleet.snapshot(self.store,start='2026-09-30',end='2026-09-01')
        with self.assertRaises(ValueError):fleet.mutate(self.store,{'action':'vehicle_delete','id':vid,'revision':0})
        with self.assertRaises(ValueError):self.record('missing')
        self.assertEqual(len(fleet.snapshot(self.store)['vehicles'][0]['records']),0)

    def test_lifetimes_crud_dates_filters_and_status(self):
        vid=self.vehicle()
        item=self.write(action='lifetime_save',vehicle_id=vid,name='البطارية',installed_on='2026-01-01',due_on='2027-01-01',notes='ضمان سنة')
        self.write(action='lifetime_save',vehicle_id=vid,name='كاوتش أمامي',due_on='2026-09-26',notes='')
        data=fleet.snapshot(self.store,start='2020-01-01',end='2020-01-02')
        self.assertEqual(len(data['vehicles'][0]['lifetimes']),2)
        self.assertEqual(data['vehicles'][0]['records'],[])
        self.assertEqual(fleet.lifetime_status('2026-09-26','2026-09-26')['status_label'],'مستحق اليوم')
        self.assertEqual(fleet.lifetime_status('2026-09-25','2026-09-26')['status'],'expired')
        self.assertEqual(fleet.lifetime_status('2026-10-26','2026-09-26')['status'],'soon')
        self.assertEqual(fleet.lifetime_status('2026-10-27','2026-09-26')['status'],'valid')
        self.write(action='lifetime_save',id=item,vehicle_id=vid,name='بطارية جديدة',due_on='2028-01-01',notes='تم الاستبدال')
        self.assertEqual(fleet.snapshot(self.store)['vehicles'][0]['lifetimes'][-1]['name'],'بطارية جديدة')
        with self.assertRaises(ValueError):self.write(action='lifetime_save',vehicle_id=vid,name='خطأ',installed_on='2028-01-01',due_on='2027-01-01')
        with self.assertRaises(ValueError):self.write(action='lifetime_save',vehicle_id='missing',name='خطأ',due_on='2027-01-01')
        with self.assertRaises(ValueError):self.write(action='lifetime_save',vehicle_id=vid,name='خطأ',due_on='2027-02-30')
        self.write(action='lifetime_delete',id=item)
        self.assertEqual(len(fleet.snapshot(self.store)['vehicles'][0]['lifetimes']),1)
        self.write(action='vehicle_delete',id=vid)
        with self.store.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM vehicle_lifetimes').fetchone()[0],0)

    def test_lifetimes_backup_exports_and_isolation(self):
        vid=self.vehicle();self.record(vid)
        self.write(action='lifetime_save',vehicle_id=vid,name='=SUM(1,2)',due_on='2027-01-01',notes='مراجعة الضمان')
        backup=self.store.backup(Path(self.temp.name)/'backups')
        self.write(action='vehicle_delete',id=vid)
        self.store.restore(backup,Path(self.temp.name)/'backups')
        data=fleet.snapshot(self.store)
        self.assertEqual(len(data['vehicles'][0]['lifetimes']),1)
        book=load_workbook(BytesIO(fleet_exports.xlsx(data)))
        self.assertEqual(book.sheetnames,['ملخص السيارات','سيارة 1','عمر افتراضي 1'])
        self.assertEqual(book.worksheets[2]['A9'].data_type,'s')
        self.assertEqual(book.worksheets[2]['D9'].value,'2027-01-01')
        self.assertEqual(book.worksheets[2]['C9'].value,'غير محدد')
        self.assertTrue(fleet_exports.pdf(data).startswith(b'%PDF'))
        self.assertEqual(data['total_cents'],12035)

    def test_pre_lifetime_database_upgrade(self):
        vid=self.vehicle();self.record(vid)
        with self.store.connect() as db:db.execute('DROP TABLE vehicle_lifetimes')
        backup=self.store.backup(Path(self.temp.name)/'backups')
        upgraded=Store(self.store.path)
        self.assertEqual(fleet.snapshot(upgraded)['vehicles'][0]['lifetimes'],[])
        self.assertEqual(fleet.snapshot(upgraded)['total_cents'],12035)
        upgraded.restore(backup,Path(self.temp.name)/'backups')
        self.assertEqual(fleet.snapshot(upgraded)['vehicles'][0]['lifetimes'],[])

    def test_backup_restore_and_legacy_migration(self):
        vid=self.vehicle();self.record(vid)
        backup=self.store.backup(Path(self.temp.name)/'backups')
        self.write(action='vehicle_delete',id=vid)
        self.store.restore(backup,Path(self.temp.name)/'backups')
        self.assertEqual(fleet.snapshot(self.store)['total_cents'],12035)
        legacy=Store(Path(self.temp.name)/'old.sqlite3')
        with legacy.connect() as db:
            db.execute('DROP TABLE maintenance');db.execute('DROP TABLE vehicles')
        self.store.restore(legacy.path,Path(self.temp.name)/'backups')
        self.assertEqual(fleet.snapshot(self.store)['vehicles'],[])
        self.vehicle()

    def test_exports_long_notes_text_safety_and_empty_vehicle(self):
        vid=self.vehicle(); self.record(vid)
        with self.store.connect() as db:
            db.execute('UPDATE vehicles SET name=? WHERE id=?',('=SUM(1,2)',vid))
            db.execute('UPDATE maintenance SET details=?',('أعمال الصيانة والتغييرات والتركيبات\n'*120,))
        self.write(action='vehicle_save',name='سيارة ثانية',plate='د هـ و 456',model='نيسان',driver='محمود',phone='01098765432',national_id='29101011234567',license_expiry='2025-01-01')
        data=fleet.snapshot(self.store)
        book=load_workbook(BytesIO(fleet_exports.xlsx(data)))
        self.assertEqual(len(book.worksheets),3)
        self.assertEqual(book.worksheets[0]['A8'].data_type,'s')
        self.assertTrue(book.worksheets[1]._images)
        self.assertTrue(book.worksheets[1].sheet_view.rightToLeft)
        self.assertEqual(book.worksheets[1]['E12'].value,'29001011234567')
        self.assertEqual(book.worksheets[1]['A19'].fill.fgColor.rgb,'00243746')
        self.assertEqual(book.worksheets[1]['A8'].font.name,'Dubai')
        cached=load_workbook(BytesIO(fleet_exports.xlsx(data)),data_only=True)
        summary=cached.worksheets[0]
        self.assertEqual(summary.cell(summary.max_row,8).value,120.35)
        detail=cached.worksheets[1]
        self.assertEqual(detail.cell(detail.max_row,8).value,120.35)
        self.assertTrue(fleet_exports.pdf(data).startswith(b'%PDF'))
        self.assertTrue(fleet_exports.pdf(fleet.snapshot(self.store,vid,start='2020-01-01',end='2020-01-02')).startswith(b'%PDF'))

    def test_http_security_persistence_and_exports(self):
        server=create_server(0,Path(self.temp.name)/'http',seed=False)
        worker=Thread(target=server.serve_forever,daemon=True);worker.start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            with urlopen(base+'/api/fleet') as r:data=json.load(r)
            payload=dict(action='vehicle_save',revision=data['revision'],name='سيارة',plate='123',model='2026',driver='أحمد',phone='01012345678',national_id='29001011234567',license_expiry='2027-01-01')
            def post(token):
                return urlopen(Request(base+'/api/fleet',data=json.dumps(payload).encode(),headers={'X-Kayan-Token':token}))
            with self.assertRaises(HTTPError) as denied:post('bad')
            self.assertEqual(denied.exception.code,403);denied.exception.close()
            with post(data['token']) as r:self.assertTrue(json.load(r)['ok'])
            for fmt in ('xlsx','pdf'):
                with urlopen(base+'/api/fleet/export/'+fmt) as r:self.assertGreater(len(r.read()),100)
        finally:server.shutdown();server.server_close();worker.join()
        persisted=Store(Path(self.temp.name)/'http'/'kayan.sqlite3')
        self.assertEqual(len(fleet.snapshot(persisted)['vehicles']),1)


if __name__=='__main__':unittest.main()
