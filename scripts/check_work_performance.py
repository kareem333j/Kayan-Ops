"""Browser regression for incremental work rows; uses disposable data only."""
import json
import sys
import tempfile
import threading
from pathlib import Path
from io import BytesIO

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_server
from core.store import Store
from core import work_register
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory() as temp:
        store = Store(Path(temp) / 'kayan.sqlite3')
        with store.mutation() as db:
            for i in range(125):
                cells = dict(description=f'Task {i:03d}', site='Site A', serial=str(i+1), notes='Original')
                db.execute('INSERT INTO work_tasks VALUES(?,?,?,?,?,0)',
                           (f'task{i:03d}', json.dumps(cells), work_register.today(), '2026-11-29', i))
        server = create_server(0, temp, seed=False)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                page.set_default_timeout(15000)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', lambda dialog: dialog.accept())
                page.goto(f'http://127.0.0.1:{server.server_port}')
                page.locator('#navWorks').click()
                rows = page.locator('#workGrid tbody tr')
                expect(rows).to_have_count(50)
                page.evaluate("window.firstRow=document.querySelector('[data-work-row=task000]');window.workTable=document.querySelector('#workGrid table')")
                page.locator('#workShowMore').click()
                expect(rows).to_have_count(100)
                assert page.evaluate('firstRow.isConnected && workTable.isConnected')
                page.locator('#workShowMore').click()
                expect(rows).to_have_count(125)
                expect(page.locator('#workShowMore')).to_be_hidden()

                # Editing, saving and discarding do not reconstruct unrelated rows.
                notes = page.locator('[data-work-row=task001] [data-col=notes]')
                notes.fill('Saved note')
                page.locator('#workSave').click()
                expect(page.locator('#workSave')).to_be_disabled()
                expect(notes).to_have_value('Saved note')
                expect(rows).to_have_count(125)
                assert page.evaluate('firstRow.isConnected && workTable.isConnected')
                notes.fill('Discard me')
                page.locator('#workDiscard').click()
                expect(notes).to_have_value('Saved note')

                # Reset display window by filtering; retain all matches for export.
                page.locator('#workSearch').fill('Task')
                expect(rows).to_have_count(50)
                page.locator('#workSelectAll').check()
                assert page.locator('#workSelected').inner_text().startswith('125 ')
                page.locator('#workPrint').click()
                page.wait_for_function("document.getElementById('wpPreview') && !document.getElementById('wpPreview').disabled")
                with page.expect_request('**/api/works/export/html') as request:
                    page.locator('#wpScope').select_option('selected')
                payload = request.value.post_data_json
                assert len(payload['ids']) == 125
                assert payload['ids'][0] == 'task000' and payload['ids'][-1] == 'task124'
                page.wait_for_function("!document.getElementById('wpExcel').disabled")
                with page.expect_download() as download:
                    page.locator('#wpExcel').click()
                book = load_workbook(BytesIO(Path(download.value.path()).read_bytes()))
                values = [str(cell.value) for row in book.active for cell in row]
                assert all(f'Task {i:03d}' in values for i in range(125))
                page.wait_for_function("!document.getElementById('wpPdf').disabled")
                with page.expect_download(timeout=60000) as download:
                    page.locator('#wpPdf').click()
                assert Path(download.value.path()).read_bytes().startswith(b'%PDF')
                page.locator('#closeModal').click()
                page.locator('#workSelectAll').uncheck()
                page.evaluate("window.firstRow=document.querySelector('[data-work-row=task000]')")

                # New row is searchable even when beyond the current display window.
                page.locator('#workAdd').click()
                page.locator('#workForm [name=description]').fill('Added record')
                page.locator('#workForm button[type=submit]').first.click()
                expect(page.locator('#modal')).not_to_be_visible()
                assert page.evaluate('firstRow.isConnected && workTable.isConnected')
                page.locator('#workSearch').fill('Added record')
                expect(rows).to_have_count(1)
                page.locator('[data-work-delete]').click()
                expect(rows).to_have_count(0)
                page.locator('#workSearch').fill('Task')
                expect(rows).to_have_count(50)
                page.evaluate("window.firstRow=document.querySelector('[data-work-row=task000]')")
                page.locator('[data-work-delete=task001]').click()
                expect(page.locator('[data-work-row=task001]')).to_have_count(0)
                expect(rows).to_have_count(50)
                assert page.evaluate('firstRow.isConnected && workTable.isConnected')
                assert len(work_register.snapshot(store)['rows']) == 124
                assert not errors, errors
                browser.close()
                print('PASS: cumulative rows, DOM identity, save/discard, all-result selection, HTML/XLSX/PDF, add/delete')
        finally:
            server.shutdown()
            server.server_close()
            worker.join()


if __name__ == '__main__':
    main()
