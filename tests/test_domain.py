import unittest
from datetime import date
from core.domain import WeekRow, add_row, next_week, report, week_days, week_start


class DomainTests(unittest.TestCase):
    def test_friday_thursday_year_and_leap_boundaries(self):
        for day, expected in [('2026-08-07', '2026-08-07'),
                              ('2026-08-13', '2026-08-07'),
                              ('2026-08-14', '2026-08-14'),
                              ('2027-01-01', '2027-01-01'),
                              ('2026-01-01', '2025-12-26'),
                              ('2024-02-29', '2024-02-23')]:
            self.assertEqual(week_start(date.fromisoformat(day)).isoformat(), expected)
            self.assertEqual(len(week_days(date.fromisoformat(day))), 7)

    def test_monday_addition_zeroes_only_prior_days(self):
        row = add_row('a', 's', 'مصطفى (نجارة)', date(2026, 8, 10))
        self.assertEqual(row.report_values(date(2026, 8, 13)), (0, 0, 0, None, None, None, None))

    def test_cutoff_preserves_future_data(self):
        row = add_row('a', 's', 'لودر', date(2026, 8, 7))
        row.update(date(2026, 8, 12), 5, 0)
        self.assertEqual(row.report_values(date(2026, 8, 10)), (None,) * 7)
        self.assertEqual(row.values[date(2026, 8, 12)], 5)

    def test_quantity_validation(self):
        row = add_row('a', 's', 'عامل', date(2026, 8, 7))
        for invalid in [-1, 2.5, True, '5', float('nan')]:
            with self.assertRaises(ValueError):
                row.update(date(2026, 8, 7), invalid, 0)
        row.update(date(2026, 8, 7), 0, 0)
        self.assertEqual(report([row], date(2026, 8, 13))['daily'], [0, None, None, None, None, None, None])

    def test_edit_replaces_and_detects_conflict(self):
        row = add_row('a', 's', 'عامل', date(2026, 8, 7))
        row.update(date(2026, 8, 7), 10, 0)
        change = row.update(date(2026, 8, 7), 8, 1)
        self.assertEqual(change['before'], 10)
        self.assertEqual(report([row], date(2026, 8, 7))['weekly'], 8)
        with self.assertRaises(ValueError):
            row.update(date(2026, 8, 7), 9, 1)

    def test_rollover_excludes_inactive_preserves_history(self):
        row = add_row('a', 's', 'عامل', date(2026, 8, 7))
        row.update(date(2026, 8, 8), 12, 0)
        other = add_row('b', 's', 'لودر', date(2026, 8, 7))
        result = next_week([row, other], {'b'})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].start, date(2026, 8, 14))
        self.assertEqual(result[0].values, {})
        self.assertEqual(row.values[date(2026, 8, 8)], 12)

    def test_alias_search_and_separate_trades(self):
        first = add_row('a', 's', 'محمد أحمد (نجارة)', date(2026, 8, 7), ('أبو علي',))
        second = add_row('b', 's', 'محمد أحمد (حدادة)', date(2026, 8, 7), ('أبو علي',))
        first.update(date(2026, 8, 7), 3, 0)
        second.update(date(2026, 8, 7), 7, 0)
        self.assertTrue(first.matches('ابو على'))
        self.assertTrue(second.matches('محمد احمد'))
        self.assertEqual(report([first, second], date(2026, 8, 7))['weekly'], 10)

    def test_wrong_week_and_duplicate_rows_rejected(self):
        row = add_row('a', 's', 'عامل', date(2026, 8, 7))
        with self.assertRaises(ValueError):
            row.update(date(2026, 8, 14), 1, 0)
        with self.assertRaises(ValueError):
            report([row, row], date(2026, 8, 7))


if __name__ == '__main__':
    unittest.main()
