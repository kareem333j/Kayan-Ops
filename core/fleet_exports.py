"""Arabic fleet reports using the same installed export stack and company logo."""
from decimal import Decimal

TITLE = 'تقرير متابعة الصيانة الدورية والتشغيلية للسيارات'
FIELDS = [('name','اسم السيارة'),('plate','رقم السيارة'),('model','النوع / الموديل'),
          ('driver','اسم السائق'),('phone','رقم التواصل'),('national_id','الرقم القومي'),
          ('license_expiry','انتهاء رخصة القيادة')]


def period(data):
    return f"من {data['start'] or 'بداية السجل'} إلى {data['end'] or 'نهاية السجل'}" if data['start'] or data['end'] else 'كامل سجل الصيانة'


def money(cents):
    return f'{Decimal(cents)/100:,.2f}'


from core.fleet_report_design import xlsx, pdf
