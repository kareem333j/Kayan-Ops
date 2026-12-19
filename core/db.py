"""Dual database adapter: SQLite for local mode, PostgreSQL for cloud/Vercel."""
import re
from functools import lru_cache
import sqlite3
from time import monotonic

try:
    import psycopg
    from psycopg.rows import dict_row
    HAS_PSYCOPG = True
    DB_ERRORS = (sqlite3.Error, psycopg.Error)
except ImportError:
    psycopg = None
    dict_row = None
    HAS_PSYCOPG = False
    DB_ERRORS = (sqlite3.Error,)


def is_postgres_dsn(target):
    return isinstance(target, str) and (
        target.startswith('postgres://') or target.startswith('postgresql://')
    )


class DbRow:
    """Row wrapper supporting both key access (row['col']) and index access (row[0])."""

    def __init__(self, data, columns):
        self._data = data
        self._columns = tuple(columns)
        self._values = tuple(data[c] for c in self._columns)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._data[key]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def keys(self):
        return self._columns

    def get(self, key, default=None):
        return self._data.get(key, default)


def _split_sql_literals(sql):
    """Yield (is_literal, segment) pairs so SQL transformations never touch string literals."""
    i = 0
    n = len(sql)
    buf = []
    while i < n:
        if sql[i] == "'":
            if buf:
                yield False, ''.join(buf)
                buf.clear()
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            yield True, sql[i:j]
            i = j
        else:
            buf.append(sql[i])
            i += 1
    if buf:
        yield False, ''.join(buf)


def translate_sql_for_postgres(sql):
    """Translate SQLite-flavored SQL into PostgreSQL-compatible SQL."""
    sql = re.sub(r"typeof\s*\(\s*qty\s*\)\s*=\s*'integer'\s+AND\s+", '', sql, flags=re.IGNORECASE)
    parts = []
    has_insert_or_ignore = False
    for is_lit, seg in _split_sql_literals(sql):
        if is_lit:
            parts.append(seg)
            continue
        if re.search(r'\bINSERT\s+OR\s+IGNORE\s+INTO\b', seg, re.IGNORECASE):
            has_insert_or_ignore = True
            seg = re.sub(r'\bINSERT\s+OR\s+IGNORE\s+INTO\b', 'INSERT INTO', seg, flags=re.IGNORECASE)
        seg = re.sub(r'\bBEGIN\s+IMMEDIATE\b', 'BEGIN', seg, flags=re.IGNORECASE)
        seg = re.sub(r'\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b', 'SERIAL PRIMARY KEY', seg, flags=re.IGNORECASE)
        seg = re.sub(r'\bIS\s+NOT\s+\?', 'IS DISTINCT FROM ?', seg, flags=re.IGNORECASE)
        seg = re.sub(r'\bIS\s+\?', 'IS NOT DISTINCT FROM ?', seg, flags=re.IGNORECASE)
        seg = seg.replace('?', '%s')
        parts.append(seg)
    out = ''.join(parts)
    if has_insert_or_ignore and 'ON CONFLICT' not in out.upper():
        stripped = out.rstrip()
        if stripped.endswith(';'):
            out = stripped[:-1] + ' ON CONFLICT DO NOTHING;'
        else:
            out = stripped + ' ON CONFLICT DO NOTHING'
    return out


def _translate_ddl_for_postgres(ddl):
    """Translate CREATE TABLE statements for Postgres, adding rowid BIGSERIAL where ordered."""
    out = translate_sql_for_postgres(ddl)
    # Add `rowid BIGSERIAL` to tables whose queries order by rowid.
    for table in ('sites', 'assignments', 'week_rows', 'work_options'):
        pattern = rf'(CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{table}\s*\()(.*?)(\)\s*;)'
        def _add_rowid(m):
            body = m.group(2)
            if re.search(r'\browid\b', body, re.IGNORECASE):
                return m.group(0)
            return f"{m.group(1)}{body}, rowid BIGSERIAL{m.group(3)}"
        out = re.sub(pattern, _add_rowid, out, flags=re.IGNORECASE | re.DOTALL)
    return out


def _split_statements(script):
    stmts = []
    buf = []
    for is_lit, seg in _split_sql_literals(script):
        if is_lit:
            buf.append(seg)
            continue
        chunks = seg.split(';')
        buf.append(chunks[0])
        for chunk in chunks[1:]:
            stmt = ''.join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = [chunk]
    tail = ''.join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


class PgCursor:
    def __init__(self, cur):
        self._cur = cur
        self.rowcount = cur.rowcount
        self._cols = [d.name for d in (cur.description or [])]

    def _wrap(self, row):
        if row is None:
            return None
        return DbRow(row, self._cols)

    def fetchone(self):
        return self._wrap(self._cur.fetchone())

    def fetchall(self):
        return [self._wrap(r) for r in self._cur.fetchall()]

    def __iter__(self):
        for r in self._cur:
            yield self._wrap(r)


def _check_idle_connection(conn):
    # Avoid a network round trip between session validation and the data read.
    if conn.closed or monotonic() - getattr(conn, '_kayan_returned', -float('inf')) >= 5:
        from psycopg_pool import ConnectionPool
        ConnectionPool.check_connection(conn)


@lru_cache(maxsize=4)
def _pool(dsn):
    from psycopg_pool import ConnectionPool
    return ConnectionPool(
        dsn, min_size=0, max_size=4, max_idle=60, timeout=10,
        kwargs=dict(row_factory=dict_row, prepare_threshold=None, connect_timeout=8),
        check=_check_idle_connection,
    )


def read_batch(db, *queries):
    """Send independent reads together. SQLite runs the same SQL directly."""
    if not isinstance(db, PgConnection):
        return [db.execute(sql, args).fetchall() for sql, args in queries]
    with db._conn.pipeline():
        # All result sets must describe the same revision, even during a save.
        db._conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cursors = [db._conn.execute(translate_sql_for_postgres(sql), args)
                   for sql, args in queries]
    return [PgCursor(cur).fetchall() for cur in cursors]


class PgConnection:
    backend = 'postgres'

    def __init__(self, dsn):
        if not HAS_PSYCOPG:
            raise RuntimeError('psycopg is required for PostgreSQL connections.')
        self._pool = _pool(dsn)
        self._conn = self._pool.getconn()

    def execute(self, sql, params=()):
        if sql.strip().upper().startswith('PRAGMA'):
            return PgCursorEmpty()
        translated = translate_sql_for_postgres(sql)
        cur = self._conn.cursor()
        cur.execute(translated, tuple(params) if params else ())
        return PgCursor(cur)

    def executemany(self, sql, seq_of_params):
        rows = list(seq_of_params)
        if not rows:
            return
        translated = translate_sql_for_postgres(sql)
        cur = self._conn.cursor()
        cur.executemany(translated, [tuple(p) for p in rows])

    def executescript(self, script):
        translated = _translate_ddl_for_postgres(script)
        for stmt in _split_statements(translated):
            cur = self._conn.cursor()
            cur.execute(stmt)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn._kayan_returned = monotonic()
        self._pool.putconn(self._conn)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        return False


class PgCursorEmpty:
    rowcount = 0

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def __iter__(self):
        return iter(())


def open_connection(target):
    if is_postgres_dsn(target):
        return PgConnection(target)
    db = sqlite3.connect(target, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db
