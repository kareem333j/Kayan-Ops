const fs=require('fs'),os=require('os'),path=require('path'),assert=require('assert');
const {spawn}=require('child_process');
const {chromium}=require('C:/Users/DELL/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const temp=fs.mkdtempSync(path.join(os.tmpdir(),'kayan-qa-'));
const proc=spawn(path.resolve('.venv/Scripts/python.exe'),['-X','utf8','app.py','--port','8766','--data-dir',temp],{windowsHide:true,stdio:'ignore'});
(async()=>{
 let browser;
 try{
  for(let i=0;i<60;i++){try{if((await fetch('http://127.0.0.1:8766/api/state')).ok)break;}catch{}await new Promise(r=>setTimeout(r,200));}
  browser=await chromium.launch({headless:true,executablePath:['C:/Program Files/Google/Chrome/Application/chrome.exe','C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(p=>fs.existsSync(p))});
  const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8766');await page.waitForSelector('[data-row]');
  await page.locator('[data-row]').first().fill('25');await page.locator('#save').click();
  await page.waitForFunction(()=>document.querySelector('#save').disabled);
  await page.reload();await page.waitForSelector('[data-row]');assert.equal(await page.locator('[data-row]').first().inputValue(),'25');
  await page.locator('#navManage').click();await page.locator('[data-manage="party"]').click();
  await page.locator('[name="name"]').fill('محمد أحمد');await page.locator('[name="aliases"]').fill('أبو علي، محمد النجار');
  await page.locator('#dialogForm button[type="submit"]').click();await page.waitForFunction(()=>!document.querySelector('#modal').open);
  await page.locator('#date').fill('2026-08-10');await page.locator('#date').dispatchEvent('change');
  await page.waitForFunction(()=>document.querySelector('[data-day="2026-08-10"]').classList.contains('selected'));
  await page.locator('#addRow').click();await page.locator('[name="party_id"]').selectOption({label:'محمد أحمد'});
  await page.locator('[name="label"]').fill('محمد أحمد (نجارين)');await page.locator('#dialogForm button[type="submit"]').click();
  await page.waitForFunction(()=>!document.querySelector('#modal').open);
  await page.locator('#search').fill('ابو على');assert.equal(await page.locator('[data-row]').count(),1);
  await page.locator('[data-row]').fill('٦');await page.locator('#save').click();
  await page.waitForFunction(()=>document.querySelector('#save').disabled);
  const state=await page.evaluate(async()=>await (await fetch('/api/state?day=2026-08-10')).json());
  const row=state.rows.find(r=>r.label==='محمد أحمد (نجارين)');assert.deepEqual(row.values,[0,0,0,6,null,null,null]);
  const pdf=await Promise.all([page.waitForEvent('download'),page.locator('#pdf').click()]);assert.ok(pdf[0].suggestedFilename().endsWith('.pdf'));
  const excel=await Promise.all([page.waitForEvent('download'),page.locator('#excel').click()]);assert.ok(excel[0].suggestedFilename().endsWith('.xlsx'));
  await page.locator('#importFile').setInputFiles(path.resolve(fs.readdirSync('.').find(f=>f.endsWith('.xlsx'))));
  await page.waitForSelector('#commitImport');assert.equal(await page.locator('#commitImport').isDisabled(),true);
  await page.locator('#cancelImport').click();await page.locator('#search').fill('');
  await page.locator('#newWeek').click();await page.waitForFunction(()=>document.querySelector('#date').value==='2026-08-14');
  const next=await page.evaluate(async()=>await (await fetch('/api/state?day=2026-08-14')).json());assert.ok(next.rows.every(r=>r.values.every(v=>v===null)));
  assert.equal(errors.length,0);console.log('PASS: UI save/reload, party alias, Monday row backfill, Arabic numeric entry, PDF/XLSX downloads, duplicate import, clean next week.');
 }finally{if(browser)await browser.close();proc.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
