"""Date-only business rules; no UI, database, or spreadsheet dependencies."""
from dataclasses import dataclass, field
from datetime import date, timedelta
import re
import unicodedata


def week_start(day: date) -> date:
    return day - timedelta(days=(day.weekday() - 4) % 7)


def week_days(day: date) -> tuple[date, ...]:
    start = week_start(day)
    return tuple(start + timedelta(days=i) for i in range(7))


def validate_quantity(value: int | None) -> None:
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError('العدد يجب أن يكون عددًا صحيحًا غير سالب أو فارغًا')


def normalize_search(text: str) -> str:
    """Search normalization only; never use this as a person's identity."""
    text = unicodedata.normalize('NFKC', text).casefold()
    text = re.sub(r'[\u064b-\u065f\u0670\u0640]', '', text)
    text = text.translate(str.maketrans('أإآٱى', 'ااااي'))
    return ' '.join(text.split())


@dataclass
class WeekRow:
    assignment_id: str
    site_id: str
    label: str
    start: date
    values: dict[date, int | None] = field(default_factory=dict)
    aliases: tuple[str, ...] = ()
    revision: int = 0

    def __post_init__(self):
        if self.start != week_start(self.start):
            raise ValueError('بداية الأسبوع يجب أن تكون الجمعة')
        for day, value in self.values.items():
            self._check_day(day)
            validate_quantity(value)

    def _check_day(self, day: date):
        if week_start(day) != self.start:
            raise ValueError('التاريخ خارج أسبوع الصف')

    def update(self, day: date, value: int | None, expected_revision: int):
        self._check_day(day)
        validate_quantity(value)
        if expected_revision != self.revision:
            raise ValueError('تم تعديل الصف؛ أعد تحميل البيانات قبل الحفظ')
        before = self.values.get(day)
        self.values[day] = value
        self.revision += 1
        return {'date': day.isoformat(), 'before': before, 'after': value,
                'revision': self.revision}

    def report_values(self, cutoff: date) -> tuple[int | None, ...]:
        self._check_day(cutoff)
        return tuple(self.values.get(day) if day <= cutoff else None
                     for day in week_days(self.start))

    def matches(self, query: str) -> bool:
        haystack = normalize_search(' '.join((self.label, *self.aliases)))
        return all(token in haystack for token in normalize_search(query).split())


def add_row(assignment_id: str, site_id: str, label: str,
            added_on: date, aliases: tuple[str, ...] = ()) -> WeekRow:
    start = week_start(added_on)
    return WeekRow(assignment_id, site_id, label, start,
                   {day: 0 for day in week_days(start) if day < added_on}, aliases)


def next_week(rows: list[WeekRow], inactive_ids: set[str] | None = None) -> list[WeekRow]:
    inactive_ids = inactive_ids or set()
    if len({row.start for row in rows}) > 1:
        raise ValueError('الصفوف لا تنتمي إلى أسبوع واحد')
    return [WeekRow(row.assignment_id, row.site_id, row.label,
                    row.start + timedelta(days=7), aliases=row.aliases)
            for row in rows if row.assignment_id not in inactive_ids]


def report(rows: list[WeekRow], cutoff: date) -> dict:
    """Empty days remain empty; totals don't masquerade as completed entry."""
    keys = [(row.assignment_id, row.start) for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError('يوجد صف مكرر في التقرير')
    matrix = [row.report_values(cutoff) for row in rows]
    totals = []
    recorded = []
    for i in range(7):
        values = [values[i] for values in matrix if values[i] is not None]
        totals.append(sum(values) if values else None)
        recorded.append(len(values))
    return {'dates': [day.isoformat() for day in week_days(cutoff)],
            'rows': matrix, 'daily': totals, 'weekly': sum(v or 0 for v in totals),
            'recorded': recorded, 'row_count': len(rows)}
