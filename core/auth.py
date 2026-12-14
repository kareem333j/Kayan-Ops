"""Authentication, role levels, and granular permissions (SQLite & PostgreSQL)."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import secrets
import uuid

PERMISSIONS = {
    'sites:read': 'عرض قوة المواقع',
    'sites:write': 'تسجيل وتعديل أعداد قوة المواقع',
    'sites:manage': 'إدارة الجهات والمواقع والصفوف والاستيراد',
    'sites:export': 'تصدير تقارير قوة المواقع (Excel / PDF)',
    'fleet:read': 'عرض السيارات والصيانة',
    'fleet:write': 'إضافة وتعديل السيارات والصيانة',
    'fleet:export': 'تصدير تقارير السيارات',
    'works:read': 'عرض جدول الأعمال والمتابعة',
    'works:write': 'تعديل جدول الأعمال والمتابعة',
    'works:export': 'تصدير جدول الأعمال',
    'reports:create': 'إصدار تقارير الأعمال اليومية بالصور',
    'history:read': 'عرض سجل التعديلات',
    'backup:manage': 'تنزيل واستعادة النسخ الاحتياطية',
    'users:manage': 'إدارة المستخدمين ومستويات الصلاحيات',
}

PAGES_CATALOG = {
    'sites': 'قوة المواقع والمعدات',
    'works': 'جدول الأعمال والمتابعة',
    'fleet': 'السيارات والصيانة',
    'site_reports': 'تقرير أعمال موقع',
    'history': 'سجل التعديلات',
}

DEFAULT_SETTINGS = {
    'maintenance_mode': False,
    'maintenance_message': 'النظام متوقف حاليًا للصيانة والتحديث من قِبل الإدارة. يرجى المحاولة لاحقًا.',
    'read_only_mode': False,
    'allow_exports': True,
    'allow_site_reports': True,
    'system_notice': '',
    'hidden_pages_by_role': {},
    'hidden_pages_by_user': {},
    'hidden_page_message': 'هذه الصفحة غير متاحة لحسابك حاليًا. تواصل مع مدير النظام.',
}

DEFAULT_ROLES = [
    ('admin', 'مدير النظام', 100, ['*']),
    ('manager', 'مدير تشغيل', 70, [
        'sites:read', 'sites:write', 'sites:manage', 'sites:export',
        'fleet:read', 'fleet:write', 'fleet:export',
        'works:read', 'works:write', 'works:export',
        'reports:create', 'history:read',
    ]),
    ('editor', 'مسجل بيانات', 40, [
        'sites:read', 'sites:write', 'sites:export',
        'fleet:read', 'fleet:write',
        'works:read', 'works:write',
        'reports:create',
    ]),
    ('viewer', 'مطلع فقط', 10, [
        'sites:read', 'sites:export',
        'fleet:read', 'fleet:export',
        'works:read', 'works:export',
    ]),
]


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def hash_password(password):
    if not isinstance(password, str) or len(password) < 4:
        raise ValueError('كلمة المرور يجب أن تكون 4 أحرف على الأقل')
    salt = secrets.token_bytes(16)
    iterations = 200_000
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return f'pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}'


def verify_password(password, stored):
    try:
        scheme, iters, salt_hex, digest_hex = stored.split('$', 3)
        if scheme != 'pbkdf2_sha256':
            return False
        calc = hashlib.pbkdf2_hmac(
            'sha256',
            (password or '').encode('utf-8'),
            bytes.fromhex(salt_hex),
            int(iters),
        )
        return hmac.compare_digest(calc.hex(), digest_hex)
    except Exception:
        return False


def _token_hash(raw_token):
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def initialize(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS roles(
      id TEXT PRIMARY KEY,
      label TEXT NOT NULL,
      level INTEGER NOT NULL,
      permissions TEXT NOT NULL DEFAULT '[]'
    );
    CREATE TABLE IF NOT EXISTS users(
      id TEXT PRIMARY KEY,
      username TEXT NOT NULL UNIQUE,
      display_name TEXT NOT NULL,
      password_hash TEXT NOT NULL,
      role_id TEXT NOT NULL REFERENCES roles(id),
      extra_permissions TEXT NOT NULL DEFAULT '[]',
      denied_permissions TEXT NOT NULL DEFAULT '[]',
      active INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sessions(
      token_hash TEXT PRIMARY KEY,
      user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      csrf_token TEXT NOT NULL,
      expires_at TEXT NOT NULL,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS temp_store(
      id TEXT PRIMARY KEY,
      kind TEXT NOT NULL,
      payload TEXT NOT NULL,
      expires_at TEXT NOT NULL
    );
    ''')
    for role_id, label, level, perms in DEFAULT_ROLES:
        db.execute(
            'INSERT OR IGNORE INTO roles(id, label, level, permissions) VALUES(?,?,?,?)',
            (role_id, label, level, json.dumps(perms, ensure_ascii=False)),
        )
    if not db.execute('SELECT 1 FROM users LIMIT 1').fetchone():
        username = os.environ.get('KAYAN_ADMIN_USER', 'admin').strip() or 'admin'
        password = os.environ.get('KAYAN_ADMIN_PASS', 'Kayan@2026')
        db.execute(
            'INSERT INTO users(id, username, display_name, password_hash, role_id, extra_permissions, denied_permissions, active, created_at) VALUES(?,?,?,?,?,?,?,?,?)',
            (uuid.uuid4().hex, username, 'مدير النظام', hash_password(password), 'admin', '[]', '[]', 1, _now_iso()),
        )


# This grant is personal. Role wildcards and the general permission editor
# cannot assign it. Legacy administrators keep access until explicitly changed.
MAINTENANCE = 'maintenance:manage'
MAINTENANCE_FIELDS = ('maintenance_mode', 'maintenance_message')


def _maintenance_grant(row):
    denied = json.loads(row['denied_permissions'] or '[]')
    extra = json.loads(row['extra_permissions'] or '[]')
    if MAINTENANCE in denied:
        return False
    if MAINTENANCE in extra:
        return True
    return row['role_id'] == 'admin' and '*' not in denied and 'users:manage' not in denied


def can_maintain(user):
    return bool(user and user.get('can_manage_maintenance'))


def visible_settings(settings, user):
    return {k: v for k, v in settings.items() if k not in MAINTENANCE_FIELDS or can_maintain(user)}


def compute_permissions(role_perms, extra_perms, denied_perms):
    role_set = set(role_perms or [])
    extra_set = set(extra_perms or [])
    denied_set = set(denied_perms or []) - {MAINTENANCE}
    # '*' in the deny list opts out of all inherited role grants.
    if '*' in denied_set:
        role_set = set()
    if '*' in role_set and not denied_set:
        return ['*']
    inherited = set(PERMISSIONS) if '*' in role_set else role_set
    effective = ((inherited | extra_set) & set(PERMISSIONS)) - denied_set
    for section in ('sites', 'works', 'fleet'):
        if section + ':read' not in effective:
            effective = {p for p in effective if not p.startswith(section + ':')}
    return sorted(effective)


def has_permission(user, perm):
    if perm == MAINTENANCE:
        return can_maintain(user)
    if not user:
        return False
    perms = user.get('permissions') or []
    return '*' in perms or perm in perms


def login(store, username, password):
    uname = (username or '').strip().lower()
    if not uname or not password:
        raise ValueError('أدخل اسم المستخدم وكلمة المرور')
    with store.lock, store.connect() as db:
        row = db.execute(
            '''SELECT u.*, r.label AS role_label, r.level AS role_level, r.permissions AS role_permissions
               FROM users u JOIN roles r ON r.id = u.role_id
               WHERE LOWER(u.username) = ?''',
            (uname,),
        ).fetchone()
        if not row or not verify_password(password, row['password_hash']):
            raise ValueError('اسم المستخدم أو كلمة المرور غير صحيحة')
        if not row['active']:
            raise ValueError('تم تعطيل هذا الحساب؛ تواصل مع مدير النظام')
        settings = _read_settings(db)
        if settings.get('maintenance_mode') and not _maintenance_grant(row):
            raise ValueError(settings.get('maintenance_message') or DEFAULT_SETTINGS['maintenance_message'])
        raw_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(24)
        now = _now_iso()
        expires = (datetime.now(timezone.utc) + timedelta(days=14)).isoformat(timespec='seconds')
        db.execute('DELETE FROM sessions WHERE expires_at <= ?', (now,))
        db.execute(
            'INSERT INTO sessions(token_hash, user_id, csrf_token, expires_at, created_at) VALUES(?,?,?,?,?)',
            (_token_hash(raw_token), row['id'], csrf_token, expires, now),
        )
        perms = compute_permissions(
            json.loads(row['role_permissions'] or '[]'),
            json.loads(row['extra_permissions'] or '[]'),
            json.loads(row['denied_permissions'] or '[]'),
        )
        user_info = {
            'id': row['id'],
            'username': row['username'],
            'display_name': row['display_name'],
            'role_id': row['role_id'],
            'role_label': row['role_label'],
            'role_level': row['role_level'],
            'permissions': perms,
            'can_manage_maintenance': _maintenance_grant(row),
            'csrf_token': csrf_token,
        }
        return raw_token, user_info


def resolve_session(store, raw_token, *, request=None):
    if not raw_token:
        return None
    now = _now_iso()
    with store.reader() as db:
        row = db.execute(
            '''SELECT s.csrf_token, s.expires_at,
                      (SELECT value FROM meta WHERE key='system_settings') AS system_settings,
                      u.id, u.username, u.display_name, u.role_id, u.extra_permissions, u.denied_permissions, u.active,
                      r.label AS role_label, r.level AS role_level, r.permissions AS role_permissions
               FROM sessions s
               JOIN users u ON u.id = s.user_id
               JOIN roles r ON r.id = u.role_id
               WHERE s.token_hash = ?''',
            (_token_hash(raw_token),),
        ).fetchone()
        if row and request is not None:
            request['kayan.settings'] = _parse_settings(row['system_settings'])
        if not row or not row['active'] or row['expires_at'] <= now:
            return None
        perms = compute_permissions(
            json.loads(row['role_permissions'] or '[]'),
            json.loads(row['extra_permissions'] or '[]'),
            json.loads(row['denied_permissions'] or '[]'),
        )
        return {
            'id': row['id'],
            'username': row['username'],
            'display_name': row['display_name'],
            'role_id': row['role_id'],
            'role_label': row['role_label'],
            'role_level': row['role_level'],
            'permissions': perms,
            'can_manage_maintenance': _maintenance_grant(row),
            'csrf_token': row['csrf_token'],
        }


def logout(store, raw_token):
    if not raw_token:
        return
    with store.lock, store.connect() as db:
        db.execute('DELETE FROM sessions WHERE token_hash = ?', (_token_hash(raw_token),))


def snapshot(store, *, actor=None):
    with store.lock, store.connect() as db:
        roles = [
            {
                'id': r['id'],
                'label': r['label'],
                'level': r['level'],
                'permissions': json.loads(r['permissions'] or '[]'),
            }
            for r in db.execute('SELECT * FROM roles ORDER BY level DESC, id').fetchall()
        ]
        users = [
            {
                'id': u['id'],
                'username': u['username'],
                'display_name': u['display_name'],
                'role_id': u['role_id'],
                'role_label': u['role_label'],
                'role_level': u['role_level'],
                'can_manage_maintenance': _maintenance_grant(u),
                'extra_permissions': [k for k in json.loads(u['extra_permissions'] or '[]') if k != MAINTENANCE],
                'denied_permissions': [k for k in json.loads(u['denied_permissions'] or '[]') if k != MAINTENANCE],
                'active': bool(u['active']),
                'created_at': u['created_at'],
            }
            for u in db.execute(
                '''SELECT u.*, r.label AS role_label, r.level AS role_level
                   FROM users u JOIN roles r ON r.id = u.role_id
                   ORDER BY r.level DESC, u.username'''
            ).fetchall()
        ]
        if actor is not None and not can_maintain(actor):
            for account in users:
                account['protected_account'] = account.pop('can_manage_maintenance')
        return {'roles': roles, 'users': users, 'permissions_catalog': PERMISSIONS}


def save_user(store, data, actor=None):
    user_id = (data.get('id') or '').strip()
    username = (data.get('username') or '').strip()
    display_name = (data.get('display_name') or '').strip()
    role_id = (data.get('role_id') or '').strip()
    password = data.get('password') or ''
    active = 1 if data.get('active', True) else 0
    extra = [p for p in (data.get('extra_permissions') or []) if p in PERMISSIONS]
    denied = [p for p in (data.get('denied_permissions') or []) if p in PERMISSIONS]

    if data.get('only_selected') is True:
        denied = ['*']

    if not username or len(username) > 80:
        raise ValueError('اسم المستخدم مطلوب وبحد أقصى 80 حرفًا')
    if not display_name or len(display_name) > 120:
        raise ValueError('الاسم المعروض مطلوب وبحد أقصى 120 حرفًا')

    with store.mutation() as db:
        role = db.execute('SELECT permissions FROM roles WHERE id = ?', (role_id,)).fetchone()
        if not role:
            raise ValueError('مستوى الصلاحية المختار غير موجود')
        if actor and actor.get('id') == user_id:
            effective = compute_permissions(json.loads(role['permissions']), extra, denied)
            if not has_permission({'permissions': effective}, 'users:manage'):
                raise ValueError('لا يمكنك سحب صلاحية إدارة المستخدمين من حسابك')
        current = db.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone() if user_id else None
        previous = bool(current and _maintenance_grant(current))
        grant = data.get('can_manage_maintenance', previous)
        if type(grant) is not bool:
            raise ValueError('قيمة صلاحية الصيانة غير صحيحة')
        if actor is not None and not can_maintain(actor) and (previous or grant):
            raise PermissionError('لا يمكنك تعديل هذا الحساب أو منح هذه الصلاحية')
        if actor and actor['id'] == user_id and previous and not grant:
            raise ValueError('لا يمكنك سحب صلاحية الصيانة من حسابك بنفسك')
        (extra if grant else denied).append(MAINTENANCE)
        dup = db.execute('SELECT id FROM users WHERE LOWER(username) = ?', (username.lower(),)).fetchone()
        if dup and dup['id'] != user_id:
            raise ValueError('اسم المستخدم مستخدم بالفعل')

        if user_id:
            existing = current
            if not existing:
                raise ValueError('المستخدم غير موجود')
            if actor and actor.get('id') == user_id and not active:
                raise ValueError('لا يمكنك تعطيل حسابك الحالي')
            if password:
                pw_hash = hash_password(password)
                db.execute(
                    '''UPDATE users SET username=?, display_name=?, password_hash=?, role_id=?,
                       extra_permissions=?, denied_permissions=?, active=? WHERE id=?''',
                    (username, display_name, pw_hash, role_id,
                     json.dumps(extra, ensure_ascii=False), json.dumps(denied, ensure_ascii=False),
                     active, user_id),
                )
            else:
                db.execute(
                    '''UPDATE users SET username=?, display_name=?, role_id=?,
                       extra_permissions=?, denied_permissions=?, active=? WHERE id=?''',
                    (username, display_name, role_id,
                     json.dumps(extra, ensure_ascii=False), json.dumps(denied, ensure_ascii=False),
                     active, user_id),
                )
            if not active:
                db.execute('DELETE FROM sessions WHERE user_id = ?', (user_id,))
        else:
            pw_hash = hash_password(password)
            user_id = uuid.uuid4().hex
            db.execute(
                '''INSERT INTO users(id, username, display_name, password_hash, role_id, extra_permissions, denied_permissions, active, created_at)
                   VALUES(?,?,?,?,?,?,?,?,?)''',
                (user_id, username, display_name, pw_hash, role_id,
                 json.dumps(extra, ensure_ascii=False), json.dumps(denied, ensure_ascii=False),
                 active, _now_iso()),
            )
        store.audit(db, 'إدارة المستخدمين', {'user_id': user_id, 'username': username, 'role_id': role_id, 'active': bool(active)})
    return {'ok': True, 'id': user_id}


def save_role(store, data):
    role_id = (data.get('id') or '').strip().lower()
    label = (data.get('label') or '').strip()
    try:
        level = int(data.get('level', 10))
    except (TypeError, ValueError):
        raise ValueError('مستوى الدور يجب أن يكون رقمًا صحيحًا') from None
    perms = [p for p in (data.get('permissions') or []) if p == '*' or p in PERMISSIONS]
    if not role_id or not role_id.replace('_', '').replace('-', '').isalnum():
        raise ValueError('معرّف المستوى يجب أن يكون بالإنجليزية بدون مسافات')
    if not label:
        raise ValueError('اسم المستوى مطلوب')
    with store.mutation() as db:
        if db.execute('SELECT 1 FROM roles WHERE id = ?', (role_id,)).fetchone():
            db.execute('UPDATE roles SET label=?, level=?, permissions=? WHERE id=?',
                       (label, level, json.dumps(perms, ensure_ascii=False), role_id))
        else:
            db.execute('INSERT INTO roles(id, label, level, permissions) VALUES(?,?,?,?)',
                       (role_id, label, level, json.dumps(perms, ensure_ascii=False)))
        store.audit(db, 'إدارة مستويات الصلاحيات', {'role_id': role_id, 'label': label, 'level': level})
    return {'ok': True, 'id': role_id}


def temp_put(store, kind, payload, ttl_minutes=60):
    tid = uuid.uuid4().hex
    now = _now_iso()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat(timespec='seconds')
    with store.lock, store.connect() as db:
        db.execute('DELETE FROM temp_store WHERE expires_at <= ?', (now,))
        db.execute(
            'INSERT INTO temp_store(id, kind, payload, expires_at) VALUES(?,?,?,?)',
            (tid, kind, json.dumps(payload, ensure_ascii=False), expires),
        )
    return tid


def temp_get(store, tid, kind=None, delete=False):
    now = _now_iso()
    with store.lock, store.connect() as db:
        row = db.execute('SELECT * FROM temp_store WHERE id = ?', (tid,)).fetchone()
        if not row or row['expires_at'] <= now or (kind and row['kind'] != kind):
            return None
        if delete:
            db.execute('DELETE FROM temp_store WHERE id = ?', (tid,))
        return json.loads(row['payload'])


def _read_settings(db):
    row = db.execute("SELECT value FROM meta WHERE key = 'system_settings'").fetchone()
    return _parse_settings(row['value'] if row else None)


def _parse_settings(value):
    try:
        stored = json.loads(value or '{}')
    except Exception:
        stored = {}
    merged = dict(DEFAULT_SETTINGS)
    for k, v in stored.items():
        if k in DEFAULT_SETTINGS:
            merged[k] = v
    return merged


def get_system_settings(store):
    with store.lock, store.connect() as db:
        return _read_settings(db)


def save_system_settings(store, data, *, actor=None, maintenance_only=False):
    if actor is not None and not can_maintain(actor) and any(k in data for k in MAINTENANCE_FIELDS):
        raise PermissionError('لا تملك صلاحية تعديل وضع الصيانة')
    if 'maintenance_mode' in data and type(data['maintenance_mode']) is not bool:
        raise ValueError('قيمة وضع الصيانة غير صحيحة')
    clean = dict(DEFAULT_SETTINGS)
    clean['maintenance_mode'] = bool(data.get('maintenance_mode'))
    clean['maintenance_message'] = str(data.get('maintenance_message') or DEFAULT_SETTINGS['maintenance_message']).strip()[:500]
    clean['read_only_mode'] = bool(data.get('read_only_mode'))
    clean['allow_exports'] = bool(data.get('allow_exports', True))
    clean['allow_site_reports'] = bool(data.get('allow_site_reports', True))
    clean['system_notice'] = str(data.get('system_notice') or '').strip()[:500]
    clean['hidden_page_message'] = str(data.get('hidden_page_message') or DEFAULT_SETTINGS['hidden_page_message']).strip()[:500]

    by_role = {}
    for role_id, pages in (data.get('hidden_pages_by_role') or {}).items():
        if role_id == 'admin':
            continue
        valid = [p for p in (pages or []) if p in PAGES_CATALOG]
        if valid:
            by_role[str(role_id)] = valid
    clean['hidden_pages_by_role'] = by_role

    by_user = {}
    for user_id, pages in (data.get('hidden_pages_by_user') or {}).items():
        valid = [p for p in (pages or []) if p in PAGES_CATALOG]
        if valid:
            by_user[str(user_id)] = valid
    clean['hidden_pages_by_user'] = by_user

    with store.mutation() as db:
        current = _read_settings(db)
        if maintenance_only:
            clean = {**current, **{k: clean[k] for k in MAINTENANCE_FIELDS}}
        for key in MAINTENANCE_FIELDS:
            if key not in data:
                clean[key] = current[key]
        db.execute(
            "INSERT INTO meta(key, value) VALUES('system_settings', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (json.dumps(clean, ensure_ascii=False),),
        )
        store.audit(db, 'تعديل إعدادات النظام', {
            'maintenance_mode': clean['maintenance_mode'],
            'read_only_mode': clean['read_only_mode'],
            'allow_exports': clean['allow_exports'],
            'allow_site_reports': clean['allow_site_reports'],
        })
    return {'ok': True, 'settings': clean}


def get_hidden_pages(settings, user):
    if not user or user.get('role_id') == 'admin':
        return []
    hidden = set(settings.get('hidden_pages_by_role', {}).get(user.get('role_id'), []))
    hidden.update(settings.get('hidden_pages_by_user', {}).get(user.get('id'), []))
    if not settings.get('allow_site_reports', True):
        hidden.add('site_reports')
    return sorted(hidden)
