"""Arabic search and choice management regression on disposable records only."""
import json
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_server
from core.store import Store
from core import work_register as works
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory() as temp:
        store = Store(Path(temp) / 'kayan.sqlite3')
        def mutate(**payload):
            return works.mutate(store, dict(revision=works.snapshot(store)['revision'], **payload))
        a = mutate(action='save', cells=dict(description='First record', owner='محمد عبدالحفيظ', site='موقع أ', notes='Keep A'))
        b = mutate(action='save', cells=dict(description='Second record', owner='ا.محمد عبد الحفيظ', site='موقع أ', notes='Keep B'))
        c = mutate(action='save', cells=dict(description='Other record', owner='أحمد سعيد', site='موقع ب', notes='Keep C'))
        archived = mutate(action='save', cells=dict(description='Archived', owner='م/إيهاب', site='موقع أ'))
        mutate(action='archive', ids=[archived])
        mutate(action='option', column='site', value='Unused option')
        mutate(action='view', name='Saved filter', settings={'filters': {'site': 'موقع أ'}})
        before = {r['id']: r for r in works.snapshot(store)['rows']}
        server = create_server(0, temp, seed=False)
        worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1500, 'height': 1000})
                errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
                answers = {'prompt': 'موقع جديد'}
                page.on('dialog', lambda dialog: dialog.accept(answers['prompt']) if dialog.type == 'prompt' else dialog.accept())
                page.goto(f'http://127.0.0.1:{server.server_port}'); page.locator('#navWorks').click()
                rows = page.locator('#workGrid tbody tr'); expect(rows).to_have_count(3)
                for query in ['محمد عبدالحفيظ', 'محمد عبد الحفيظ', 'ا/محمد عبد لحفيظ', 'ا.محمد عبد الحفيظ', 'مُحَمَّد عَبْد الحَفِيظ', 'عبدالحفيظ محمد']:
                    page.locator('#workSearch').fill(query); expect(rows).to_have_count(2)
                page.locator('#workSearch').fill('أحمد سعيد'); expect(rows).to_have_count(1)
                page.locator('#workSearch').fill('No matching record'); expect(rows).to_have_count(0)
                page.locator('#workSearch').fill(''); expect(rows).to_have_count(3)

                # Used values only, opaque custom dropdown, no native datalist.
                target = page.locator(f'[data-work-row="{a}"] [data-col=site]')
                target.click()
                popup = page.locator('#workChoicePopup')
                expect(popup).to_be_visible()
                expect(popup.get_by_role('option')).to_have_count(2)
                assert 'Unused option' not in popup.inner_text()
                assert target.get_attribute('list') is None
                assert popup.evaluate("el=>getComputedStyle(el).backgroundColor") == 'rgb(255, 255, 255)'
                Path('tmp/work-qa').mkdir(parents=True, exist_ok=True)
                page.screenshot(path='tmp/work-qa/choices-grid.png')
                # Quick rename updates archived rows and saved filters, not other cells.
                popup.get_by_role('button', name='تعديل موقع أ', exact=True).click()
                expect(target).to_have_value('موقع جديد')
                snap = works.snapshot(store)
                assert snap['views'][0]['settings']['filters']['site'] == 'موقع جديد'
                assert all(r['cells']['site'] == 'موقع جديد' for r in snap['rows'] if r['id'] in [a,b,archived])
                for row in snap['rows']:
                    for key,value in before[row['id']]['cells'].items():
                        if key != 'site': assert row['cells'][key] == value

                # Popup inside an add dialog remains above it and works by keyboard.
                page.locator('#workAdd').click()
                page.locator('#workForm [name=description]').fill('Unsaved form text')
                site = page.locator('#workForm [name=site]'); site.click()
                expect(popup).to_be_visible()
                assert popup.evaluate("el=>!!el.closest('dialog')")
                site.press('ArrowDown'); site.press('Enter')
                assert site.input_value() in ['موقع جديد','موقع ب']
                site.click(); page.screenshot(path='tmp/work-qa/choices-form.png')
                popup.get_by_role('button', name='حذف موقع جديد', exact=True).click()
                expect(page.locator('#workForm [name=description]')).to_have_value('Unsaved form text')
                page.wait_for_function("!document.querySelector('#work-list-site')")
                # Wait for the asynchronous server mutation to be reflected in the grid.
                expect(page.locator(f'[data-work-row="{a}"] [data-col=site]')).to_have_value('')
                snap = works.snapshot(store); assert len(snap['rows']) == 4
                assert all(r['cells']['site'] == '' for r in snap['rows'] if r['id'] in [a,b,archived])
                assert 'site' not in snap['views'][0]['settings']['filters']
                assert next(r for r in snap['rows'] if r['id']==c)['cells']['site']=='موقع ب'
                site.click(); assert 'موقع جديد' not in popup.inner_text()
                site.press('Escape'); page.locator('#workCancel').click()

                # Management remains available from the existing tools menu.
                page.locator('.work-tools-menu summary').click(); page.locator('#workOptions').click()
                page.locator('#workOptionColumn').select_option('site')
                page.locator('#workOptionExisting').select_option('موقع ب')
                expect(page.locator('#workOptionDelete')).to_be_visible()
                page.locator('#workOptionValue').fill('موقع نهائي')
                page.locator('#workForm button[type=submit]').click()
                expect(page.locator('#modal')).not_to_be_visible()
                expect(page.locator(f'[data-work-row="{c}"] [data-col=site]')).to_have_value('موقع نهائي')
                # Renaming to an existing choice merges labels, never task records.
                answers['prompt']='ا.محمد عبد الحفيظ'
                owner=page.locator(f'[data-work-row="{a}"] [data-col=owner]')
                owner.click()
                popup.get_by_role('button',name='تعديل محمد عبدالحفيظ',exact=True).click()
                expect(owner).to_have_value(answers['prompt'])
                merged=works.snapshot(store)
                self_ids={r['id'] for r in merged['rows']}
                assert self_ids=={a,b,c,archived}
                assert all(r['cells']['owner']==answers['prompt'] for r in merged['rows'] if r['id'] in (a,b))
                options=next(col for col in merged['columns'] if col['id']=='owner')['options']
                assert 'محمد عبدالحفيظ' not in [o['value'] for o in options]
                assert not errors, errors
                print('PASS: Arabic search, choices, rename/delete/merge, archives and saved filters; records retained')
                browser.close()
        finally:
            server.shutdown(); server.server_close(); worker.join()


if __name__ == '__main__':
    main()
