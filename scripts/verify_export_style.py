"""Build disposable visual samples without opening the user's database."""
from pathlib import Path
from tempfile import TemporaryDirectory
from core.store import Store, fingerprint
from core.import_preview import preview
from core.exports import pdf, xlsx

root = Path('docs/export-style-verification')
root.mkdir(exist_ok=True)
source = next(Path('.').glob('*.xlsx'))
with TemporaryDirectory() as temp:
    store = Store(Path(temp)/'sample.sqlite3')
    store.commit_import(store.import_plan(preview(source),fingerprint(source)))
    snapshot = store.snapshot('2026-08-13')
    (root/'week.pdf').write_bytes(pdf(snapshot,'2026-08-13'))
    (root/'week.xlsx').write_bytes(xlsx(snapshot,'2026-08-13'))
    site = snapshot['rows'][0]['site_id']
    (root/'site-day.pdf').write_bytes(pdf(snapshot,'2026-08-10',site,period='daily'))
    (root/'site-day.xlsx').write_bytes(xlsx(snapshot,'2026-08-10',site,period='daily'))
    (root/'site-week.pdf').write_bytes(pdf(snapshot,'2026-08-13',site))
    (root/'site-week.xlsx').write_bytes(xlsx(snapshot,'2026-08-13',site))
print(root)
