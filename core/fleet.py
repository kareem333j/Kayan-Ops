"""Vehicle register and maintenance ledger, sharing the application's transactions."""
from datetime import date
from decimal import Decimal, InvalidOperation
import re
from core.db import read_batch
import uuid


def initialize(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS vehicles(
      id TEXT PRIMARY KEY, name TEXT NOT NULL, plate TEXT NOT NULL UNIQUE,
      model TEXT NOT NULL, driver TEXT NOT NULL, phone TEXT NOT NULL,
      national_id TEXT NOT NULL, license_expiry TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS maintenance(
      id TEXT PRIMARY KEY, vehicle_id TEXT NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
      day TEXT NOT NULL, kind TEXT NOT NULL, details TEXT NOT NULL,
      cost_cents INTEGER NOT NULL CHECK(cost_cents>=0));
    CREATE INDEX IF NOT EXISTS maintenance_vehicle_day ON maintenance(vehicle_id,day);
    CREATE TABLE IF NOT EXISTS vehicle_lifetimes(
      id TEXT PRIMARY KEY, vehicle_id TEXT NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
      name TEXT NOT NULL, installed_on TEXT, due_on TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '');
    CREATE INDEX IF NOT EXISTS lifetimes_vehicle_due ON vehicle_lifetimes(vehicle_id,due_on);
    ''')


def clean(value, label, limit=240):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f'{label} مطلوب وبحد أقصى {limit} حرفًا')
    return value.strip()


def day_value(value):
    try:
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError()
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        raise ValueError('أدخل تاريخًا صحيحًا') from None


def snapshot(store, vehicle_id=None, start=None, end=None):
    start = day_value(start) if start else None
    end = day_value(end) if end else None
    if start and end and start > end:
        raise ValueError('تاريخ البداية يجب ألا يتجاوز تاريخ النهاية')
    with store.reader() as db:
        filters, args = [], []
        for column, value in [('day >= ?', start), ('day <= ?', end), ('vehicle_id = ?', vehicle_id)]:
            if value:
                filters.append(column)
                args.append(value)
        where = ' WHERE ' + ' AND '.join(filters) if filters else ''
        vehicle_args = (vehicle_id,) if vehicle_id else ()
        revision, vehicles, records, lifetimes = read_batch(
            db,
            ("SELECT value FROM meta WHERE key='revision'", ()),
            ('SELECT * FROM vehicles' + (' WHERE id=?' if vehicle_id else '') + ' ORDER BY name,plate', vehicle_args),
            ('SELECT * FROM maintenance' + where + ' ORDER BY day,id', tuple(args)),
            ('SELECT * FROM vehicle_lifetimes' + (' WHERE vehicle_id=?' if vehicle_id else '') +
             ' ORDER BY due_on,name,id', vehicle_args),
        )
        vehicles = list(map(dict, vehicles))
        if vehicle_id and not vehicles:
            raise ValueError('السيارة غير موجودة؛ أعد تحميل البيانات')
        by_vehicle = {v['id']: v for v in vehicles}
        for v in vehicles:
            v.update(records=[], lifetimes=[])
        for record in records:
            by_vehicle[record['vehicle_id']]['records'].append(dict(record))
        as_of = date.today().isoformat()
        for item in map(dict, lifetimes):
            by_vehicle[item['vehicle_id']]['lifetimes'].append(item)
            item.update(lifetime_status(item['due_on'], as_of))
        for v in vehicles:
            v['lifetime_alerts'] = sum(r['status'] != 'valid' for r in v['lifetimes'])
            v['total_cents'] = sum(r['cost_cents'] for r in v['records'])
        return {'vehicles': vehicles, 'start': start, 'end': end, 'as_of': as_of,
                'revision': int(revision[0][0]),
                'total_cents': sum(v['total_cents'] for v in vehicles)}


def lifetime_status(due_on, as_of=None):
    days = (date.fromisoformat(due_on) - date.fromisoformat(as_of or date.today().isoformat())).days
    status = 'expired' if days < 0 else 'soon' if days <= 30 else 'valid'
    label = f'متأخر {abs(days)} يوم' if days < 0 else 'مستحق اليوم' if days == 0 else f'متبقي {days} يوم'
    return {'days_remaining': days, 'status': status, 'status_label': label}


def mutate(store, data):
    if not isinstance(data, dict) or type(data.get('revision')) is not int:
        raise ValueError('أعد تحميل البيانات قبل الحفظ')
    action = data.get('action')
    ident = data.get('id')
    with store.mutation(data['revision']) as db:
        if action == 'vehicle_save':
            fields = [clean(data.get(k), label) for k,label in (
                ('name','اسم السيارة'),('plate','رقم السيارة'),('model','النوع / الموديل'),
                ('driver','اسم السائق'),('phone','رقم التواصل'),('national_id','الرقم القومي'))]
            fields[1] = ' '.join(fields[1].split()).upper().translate(str.maketrans('٠١٢٣٤٥٦٧٨٩','0123456789'))
            fields[4] = fields[4].translate(str.maketrans('٠١٢٣٤٥٦٧٨٩','0123456789'))
            fields[5] = fields[5].translate(str.maketrans('٠١٢٣٤٥٦٧٨٩','0123456789'))
            if not re.fullmatch(r'[0-9]{14}', fields[5]):
                raise ValueError('الرقم القومي يجب أن يتكون من 14 رقمًا')
            if not re.fullmatch(r'\+?[0-9 ()-]{7,24}', fields[4]) or len(re.sub(r'\D','',fields[4])) < 7:
                raise ValueError('رقم التواصل غير صحيح')
            fields.append(day_value(data.get('license_expiry')))
            if db.execute('SELECT 1 FROM vehicles WHERE plate=? AND id<>?',(fields[1],ident or '')).fetchone():
                raise ValueError('رقم السيارة مسجل بالفعل')
            if ident:
                if not db.execute('SELECT 1 FROM vehicles WHERE id=?',(ident,)).fetchone():
                    raise ValueError('السيارة غير موجودة')
                db.execute('UPDATE vehicles SET name=?,plate=?,model=?,driver=?,phone=?,national_id=?,license_expiry=? WHERE id=?',(*fields,ident))
            else:
                ident = uuid.uuid4().hex
                db.execute('INSERT INTO vehicles VALUES(?,?,?,?,?,?,?,?)',(ident,*fields))
        elif action == 'record_save':
            vehicle_id = data.get('vehicle_id')
            if not db.execute('SELECT 1 FROM vehicles WHERE id=?',(vehicle_id,)).fetchone():
                raise ValueError('السيارة غير موجودة')
            try:
                amount = Decimal(str(data.get('cost')))
                if not amount.is_finite() or amount < 0 or amount > 999999999 or amount != amount.quantize(Decimal('.01')):
                    raise ValueError()
                cents = int(amount * 100)
            except (InvalidOperation, ValueError):
                raise ValueError('التكلفة يجب أن تكون مبلغًا غير سالب بمنزلتين عشريتين كحد أقصى') from None
            fields = (day_value(data.get('day')),clean(data.get('kind'),'نوع الصيانة',100),
                      clean(data.get('details'),'بيانات الأعمال والتغييرات والتركيبات',6000),cents)
            if ident:
                if not db.execute('SELECT 1 FROM maintenance WHERE id=? AND vehicle_id=?',(ident,vehicle_id)).fetchone():
                    raise ValueError('سجل الصيانة غير موجود')
                db.execute('UPDATE maintenance SET day=?,kind=?,details=?,cost_cents=? WHERE id=?',(*fields,ident))
            else:
                ident = uuid.uuid4().hex
                db.execute('INSERT INTO maintenance VALUES(?,?,?,?,?,?)',(ident,vehicle_id,*fields))
        elif action == 'lifetime_save':
            vehicle_id = data.get('vehicle_id')
            if not db.execute('SELECT 1 FROM vehicles WHERE id=?',(vehicle_id,)).fetchone():
                raise ValueError('السيارة غير موجودة')
            name = clean(data.get('name'),'اسم البند',100)
            installed = day_value(data['installed_on']) if data.get('installed_on') else None
            due = day_value(data.get('due_on'))
            if installed and installed > due:
                raise ValueError('تاريخ التركيب يجب ألا يتجاوز تاريخ الاستبدال المتوقع')
            notes = data.get('notes','')
            if not isinstance(notes,str) or len(notes)>1000:
                raise ValueError('الملاحظات بحد أقصى 1000 حرف')
            fields = (name,installed,due,notes.strip())
            if ident:
                if not db.execute('SELECT 1 FROM vehicle_lifetimes WHERE id=? AND vehicle_id=?',(ident,vehicle_id)).fetchone():
                    raise ValueError('البند غير موجود في هذه السيارة')
                db.execute('UPDATE vehicle_lifetimes SET name=?,installed_on=?,due_on=?,notes=? WHERE id=?',(*fields,ident))
            else:
                ident = uuid.uuid4().hex
                db.execute('INSERT INTO vehicle_lifetimes VALUES(?,?,?,?,?,?)',(ident,vehicle_id,*fields))
        elif action in ('vehicle_delete','record_delete','lifetime_delete'):
            table = {'vehicle_delete':'vehicles','record_delete':'maintenance','lifetime_delete':'vehicle_lifetimes'}[action]
            if not db.execute(f'DELETE FROM {table} WHERE id=?',(ident,)).rowcount:
                raise ValueError('السجل غير موجود؛ أعد تحميل البيانات')
        else:
            raise ValueError('عملية غير مدعومة')
        store.audit(db, {'vehicle_save':'حفظ سيارة','record_save':'حفظ صيانة','vehicle_delete':'حذف سيارة وسجلاتها','record_delete':'حذف صيانة','lifetime_save':'حفظ بند عمر افتراضي','lifetime_delete':'حذف بند عمر افتراضي'}[action], {'id':ident})
    return ident
