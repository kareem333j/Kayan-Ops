from pathlib import Path
from core.store import Store
from core.exports import pdf,xlsx
from core.import_preview import preview

root=Path('docs/verification')
root.mkdir(exist_ok=True)
store=Store('data/kayan.sqlite3')
snapshot=store.snapshot('2026-08-13')
(root/'week.pdf').write_bytes(pdf(snapshot,'2026-08-13'))
(root/'week.xlsx').write_bytes(xlsx(snapshot,'2026-08-13'))
(root/'monday.pdf').write_bytes(pdf(snapshot,'2026-08-10'))
(root/'monday.xlsx').write_bytes(xlsx(snapshot,'2026-08-10'))
print('Weekly and Monday exports saved for visual verification.')
