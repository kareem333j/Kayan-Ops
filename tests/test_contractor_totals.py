from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from core.exports import contractor_summary, range_report_pdf
from core.store import Store


class ContractorTotalsTests(TestCase):
    def test_weekly_assignments_and_empty_rows(self):
        site = dict(site_id='a', owner='جهة', site='موقع', party='حسن')
        snapshot = dict(from_day='2026-12-25', to_day='2026-12-31',
                        days=[f'2026-12-{i}' for i in range(25, 32)], rows=[
            dict(site, label='نجار', values=[3, None, 1, 0, 0, 0, 5]),
            dict(site, label='مساعد', values=[5] * 7),
            dict(site, label='بنا', values=[None] * 7),
        ])
        self.assertEqual(contractor_summary(snapshot),
                         [('جهة / موقع', [('نجار', 9), ('مساعد', 35)], 44)])
        self.assertTrue(range_report_pdf(snapshot, True, 'week').startswith(b'%PDF'))
        with self.assertRaises(ValueError):
            contractor_summary(dict(snapshot, rows=snapshot['rows'][-1:]))

    def test_inclusive_range_across_weeks_and_site_filter(self):
        with TemporaryDirectory() as root:
            store = Store(Path(root) / 'test.sqlite3')
            start, end = '2026-12-31', '2027-01-01'
            for name in ['موقع أول', 'موقع ثان']:
                store.manage(dict(kind='site', name=name))
            store.manage(dict(kind='party', name='محمود'))
            snap = store.snapshot(start)
            for i, site in enumerate(snap['sites']):
                for label, party in [(f'عمال {i}', snap['parties'][0]['id']),
                                     ('نجار', None)]:
                    store.manage(dict(kind='row', day=start, site_id=site['id'],
                                      label=label, party_id=party))
            for day, value in [(start, 2), (end, 5), ('2027-01-02', 100)]:
                snap = store.snapshot(day)
                store.save(day, [dict(id=row['id'], value=value) for row in snap['rows']],
                           snap['revision'])
            data = store.range_snapshot(start, end)
            groups = contractor_summary(data)
            self.assertEqual(len(groups), 2)
            for _, items, total in groups:
                self.assertEqual(total, 14)
                self.assertIn(('نجار', 7), items)
            one = store.range_snapshot(start, end, site_id=snap['sites'][0]['id'])
            self.assertEqual(len(contractor_summary(one)), 1)
            self.assertEqual(contractor_summary(one)[0][2], 14)
            with self.assertRaises(ValueError):
                range_report_pdf(data, True, 'week')
            for totals in (True, False):
                self.assertTrue(range_report_pdf(data, totals, 'range').startswith(b'%PDF'))
