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
