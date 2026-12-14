"""Migrate local SQLite database (data/kayan.sqlite3) into PostgreSQL atomically and verify row counts."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.store import Store

TABLES = [
    'meta', 'organizations', 'sites', 'parties', 'assignments', 'weeks',
    'week_rows', 'entries', 'audit', 'imports', 'vehicles', 'maintenance',
    'vehicle_lifetimes', 'work_columns', 'work_options', 'work_tasks',
    'work_views', 'work_imports',
]


def main():
    parser = argparse.ArgumentParser(description='Migrate Kayan SQLite database to PostgreSQL.')
    parser.add_argument('--sqlite', default=str(ROOT / 'data' / 'kayan.sqlite3'), help='Path to SQLite file')
    parser.add_argument('--postgres', default=os.environ.get('DATABASE_URL', ''), help='PostgreSQL connection URL')
    args = parser.parse_args()

    sqlite_path = Path(args.sqlite)
    if not sqlite_path.is_file():
        raise SystemExit(f'SQLite file not found: {sqlite_path}')
    if not args.postgres or not args.postgres.startswith(('postgres://', 'postgresql://')):
        raise SystemExit('Provide a valid PostgreSQL URL via --postgres or DATABASE_URL.')

    pg_store = Store(args.postgres)
    pg_store.restore(sqlite_path, ROOT / 'data' / 'backups')

    with closing(sqlite3.connect(f'file:{sqlite_path.as_posix()}?mode=ro', uri=True)) as src, pg_store.connect() as dst:
        src_tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        print(f"{'Table':<20} {'SQLite':>10} {'Postgres':>10} {'Status':>10}")
        print('-' * 54)
        mismatch = False
        for tbl in TABLES:
            s_cnt = src.execute(f'SELECT COUNT(*) FROM {tbl}').fetchone()[0] if tbl in src_tables else 0
            p_cnt = dst.execute(f'SELECT COUNT(*) FROM {tbl}').fetchone()[0]
            ok = 'OK' if s_cnt == p_cnt else 'MISMATCH'
            if s_cnt != p_cnt:
                mismatch = True
            print(f'{tbl:<20} {s_cnt:>10} {p_cnt:>10} {ok:>10}')
        if mismatch:
            raise SystemExit('Verification failed: row count mismatch detected.')
    print('\nMigration completed and verified 100%.')


if __name__ == '__main__':
    main()
