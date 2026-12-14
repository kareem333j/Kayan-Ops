from pathlib import Path
import unittest
from core.import_preview import preview, quantity


class ImportTests(unittest.TestCase):
    def test_real_workbook(self):
        result = preview(next(Path('.').glob('*.xlsx')))
        self.assertEqual(len(result['rows']), 77)
        self.assertEqual(len({r['site'] for r in result['rows']}), 8)
        self.assertEqual(result['start'], '2026-08-07')
        self.assertEqual(result['end'], '2026-08-13')
        self.assertEqual(result['daily'], [None, 139, 144, 153, 156, 165, 138])
        self.assertEqual(result['weekly'], 895)
        self.assertEqual({d['cell'] for d in result['differences']}, {'H81', 'N81', 'R81'})
        self.assertTrue(all(r['owner'] is None for r in result['rows'] if r['site'] == 'البراجيل'))
        self.assertEqual(len(result['other_sheets']), 2)
        self.assertEqual(len(result['warnings']), 2)

    def test_parse_quantity(self):
        for value, expected in [('zero', 0), ('Zeroo', 0), ('٠', 0), ('١٢', 12), ('', None), (None, None)]:
            self.assertEqual(quantity(value, 'D4'), expected)
        for value in ['-1', '1.5', 'abc', '=SUM(A1)', '1e3']:
            with self.assertRaises(ValueError):
                quantity(value, 'D4')


if __name__ == '__main__':
    unittest.main()
