"""Local SQLite storage. Every mutation is atomic and audited."""
from contextlib import contextmanager, closing
from datetime import date, datetime, timedelta
from pathlib import Path
import hashlib
import json
import sqlite3
import threading
import uuid
from core.domain import week_start, week_days, validate_quantity


def uid():
    return uuid.uuid4().hex


def text(value, title='الاسم'):
    if not isinstance(value, str) or not value.strip() or len(value) > 240:
        raise ValueError(f'{title} مطلوب وبحد أقصى 240 حرفًا')
    return value.strip()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as db:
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

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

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
            db.execute('INSERT OR IGNORE INTO weeks VALUES(?)', (start,))
            for i, row in enumerate(db.execute('''SELECT a.*,s.name AS site,o.name AS owner FROM assignments a
               JOIN sites s ON s.id=a.site_id LEFT JOIN organizations o ON o.id=s.owner_id
               WHERE a.active_from<=? AND (a.ended IS NULL OR a.ended>=?) ORDER BY a.rowid''', (end, start))):
                row_id = uid()
                db.execute('INSERT OR IGNORE INTO week_rows VALUES(?,?,?,?,?,?,?,?)',
                           (row_id, start, row['id'], row['site_id'], row['owner'], row['site'], row['label'], i))
                for d in week_days(date.fromisoformat(start)):
                    if d.isoformat() < row['active_from']:
                        db.execute('INSERT OR IGNORE INTO entries VALUES(?,?,0)', (row_id, d.isoformat()))
            self.audit(db, 'إنشاء أسبوع', {'start': start})
        return start

    def snapshot(self, day):
        start = self.ensure_week(day)
        with self.lock, self.connect() as db:
            rows = []
            for r in db.execute('''SELECT w.*,a.party_id,a.ended,p.name AS party,p.aliases FROM week_rows w
                JOIN assignments a ON a.id=w.assignment_id LEFT JOIN parties p ON p.id=a.party_id
                WHERE week=? ORDER BY position,w.rowid''', (start,)):
                item = dict(r)
                item['aliases'] = json.loads(item['aliases'] or '[]')
                values = dict(db.execute('SELECT day,qty FROM entries WHERE row_id=?', (r['id'],)))
                item['values'] = [values.get(d.isoformat()) for d in week_days(date.fromisoformat(start))]
                rows.append(item)
            return {'week': start, 'days': [d.isoformat() for d in week_days(date.fromisoformat(start))],
                    'rows': rows, 'revision': int(db.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0]),
                    'database_id': db.execute("SELECT value FROM meta WHERE key='database_id'").fetchone()[0],
                    'weeks': [r[0] for r in db.execute('SELECT start FROM weeks ORDER BY start DESC')],
                    'sites': [dict(r) for r in db.execute('SELECT s.*,o.name AS owner FROM sites s LEFT JOIN organizations o ON o.id=s.owner_id ORDER BY s.rowid')],
                    'organizations': [dict(r) for r in db.execute('SELECT * FROM organizations ORDER BY name')],
                    'parties': [{**dict(r), 'aliases': json.loads(r['aliases'])} for r in db.execute('SELECT * FROM parties ORDER BY name')]}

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

    def manage(self, data):
        kind = data['kind']
        with self.mutation(data.get('revision')) as db:
            if kind == 'organization':
                db.execute('INSERT INTO organizations VALUES(?,?)', (uid(), text(data['name'])))
            elif kind == 'site':
                name, owner = text(data['name']), data.get('owner_id') or None
                if db.execute('SELECT 1 FROM sites WHERE name=? AND owner_id IS ?', (name, owner)).fetchone():
                    raise ValueError('الموقع موجود بالفعل تحت هذه الجهة')
                db.execute('INSERT INTO sites VALUES(?,?,?)', (uid(), name, owner))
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
                db.execute('INSERT INTO assignments VALUES(?,?,?,?,?,NULL)', (aid, site['id'], data.get('party_id') or None, label, d.isoformat()))
                db.execute('INSERT OR IGNORE INTO weeks VALUES(?)', (start,))
                position = db.execute('SELECT COALESCE(MAX(position),0)+1 FROM week_rows WHERE week=?', (start,)).fetchone()[0]
                db.execute('INSERT INTO week_rows VALUES(?,?,?,?,?,?,?,?)', (rid, start, aid, site['id'], site['owner'], site['name'], label, position))
                for day in week_days(d):
                    if day < d:
                        db.execute('INSERT INTO entries VALUES(?,?,0)', (rid, day.isoformat()))
                # Carry the new assignment to already-open future weeks as well.
                for w in db.execute('SELECT start FROM weeks WHERE start>?', (start,)).fetchall():
                    db.execute('INSERT INTO week_rows VALUES(?,?,?,?,?,?,?,?)', (uid(), w[0], aid, site['id'], site['owner'], site['name'], label, position))
            elif kind in ('archive', 'delete_row'):
                row = db.execute('SELECT * FROM week_rows WHERE id=?', (data['id'],)).fetchone()
                if not row:
                    raise ValueError('الصف غير موجود')
                end = (date.fromisoformat(row['week']) + timedelta(days=6)).isoformat()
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
                        db.execute('INSERT INTO sites VALUES(?,?,?)', (site_id, row['site'], owner_id))
                    assignments = db.execute('SELECT id FROM assignments WHERE site_id=? AND label=? AND ended IS NULL', (site_id, row['label'])).fetchall()
                    if len(assignments) > 1:
                        raise ValueError('صفوف متطابقة تحتاج مراجعة')
                    aid = assignments[0][0] if assignments else uid()
                    if not assignments:
                        db.execute('INSERT INTO assignments VALUES(?,?,NULL,?,?,NULL)', (aid, site_id, row['label'], start))
                    else:
                        db.execute('UPDATE assignments SET active_from=MIN(active_from,?) WHERE id=?', (start, aid))
                    match = uid()
                    db.execute('INSERT INTO week_rows VALUES(?,?,?,?,?,?,?,?)', (match, start, aid, site_id, row['owner'], row['site'], row['label'], position))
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
        with self.lock, self.connect() as db, closing(sqlite3.connect(path)) as dest:
            db.backup(dest)
        return path

    def restore(self, source, backup_folder):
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
                self.backup(backup_folder)
                with self.connect() as dest:
                    candidate.backup(dest)
                    dest.execute("UPDATE meta SET value=? WHERE key='revision'", (str(max(previous_revision, restored_revision)),))
                with self.mutation() as db:
                    self.audit(db, 'استعادة نسخة احتياطية', {'file': source.name})

    def history(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 150')]


def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
