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
