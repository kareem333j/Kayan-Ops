from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from core import exports


class CloudPdfTests(TestCase):
    def test_reports_without_system_fonts(self):
        days = [f'2026-08-{n:02}' for n in range(7, 14)]
        row = dict(site_id='s', owner='شركة', site='موقع', label='حفار', values=[2]*7)
        data = dict(days=days, week=days[0], sites=[dict(id='s')], rows=[row],
                    from_day=days[0], to_day=days[-1])
        exists = Path.exists

        def available(path):
            if path.suffix.lower() == '.ttf' and path.parent != exports.LOGO_PATH.parent / 'fonts':
                return False
            return exists(path)

        with patch.object(Path, 'exists', available):
            for period in ('weekly', 'daily'):
                self.assertTrue(exports.pdf(data, days[-1], site_id='s', period=period).startswith(b'%PDF'))
            self.assertTrue(exports.range_pdf(data).startswith(b'%PDF'))

    def test_dubai_has_glyphs_for_all_shaped_letters(self):
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        font = TTFont('TestDubai', str(exports.LOGO_PATH.parent / 'fonts' / 'Dubai-Regular.ttf'))
        with patch.object(pdfmetrics, 'getFont', return_value=font):
            letters = 'ءآأؤإئابتةثجحخدذرزسشصضطظعغفقكلمنهوىي'
            text = exports._pdf_arabic(' '.join(letters) + ' قوة المواقع والمعدات')
            self.assertTrue(all(font.face.charToGlyph.get(ord(ch)) for ch in text))
            self.assertEqual(exports._pdf_arabic('ا'), 'ا')
            self.assertEqual(exports._pdf_arabic('بت'), '\ufe96\ufe91')

    def test_range_layout_preserves_dates_totals_and_contrast(self):
        from datetime import date, timedelta
        from reportlab.lib.colors import white
        from reportlab.platypus import LongTable

        for count in (7, 31, 91):
            days = [str(date(2026, 8, 1) + timedelta(days=i)) for i in range(count)]
            values = list(range(1, count + 1))
            row = dict(site_id='s', owner='owner', site='site', label='label', values=values)
            data = dict(days=days, rows=[row], from_day=days[0], to_day=days[-1])
            tables = []

            def capture(rows, **kwargs):
                tables.append(rows)
                return LongTable(rows, **kwargs)

            with self.subTest(days=count), patch('reportlab.platypus.LongTable', capture):
                self.assertTrue(exports.range_pdf(data).startswith(b'%PDF'))
                detail = [rows for rows in tables if len(rows) == 4]
                seen = []
                for rows in detail:
                    self.assertEqual(rows[0][0].style.textColor, white)
                    self.assertEqual(rows[2][0], sum(values))
                    self.assertLessEqual(len(rows[2])-2, 16)
                    seen.extend(reversed(rows[2][1:-1]))
                    if count == 7:
                        self.assertGreaterEqual(rows[2][-1].style.fontSize, 14)
                self.assertEqual(seen, values)
