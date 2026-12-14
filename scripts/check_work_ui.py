"""End-to-end smoke check on a disposable database, never the user's records."""
import json
import sys
import tempfile
import threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import create_server
from playwright.sync_api import sync_playwright, expect

root=Path(__file__).resolve().parents[1]
out=root/'tmp/work-qa';out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    server=create_server(0,temp,seed=False)
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1600,'height':1000},device_scale_factor=1)
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto(f'http://127.0.0.1:{server.server_port}')
            page.locator('#navWorks').click()
            page.locator('.work-tools-menu summary').click()
            page.locator('#workImport').click()
            page.wait_for_function("document.getElementById('workCount').textContent.includes('188')")
            page.locator('#workSearch').fill('عبدالله توريد')
            expect(page.locator('#workGrid tbody tr')).to_have_count(2)
            page.locator('#workFilterToggle').click()
            page.locator('#workClear').click()
            page.locator('#workSort').select_option('site')
            page.locator('#workSort2').select_option('owner')
            page.screenshot(path=str(out/'register.png'),full_page=True)
            page.locator('#workAdd').click()
            page.locator('#workForm [name=description]').fill('اختبار عمل جديد متعدد الأسطر\nمراجعة التفاصيل والتسليم')
            page.locator('#workForm [name=department]').fill('إدارة تجريبية')
            page.locator('#workForm [name=site]').fill('موقع تجريبي')
            assert page.locator('#workForm [name=serial]').input_value()=='1'
            page.locator('#workForm [name=owner]').fill('مسؤول تجريبي')
            page.locator('#workForm button[type=submit]').first.click()
            page.wait_for_function("!document.getElementById('modal').open")
            page.locator('#workSearch').fill('اختبار عمل جديد')
            expect(page.locator('#workGrid tbody tr')).to_have_count(1)
            page.locator('#workGrid [data-col=notes]').fill('ملاحظة محفوظة')
            page.locator('#workSave').click()
            page.wait_for_function("document.getElementById('workSave').disabled")
            page.locator('#workGrid [data-work-done]').click()
            page.wait_for_selector('#workGrid tr.work-done')
            page.locator('.work-tools-menu summary').click()
            page.locator('#workColumns').click()
            page.locator('#workNewColumn').click()
            page.locator('#workForm [name=label]').fill('الأولوية')
            page.locator('#workForm [name=kind]').select_option('select')
            page.locator('#workForm [name=options]').fill('عاجل\nعادي')
            page.locator('#workForm button[type=submit]').click()
            page.wait_for_function("!document.getElementById('modal').open")
            assert page.locator('#workFilters label').count()==6
            page.locator('.work-tools-menu summary').click()
            page.locator('#workOptions').click()
            page.locator('#workOptionColumn').select_option('site')
            page.locator('#workOptionExisting').select_option('موقع تجريبي')
            page.locator('#workOptionValue').fill('موقع بعد التعديل')
            page.locator('#workForm button[type=submit]').click()
            page.wait_for_function("!document.getElementById('modal').open")
            assert page.locator('#workGrid [data-col=site]').input_value()=='موقع بعد التعديل'

            page.locator('#workPrint').click()
            page.wait_for_function("document.getElementById('wpFrame').contentDocument?.body?.innerText.includes('ملاحظة محفوظة')")
            page.locator('#wpFrom').fill('2026-10-17');page.locator('#wpTo').fill('2026-10-22')
            page.locator('#wpPrinted').fill('2026-10-28')
            page.locator('#wpBlankRows').fill('3')
            page.locator('#wpPreview').click()
            page.wait_for_function("document.getElementById('wpFrame').contentDocument?.body?.innerText.includes('2026-10-28')")
            assert page.locator('#wpFrame').content_frame.locator('tr.blank-row').count()==3
            page.screenshot(path=str(out/'export-dialog.png'),full_page=True)
            with page.expect_download() as dl:page.locator('#wpExcel').click()
            dl.value.save_as(str(out/'filtered.xlsx'))
            with page.expect_download(timeout=60000) as dl:page.locator('#wpPdf').click()
            dl.value.save_as(str(out/'filtered.pdf'))
            page.locator('#wpScope').select_option('all')
            with page.expect_download(timeout=60000) as dl:page.locator('#wpPdf').click()
            dl.value.save_as(str(out/'all.pdf'))
            page.locator('#closeModal').click()
            page.locator('#navWork').click();assert page.locator('#worksPanel').is_hidden()
            page.locator('#navFleet').click();assert page.locator('#fleetPanel').is_visible()
            page.locator('#navWorks').click();assert page.locator('#worksPanel').is_visible()
            page.reload();page.locator('#navWorks').click();page.locator('#workSearch').fill('ملاحظة محفوظة')
            page.wait_for_selector('#workGrid tr.work-done')
            expect(page.locator('#workGrid tbody tr')).to_have_count(1)
            assert not errors,errors
            print(json.dumps({'ui':'passed','javascript_errors':errors,'artifacts':str(out)},ensure_ascii=False))
            browser.close()
    finally:server.shutdown();server.server_close();worker.join()

