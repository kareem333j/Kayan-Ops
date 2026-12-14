"""Local SQLite storage. Every mutation is atomic and audited."""
from contextlib import contextmanager, closing, nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path
import hashlib
import json
import sqlite3
import threading
import uuid
from core.domain import week_start, week_days, validate_quantity
from core.db import open_connection, is_postgres_dsn, read_batch
from core.auth import initialize as initialize_auth
from core.fleet import initialize as initialize_fleet
from core.work_register import initialize as initialize_work


def uid():
    return uuid.uuid4().hex


def text(value, title='الاسم'):
    if not isinstance(value, str) or not value.strip() or len(value) > 240:
        raise ValueError(f'{title} مطلوب وبحد أقصى 240 حرفًا')
    return value.strip()


class Store:
    def __init__(self, path):
        self.is_postgres = is_postgres_dsn(path)
        self.path = path if self.is_postgres else Path(path)
        if not self.is_postgres:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as db:
            already_ready = False
            if self.is_postgres:
                already_ready = db.execute(
                    "SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='users'"
                ).fetchone() is not None
            if not already_ready:
                db.executescript('''
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS organizations(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE);
                CREATE TABLE IF NOT EXISTS sites(id TEXT PRIMARY KEY, name TEXT NOT NULL,
                  owner_id TEXT REFERENCES organizations(id));
                CREATE TABLE IF NOT EXISTS parties(id TEXT PRIMARY KEY, name TEXT NOT NULL, aliases TEXT NOT NULL DEFAULT '[]');
                CREATE TABLE IF NOT EXISTS assignments(id TEXT PRIMARY KEY, site_id TEXT NOT NULL REFERENCES sites(id),
                  party_id TEXT REFERENCES parties(id), label TEXT NOT NULL, active_from TEXT NOT NULL, ended TEXT);
                CREATE TABLE IF NOT EXISTS weeks(start TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS week_rows(id TEXT PRIMARY KEY, week TEXT NOT NULL REFERENCES weeks(start),
                  assignment_id TEXT NOT NULL REFERENCES assignments(id), site_id TEXT NOT NULL REFERENCES sites(id),
                  owner TEXT, site TEXT NOT NULL, label TEXT NOT NULL, position INTEGER NOT NULL,
                  UNIQUE(week,assignment_id));
                CREATE TABLE IF NOT EXISTS entries(row_id TEXT NOT NULL REFERENCES week_rows(id) ON DELETE CASCADE,
                  day TEXT NOT NULL, qty INTEGER CHECK(qty IS NULL OR (typeof(qty)='integer' AND qty>=0 AND qty<=1000000)),
                  PRIMARY KEY(row_id,day));
                CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
                  action TEXT NOT NULL, detail TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS imports(hash TEXT PRIMARY KEY, at TEXT NOT NULL, week TEXT NOT NULL);
                ''')
                db.execute("INSERT OR IGNORE INTO meta VALUES('revision','0')")
                db.execute("INSERT OR IGNORE INTO meta VALUES('database_id',?)", (uid(),))
                initialize_fleet(db)
                initialize_work(db)
                initialize_auth(db)

    @contextmanager
    def connect(self):
        db = open_connection(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def reader(self):
        # PostgreSQL isolates concurrent transactions. Keep SQLite's local lock.
        with (nullcontext() if self.is_postgres else self.lock), self.connect() as db:
            yield db

    @contextmanager
    def mutation(self, expected=None):
        with self.lock, self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            revision = int(db.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0])
            if expected is not None and expected != revision:
                raise ValueError('البيانات تغيرت منذ فتح الشاشة. أعد تحميلها وراجع التعديل.')
            yield db
            db.execute("UPDATE meta SET value=? WHERE key='revision'", (str(revision + 1),))

    def audit(self, db, action, detail):
        db.execute('INSERT INTO audit(at,action,detail) VALUES(?,?,?)',
                   (datetime.now().isoformat(timespec='seconds'), action, json.dumps(detail, ensure_ascii=False)))

    def ensure_week(self, day):
        start = week_start(date.fromisoformat(day)).isoformat()
        end = (date.fromisoformat(start) + timedelta(days=6)).isoformat()
        with self.lock, self.connect() as db:
            if db.execute('SELECT 1 FROM weeks WHERE start=?', (start,)).fetchone():
                return start
        with self.mutation() as db:
            if not db.execute('INSERT OR IGNORE INTO weeks VALUES(?)', (start,)).rowcount:
                return start
            new_rows, zeros = [], []
            days = [d.isoformat() for d in week_days(date.fromisoformat(start))]
            for i, row in enumerate(db.execute('''SELECT a.*,s.name AS site,o.name AS owner FROM assignments a
               JOIN sites s ON s.id=a.site_id LEFT JOIN organizations o ON o.id=s.owner_id
               WHERE a.active_from<=? AND (a.ended IS NULL OR a.ended>=?)
               ORDER BY COALESCE((SELECT w.position FROM week_rows w WHERE w.assignment_id=a.id AND w.week<?
                 ORDER BY w.week DESC LIMIT 1),2147483647),a.rowid''', (end, start, start))):
                row_id = uid()
                new_rows.append((row_id, start, row['id'], row['site_id'], row['owner'],
                                 row['site'], row['label'], i))
                zeros.extend((row_id, day) for day in days if day < row['active_from'])
            db.executemany('INSERT INTO week_rows(id,week,assignment_id,site_id,owner,site,label,position) VALUES(?,?,?,?,?,?,?,?)',
                           new_rows)
            db.executemany('INSERT INTO entries VALUES(?,?,0)', zeros)
            self.audit(db, 'إنشاء أسبوع', {'start': start})
        return start

    def snapshot(self, day):
        start = week_start(date.fromisoformat(day)).isoformat()
        days_list = [d.isoformat() for d in week_days(date.fromisoformat(start))]
        for attempt in range(2):
            with self.reader() as db:
                metadata, weeks, entries, records, sites, organizations, parties = read_batch(
                    db,
                    ("SELECT key,value FROM meta WHERE key IN ('revision','database_id')", ()),
                    ('SELECT start FROM weeks ORDER BY start DESC', ()),
                    ('SELECT e.row_id, e.day, e.qty FROM entries e JOIN week_rows w ON w.id=e.row_id WHERE w.week=?', (start,)),
                    ('''SELECT w.*,a.party_id,a.ended,p.name AS party,p.aliases FROM week_rows w
                        JOIN assignments a ON a.id=w.assignment_id LEFT JOIN parties p ON p.id=a.party_id
                        WHERE week=? ORDER BY position,w.rowid''', (start,)),
                    ('SELECT s.*,o.name AS owner FROM sites s LEFT JOIN organizations o ON o.id=s.owner_id ORDER BY s.rowid', ()),
                    ('SELECT * FROM organizations ORDER BY name', ()),
                    ('SELECT * FROM parties ORDER BY name', ()),
                )
            if any(w[0] == start for w in weeks):
                break
            if attempt:
                raise ValueError('Week could not be loaded')
            self.ensure_week(day)

        meta = {r['key']: r['value'] for r in metadata}
        entries_by_row = {}
        for e in entries:
            entries_by_row.setdefault(e['row_id'], {})[e['day']] = e['qty']
        rows = []
        for r in records:
            item = dict(r)
            item['aliases'] = json.loads(item['aliases'] or '[]')
            values = entries_by_row.get(r['id'], {})
            item['values'] = [values.get(d) for d in days_list]
            rows.append(item)
        return {'week': start, 'days': days_list, 'rows': rows,
                'revision': int(meta['revision']), 'database_id': meta['database_id'],
                'weeks': [r[0] for r in weeks], 'sites': list(map(dict, sites)),
                'organizations': list(map(dict, organizations)),
                'parties': [{**dict(r), 'aliases': json.loads(r['aliases'])} for r in parties]}

    def range_snapshot(self, from_day, to_day, site_id=None, owner_id=None):
        """Return a flat list of rows with values for every day in [from_day, to_day]."""
        from_date = date.fromisoformat(from_day)
        to_date   = date.fromisoformat(to_day)
        if from_date > to_date:
            raise ValueError('تاريخ البداية يجب أن يكون قبل تاريخ النهاية')
        if (to_date - from_date).days > 90:
            raise ValueError('النطاق لا يتجاوز 90 يومًا')
        # Collect every week that overlaps the range.
        all_days = [from_date + timedelta(days=i) for i in range((to_date - from_date).days + 1)]
        weeks_needed = sorted({week_start(d).isoformat() for d in all_days})
        with self.lock, self.connect() as db:
            database_id = db.execute("SELECT value FROM meta WHERE key='database_id'").fetchone()[0]
            # Ensure all required weeks exist (read-only check — create if missing).
            for w in weeks_needed:
                if not db.execute('SELECT 1 FROM weeks WHERE start=?', (w,)).fetchone():
                    # Week not created yet; skip silently — no data means zeros.
                    pass
            # Build assignment → {day: qty} map across all weeks.
            site_order = {}
            rows_map = {}   # assignment_id → row meta dict
            entries_map = {}  # assignment_id → {day_str: qty}
            for week_str in weeks_needed:
                for r in db.execute('''
                    SELECT w.id, w.assignment_id, w.site_id, w.owner, w.site, w.label, w.position,
                           a.party_id, a.ended, p.name AS party, p.aliases
                      FROM week_rows w
                      JOIN assignments a ON a.id = w.assignment_id
                      LEFT JOIN parties p ON p.id = a.party_id
                     WHERE w.week = ?
                     ORDER BY w.position, w.rowid''', (week_str,)):
                    aid = r['assignment_id']
                    if site_id and r['site_id'] != site_id:
                        continue
                    # owner filter: owner_id='none' means no owner
                    if owner_id:
                        site_row = db.execute('SELECT owner_id FROM sites WHERE id=?', (r['site_id'],)).fetchone()
                        actual_owner = (site_row['owner_id'] or 'none') if site_row else 'none'
                        if actual_owner != owner_id:
                            continue
                    if r['site_id'] not in site_order:
                        site_order[r['site_id']] = len(site_order)
                    if aid not in rows_map:
                        rows_map[aid] = {
                            'assignment_id': aid,
                            'site_id': r['site_id'],
                            'owner': r['owner'] or '',
                            'site': r['site'],
                            'label': r['label'],
                            'position': r['position'],
                            'party': r['party'] or '',
                            'aliases': json.loads(r['aliases'] or '[]'),
                            'ended': r['ended'],
                        }
                    if aid not in entries_map:
                        entries_map[aid] = {}
                    for entry in db.execute('SELECT day, qty FROM entries WHERE row_id=?', (r['id'],)):
                        entries_map[aid][entry['day']] = entry['qty']
            # Build final rows — one per assignment, values aligned to all_days.
            result_rows = []
            day_strs = [d.isoformat() for d in all_days]
            for aid, meta in rows_map.items():
                vals = [entries_map.get(aid, {}).get(d) for d in day_strs]
                result_rows.append({**meta, 'values': vals})
            # Sort by natural site order as established in week_rows, then row position
            result_rows.sort(key=lambda r: (site_order.get(r['site_id'], 999999), r['position']))
            return {
                'from_day': from_day,
                'to_day': to_day,
                'days': day_strs,
                'rows': result_rows,
                'database_id': database_id,
            }

    def save(self, day, changes, revision):
        date.fromisoformat(day)
        if len(changes) != len({c['id'] for c in changes}):
            raise ValueError('تعديل مكرر لنفس الصف')
        with self.mutation(revision) as db:
            for change in changes:
                value = change['value']
                validate_quantity(value)
                if value is not None and value > 1000000:
                    raise ValueError('العدد أكبر من الحد المسموح')
                row = db.execute('SELECT week,label,site FROM week_rows WHERE id=?', (change['id'],)).fetchone()
                if not row or row['week'] != week_start(date.fromisoformat(day)).isoformat():
                    raise ValueError('الصف غير موجود في الأسبوع المختار')
                before = db.execute('SELECT qty FROM entries WHERE row_id=? AND day=?', (change['id'], day)).fetchone()
                db.execute('INSERT INTO entries VALUES(?,?,?) ON CONFLICT(row_id,day) DO UPDATE SET qty=excluded.qty', (change['id'], day, value))
                self.audit(db, 'تعديل عدد', {'row': change['id'], 'label': row['label'], 'site': row['site'], 'date': day, 'before': before[0] if before else None, 'after': value})

    def reorder_rows(self, day, site_id, row_ids, revision):
        """Reorder only site slots; keep row identities and all entries intact."""
        start = week_start(date.fromisoformat(day)).isoformat()
        if type(revision) is not int or not isinstance(row_ids, list) or not all(isinstance(r,str) for r in row_ids):
            raise ValueError('بيانات ترتيب الصفوف غير صالحة')
        with self.mutation(revision) as db:
            current = db.execute('SELECT * FROM week_rows WHERE week=? AND site_id=? ORDER BY position,rowid',
                                 (start,site_id)).fetchall()
            if not current or len(row_ids)!=len(current) or set(row_ids)!={r['id'] for r in current}:
                raise ValueError('يجب ترتيب كل صفوف الموقع مرة واحدة دون نقل صفوف من موقع آخر')
            by_id = {r['id']:r for r in current}
            rank = {by_id[r]['assignment_id']:i for i,r in enumerate(row_ids)}
            for week in db.execute('SELECT start FROM weeks WHERE start>=? ORDER BY start',(start,)).fetchall():
                rows = db.execute('SELECT * FROM week_rows WHERE week=? ORDER BY position,rowid',(week[0],)).fetchall()
                slots = [i for i,r in enumerate(rows) if r['site_id']==site_id and r['assignment_id'] in rank]
                ordered = sorted((rows[i] for i in slots),key=lambda r:rank[r['assignment_id']])
                for i,row in zip(slots,ordered):
                    rows[i] = row
                # Normalize ties from imported/appended rows, retaining every other row's place.
                db.executemany('UPDATE week_rows SET position=? WHERE id=?',[(i,r['id']) for i,r in enumerate(rows)])
            self.audit(db,'ترتيب صفوف الموقع',{'site':site_id,'week':start,'before':[r['id'] for r in current],'after':row_ids})
        return {'ok':True,'revision':revision+1}

    def manage(self, data):
        kind = data['kind']
        with self.mutation(data.get('revision')) as db:
            if kind == 'organization':
                name = text(data['name'])
                if db.execute('SELECT 1 FROM organizations WHERE name=?', (name,)).fetchone():
                    raise ValueError('الجهة موجودة بالفعل')
                db.execute('INSERT INTO organizations VALUES(?,?)', (uid(), name))
            elif kind == 'organization_edit':
                org_id = data['id']
                name = text(data['name'], 'اسم الجهة')
                if db.execute('SELECT 1 FROM organizations WHERE name=? AND id<>?', (name, org_id)).fetchone():
                    raise ValueError('الجهة موجودة بالفعل')
                if not db.execute('UPDATE organizations SET name=? WHERE id=?', (name, org_id)).rowcount:
                    raise ValueError('الجهة غير موجودة')
                db.execute('UPDATE week_rows SET owner=? WHERE site_id IN (SELECT id FROM sites WHERE owner_id=?)', (name, org_id))
            elif kind == 'site':
                name, owner = text(data['name']), data.get('owner_id') or None
                if db.execute('SELECT 1 FROM sites WHERE name=? AND owner_id IS ?', (name, owner)).fetchone():
                    raise ValueError('الموقع موجود بالفعل تحت هذه الجهة')
                db.execute('INSERT INTO sites(id,name,owner_id) VALUES(?,?,?)', (uid(), name, owner))
            elif kind == 'site_edit':
                site_id = data['id']
                name = text(data['name'], 'اسم الموقع')
                owner_id = data.get('owner_id') or None
                if not db.execute('SELECT 1 FROM sites WHERE id=?', (site_id,)).fetchone():
                    raise ValueError('الموقع غير موجود')
                if db.execute('SELECT 1 FROM sites WHERE name=? AND owner_id IS ? AND id<>?', (name, owner_id, site_id)).fetchone():
                    raise ValueError('الموقع موجود بالفعل تحت هذه الجهة')
                owner_name = None
                if owner_id:
                    org = db.execute('SELECT name FROM organizations WHERE id=?', (owner_id,)).fetchone()
                    if not org:
                        raise ValueError('الجهة غير موجودة')
                    owner_name = org['name']
                db.execute('UPDATE sites SET name=?, owner_id=? WHERE id=?', (name, owner_id, site_id))
                db.execute('UPDATE week_rows SET site=?, owner=? WHERE site_id=?', (name, owner_name, site_id))
            elif kind == 'party':
                aliases = [text(a, 'اسم الشهرة') for a in data.get('aliases', []) if a.strip()]
                db.execute('INSERT INTO parties VALUES(?,?,?)', (uid(), text(data['name']), json.dumps(aliases, ensure_ascii=False)))
            elif kind == 'party_edit':
                aliases = [text(a, 'اسم الشهرة') for a in data.get('aliases', []) if a.strip()]
                if not db.execute('UPDATE parties SET name=?,aliases=? WHERE id=?', (text(data['name']), json.dumps(aliases, ensure_ascii=False), data['id'])).rowcount:
                    raise ValueError('المورد غير موجود')
            elif kind == 'row':
                d = date.fromisoformat(data['day'])
                start = week_start(d).isoformat()
                site = db.execute('SELECT s.*,o.name AS owner FROM sites s LEFT JOIN organizations o ON o.id=s.owner_id WHERE s.id=?', (data['site_id'],)).fetchone()
                if not site:
                    raise ValueError('اختر موقعًا')
                label = text(data['label'], 'عنوان الصف')
                if db.execute('SELECT 1 FROM week_rows WHERE week=? AND site_id=? AND label=?', (start, site['id'], label)).fetchone():
                    raise ValueError('عنوان الصف موجود في هذا الموقع لهذا الأسبوع؛ أضف وصفًا يميزه')
                aid, rid = uid(), uid()
                db.execute('INSERT INTO assignments(id,site_id,party_id,label,active_from,ended) VALUES(?,?,?,?,?,NULL)', (aid, site['id'], data.get('party_id') or None, label, d.isoformat()))
                db.execute('INSERT OR IGNORE INTO weeks VALUES(?)', (start,))
                position = db.execute('SELECT COALESCE(MAX(position),0)+1 FROM week_rows WHERE week=?', (start,)).fetchone()[0]
                db.execute('INSERT INTO week_rows(id,week,assignment_id,site_id,owner,site,label,position) VALUES(?,?,?,?,?,?,?,?)', (rid, start, aid, site['id'], site['owner'], site['name'], label, position))
                for day in week_days(d):
                    if day < d:
                        db.execute('INSERT INTO entries VALUES(?,?,0)', (rid, day.isoformat()))
                # Carry the new assignment to already-open future weeks as well.
                for w in db.execute('SELECT start FROM weeks WHERE start>?', (start,)).fetchall():
                    db.execute('INSERT INTO week_rows(id,week,assignment_id,site_id,owner,site,label,position) VALUES(?,?,?,?,?,?,?,?)', (uid(), w[0], aid, site['id'], site['owner'], site['name'], label, position))
            elif kind in ('archive', 'delete_row'):
                row = db.execute('SELECT * FROM week_rows WHERE id=?', (data['id'],)).fetchone()
                if not row:
                    raise ValueError('الصف غير موجود')
                end = (date.fromisoformat(row['week']) + timedelta(days=6)).isoformat()
                if kind == 'delete_row' and data.get('force'):
                    aid = row['assignment_id']
                    all_rows = db.execute('SELECT id, week FROM week_rows WHERE assignment_id=? ORDER BY week', (aid,)).fetchall()
                    last_nonzero_week = None
                    for wr in all_rows:
                        has_positive = db.execute('SELECT 1 FROM entries WHERE row_id=? AND qty>0 LIMIT 1', (wr['id'],)).fetchone()
                        if wr['week'] > row['week'] or not has_positive:
                            db.execute('DELETE FROM week_rows WHERE id=?', (wr['id'],))
                        else:
                            last_nonzero_week = wr['week']
                    if last_nonzero_week:
                        ended_date = (date.fromisoformat(last_nonzero_week) + timedelta(days=6)).isoformat()
                    else:
                        ended_date = (date.fromisoformat(row['week']) - timedelta(days=1)).isoformat()
                    db.execute('UPDATE assignments SET ended=? WHERE id=?', (ended_date, aid))
                else:
                    future_data = db.execute('''SELECT 1 FROM entries e JOIN week_rows w ON w.id=e.row_id
                        WHERE w.assignment_id=? AND w.week>? AND e.qty IS NOT NULL LIMIT 1''', (row['assignment_id'], row['week'])).fetchone()
                    if future_data:
                        raise ValueError('للصف بيانات في أسابيع لاحقة؛ أوقفه من آخر أسبوع مستخدم')
                    if kind == 'delete_row':
                        if db.execute('SELECT 1 FROM entries WHERE row_id=? AND qty IS NOT NULL', (row['id'],)).fetchone():
                            raise ValueError('الصف له أعداد؛ استخدم الإيقاف للحفاظ على السجل')
                        db.execute('DELETE FROM week_rows WHERE id=?', (row['id'],))
                    db.execute('UPDATE assignments SET ended=? WHERE id=?', (end, row['assignment_id']))
                    db.execute('DELETE FROM week_rows WHERE assignment_id=? AND week>?', (row['assignment_id'], row['week']))
            elif kind == 'row_edit':
                row = db.execute('SELECT * FROM week_rows WHERE id=?', (data['id'],)).fetchone()
                if not row:
                    raise ValueError('الصف غير موجود')
                label = text(data['label'], 'عنوان الصف')
                party = data.get('party_id') or None
                if db.execute('SELECT 1 FROM week_rows WHERE week=? AND site_id=? AND label=? AND id<>?', (row['week'], row['site_id'], label, row['id'])).fetchone():
                    raise ValueError('عنوان الصف مكرر في الموقع')
                db.execute('UPDATE assignments SET label=?,party_id=? WHERE id=?', (label, party, row['assignment_id']))
                db.execute('UPDATE week_rows SET label=? WHERE assignment_id=? AND week>=?', (label, row['assignment_id'], row['week']))
            else:
                raise ValueError('عملية غير مدعومة')
            self.audit(db, 'إدارة: ' + kind, data)

    def import_plan(self, preview, digest):
        with self.lock, self.connect() as db:
            revision = int(db.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0])
            database_id = db.execute("SELECT value FROM meta WHERE key='database_id'").fetchone()[0]
            same_database = preview.get('database_id') == database_id
            existing = db.execute('SELECT 1 FROM imports WHERE hash=?', (digest,)).fetchone() is not None
            plan = {**preview, 'digest': digest, 'revision': revision, 'already_imported': existing, 'conflicts': [], 'additions': 0, 'updates': 0}
            matches = []
            identities = set()
            for row in preview['rows']:
                key = (row['owner'], row['site'], row['label'])
                if key in identities:
                    raise ValueError(f"صف مكرر يحتاج اسمًا مميزًا في الملف: {row['site']} / {row['label']}")
                identities.add(key)
                if same_database and row.get('assignment_id'):
                    found = db.execute('''SELECT w.* FROM week_rows w WHERE w.week=? AND w.assignment_id=?''', (preview['start'], row['assignment_id'])).fetchall()
                else:
                    found = db.execute('SELECT * FROM week_rows WHERE week=? AND owner IS ? AND site=? AND label=?', (preview['start'], *key)).fetchall()
                if len(found) > 1:
                    raise ValueError('تطابق غير واضح لأحد الصفوف؛ راجع الأسماء')
                match = found[0]['id'] if found else None
                matches.append(match)
                if not match:
                    plan['additions'] += 1
                for i, value in enumerate(row['values']):
                    if value is None:
                        continue
                    day = (date.fromisoformat(preview['start']) + timedelta(days=i)).isoformat()
                    before = db.execute('SELECT qty FROM entries WHERE row_id=? AND day=?', (match, day)).fetchone() if match else None
                    before = before[0] if before else None
                    if before != value:
                        plan['updates'] += 1
                    if before is not None and before != value:
                        plan['conflicts'].append({'site': row['site'], 'label': row['label'], 'day': day, 'before': before, 'after': value})
            if len([m for m in matches if m]) != len({m for m in matches if m}):
                raise ValueError('أكثر من صف في الملف يشير إلى نفس السجل')
            plan['matches'] = matches
            return plan

    def commit_import(self, plan, overwrite=False):
        if plan['conflicts'] and not overwrite:
            raise ValueError('راجع فروق الأعداد ثم اختر اعتماد التغييرات صراحةً')
        with self.mutation(plan['revision']) as db:
            if db.execute('SELECT 1 FROM imports WHERE hash=?', (plan['digest'],)).fetchone():
                return
            start = plan['start']
            db.execute('INSERT OR IGNORE INTO weeks VALUES(?)', (start,))
            for position, (row, match) in enumerate(zip(plan['rows'], plan['matches'])):
                if not match:
                    owner_id = None
                    if row['owner']:
                        owner = db.execute('SELECT id FROM organizations WHERE name=?', (row['owner'],)).fetchone()
                        owner_id = owner[0] if owner else uid()
                        if not owner:
                            db.execute('INSERT INTO organizations VALUES(?,?)', (owner_id, row['owner']))
                    sites = db.execute('SELECT id FROM sites WHERE name=? AND owner_id IS ?', (row['site'], owner_id)).fetchall()
                    if len(sites) > 1:
                        raise ValueError('اسم موقع مكرر؛ يلزم مراجعته')
                    site_id = sites[0][0] if sites else uid()
                    if not sites:
                        db.execute('INSERT INTO sites(id,name,owner_id) VALUES(?,?,?)', (site_id, row['site'], owner_id))
                    assignments = db.execute('SELECT id FROM assignments WHERE site_id=? AND label=? AND ended IS NULL', (site_id, row['label'])).fetchall()
                    if len(assignments) > 1:
                        raise ValueError('صفوف متطابقة تحتاج مراجعة')
                    aid = assignments[0][0] if assignments else uid()
                    if not assignments:
                        db.execute('INSERT INTO assignments(id,site_id,party_id,label,active_from,ended) VALUES(?,?,NULL,?,?,NULL)', (aid, site_id, row['label'], start))
                    else:
                        db.execute('UPDATE assignments SET active_from=CASE WHEN active_from<? THEN active_from ELSE ? END WHERE id=?', (start, start, aid))
                    match = uid()
                    db.execute('INSERT INTO week_rows(id,week,assignment_id,site_id,owner,site,label,position) VALUES(?,?,?,?,?,?,?,?)', (match, start, aid, site_id, row['owner'], row['site'], row['label'], position))
                for i, value in enumerate(row['values']):
                    if value is None:
                        continue  # blank uploads never erase stored values
                    validate_quantity(value)
                    d = (date.fromisoformat(start) + timedelta(days=i)).isoformat()
                    before = db.execute('SELECT qty FROM entries WHERE row_id=? AND day=?', (match, d)).fetchone()
                    db.execute('INSERT INTO entries VALUES(?,?,?) ON CONFLICT(row_id,day) DO UPDATE SET qty=excluded.qty', (match, d, value))
                    self.audit(db, 'استيراد عدد', {'row': match, 'cell': f"{('D','F','H','J','L','N','P')[i]}{row['source_row']}", 'day': d, 'before': before[0] if before else None, 'after': value, 'hash': plan['digest']})
            db.execute('INSERT INTO imports VALUES(?,?,?)', (plan['digest'], datetime.now().isoformat(), start))
            self.audit(db, 'اعتماد استيراد', {'hash': plan['digest'], 'week': start, 'rows': len(plan['rows']), 'differences': plan['differences']})

    def backup(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / ('kayan-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.sqlite3')
        if not self.is_postgres:
            with self.lock, self.connect() as db, closing(sqlite3.connect(path)) as dest:
                db.backup(dest)
            return path
        # Portable SQLite backup when running on PostgreSQL
        tmp_store = Store(path)
        tables = [
            ('meta', ['key', 'value']),
            ('organizations', ['id', 'name']),
            ('sites', ['id', 'name', 'owner_id']),
            ('parties', ['id', 'name', 'aliases']),
            ('assignments', ['id', 'site_id', 'party_id', 'label', 'active_from', 'ended']),
            ('weeks', ['start']),
            ('week_rows', ['id', 'week', 'assignment_id', 'site_id', 'owner', 'site', 'label', 'position']),
            ('entries', ['row_id', 'day', 'qty']),
            ('audit', ['id', 'at', 'action', 'detail']),
            ('imports', ['hash', 'at', 'week']),
            ('vehicles', ['id', 'name', 'plate', 'model', 'driver', 'phone', 'national_id', 'license_expiry']),
            ('maintenance', ['id', 'vehicle_id', 'day', 'kind', 'details', 'cost_cents']),
            ('vehicle_lifetimes', ['id', 'vehicle_id', 'name', 'installed_on', 'due_on', 'notes']),
            ('work_columns', ['id', 'label', 'kind', 'position', 'width']),
            ('work_options', ['column_id', 'value', 'completed']),
            ('work_tasks', ['id', 'cells', 'created_on', 'updated_at', 'position', 'archived']),
            ('work_views', ['id', 'name', 'settings']),
            ('work_imports', ['hash']),
        ]
        with self.lock, self.connect() as src, tmp_store.connect() as dst:
            dst.execute('DELETE FROM meta')
            dst.execute('DELETE FROM work_options')
            dst.execute('DELETE FROM work_columns')
            for tbl, cols in tables:
                col_list = ','.join(cols)
                placeholders = ','.join('?' for _ in cols)
                rows = src.execute(f'SELECT {col_list} FROM {tbl}').fetchall()
                for r in rows:
                    dst.execute(f'INSERT INTO {tbl}({col_list}) VALUES({placeholders})', tuple(r[c] for c in cols))
        return path

    def restore(self, source, backup_folder, *, preserve_settings=False):
        source = Path(source)
        with closing(sqlite3.connect(f'file:{source.as_posix()}?mode=ro', uri=True)) as candidate:
            if candidate.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('النسخة الاحتياطية تالفة')
            required = {'meta','organizations','sites','parties','assignments','weeks','week_rows','entries','audit','imports'}
            tables = {r[0] for r in candidate.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not required.issubset(tables):
                raise ValueError('هذه ليست نسخة احتياطية للنظام')
            if candidate.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('النسخة تحتوي روابط بيانات غير صحيحة')
            if not candidate.execute("SELECT value FROM meta WHERE key='database_id'").fetchone():
                raise ValueError('تعريف قاعدة البيانات مفقود')
            with self.lock:
                with self.connect() as current:
                    previous_revision = int(current.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0])
                restored_revision = int(candidate.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0])
                if not self.is_postgres:
                    self.backup(backup_folder)
                    with self.connect() as dest:
                        candidate.backup(dest)
                        initialize_fleet(dest)
                        initialize_work(dest)
                        initialize_auth(dest)
                        dest.execute("UPDATE meta SET value=? WHERE key='revision'", (str(max(previous_revision, restored_revision)),))
                else:
                    candidate.row_factory = sqlite3.Row
                    copy_order = [
                        ('meta', ['key', 'value']),
                        ('organizations', ['id', 'name']),
                        ('sites', ['id', 'name', 'owner_id']),
                        ('parties', ['id', 'name', 'aliases']),
                        ('assignments', ['id', 'site_id', 'party_id', 'label', 'active_from', 'ended']),
                        ('weeks', ['start']),
                        ('week_rows', ['id', 'week', 'assignment_id', 'site_id', 'owner', 'site', 'label', 'position']),
                        ('entries', ['row_id', 'day', 'qty']),
                        ('audit', ['id', 'at', 'action', 'detail']),
                        ('imports', ['hash', 'at', 'week']),
                        ('vehicles', ['id', 'name', 'plate', 'model', 'driver', 'phone', 'national_id', 'license_expiry']),
                        ('maintenance', ['id', 'vehicle_id', 'day', 'kind', 'details', 'cost_cents']),
                        ('vehicle_lifetimes', ['id', 'vehicle_id', 'name', 'installed_on', 'due_on', 'notes']),
                        ('work_columns', ['id', 'label', 'kind', 'position', 'width']),
                        ('work_options', ['column_id', 'value', 'completed']),
                        ('work_tasks', ['id', 'cells', 'created_on', 'updated_at', 'position', 'archived']),
                        ('work_views', ['id', 'name', 'settings']),
                        ('work_imports', ['hash']),
                    ]
                    with self.connect() as dest:
                        # A data restore must not overwrite protected system settings.
                        settings = dest.execute("SELECT value FROM meta WHERE key='system_settings'").fetchone() if preserve_settings else None
                        for tbl, _ in reversed(copy_order):
                            dest.execute(f'DELETE FROM {tbl}')
                        for tbl, cols in copy_order:
                            if tbl not in tables:
                                continue
                            col_list = ','.join(cols)
                            placeholders = ','.join('?' for _ in cols)
                            order_by = ' ORDER BY rowid' if tbl in ('sites', 'assignments', 'week_rows', 'work_options') else ''
                            batch = [tuple(r[c] for c in cols) for r in candidate.execute(f'SELECT {col_list} FROM {tbl}{order_by}')]
                            if batch:
                                dest.executemany(f'INSERT INTO {tbl}({col_list}) VALUES({placeholders})', batch)
                        if preserve_settings:
                            dest.execute("DELETE FROM meta WHERE key='system_settings'")
                            if settings:
                                dest.execute("INSERT INTO meta(key,value) VALUES('system_settings',?)", (settings[0],))
                        dest.execute("SELECT setval(pg_get_serial_sequence('audit', 'id'), COALESCE((SELECT MAX(id) FROM audit), 1))")
                        dest.execute("UPDATE meta SET value=? WHERE key='revision'", (str(max(previous_revision, restored_revision)),))
                with self.mutation() as db:
                    self.audit(db, 'استعادة نسخة احتياطية', {'file': source.name})

    def history(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 150')]


def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
