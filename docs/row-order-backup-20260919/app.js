'use strict';
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const normalize = value => String(value).normalize('NFKC').replace(/[\u064b-\u065f\u0670\u0640]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي').toLowerCase();
const days = ['الجمعة','السبت','الأحد','الإثنين','الثلاثاء','الأربعاء','الخميس'];
let state, mode='daily', pending=new Map(), busy=false, toastTimer;
function toast(message,error=false){$('toast').textContent=message;$('toast').className=error?'error':'';$('toast').style.display='block';clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').style.display='none',error?9000:4500);}
async function api(path,body){
 const response=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Kayan-Token':state?.token||''},body:JSON.stringify(body)});
 const result=await response.json();if(!response.ok)throw new Error(result.error||'تعذر الاتصال');return result;
}
function mayLeave(){return !pending.size||confirm('فيه أعداد لسه ما اتحفظتش. تتجاهل التعديلات وتكمل؟');}
async function load(day){
 try{busy=true;const result=await api('/api/state'+(day?'?day='+encodeURIComponent(day):''));state=result;pending.clear();$('date').value=result.day;populateFilters();render();}
 catch(e){toast(e.message,true);if(!state)$('table').innerHTML='<div class="error-block">تعذر تحميل البيانات. تأكد أن البرنامج المحلي يعمل ثم أعد تحميل الصفحة.</div>';}
 finally{busy=false;updatePending();}
}
function options(items,label='name'){return items.map(i=>`<option value="${esc(i.id)}">${esc(i[label])}</option>`).join('');}
function populateFilters(){
 const owner=$('owner').value,site=$('site').value;
 $('owner').innerHTML='<option value="">كل الجهات</option><option value="none">بدون جهة</option>'+options(state.organizations);
 $('owner').value=owner;
 const sites=state.sites.filter(s=>!owner||(s.owner_id||'none')===owner);
 $('site').innerHTML='<option value="">كل المواقع</option>'+options(sites);$('site').value=sites.some(s=>s.id===site)?site:'';
}
function filtered(){
 const query=normalize($('search').value).trim().split(/\s+/).filter(Boolean),owner=$('owner').value,site=$('site').value;
 return state.rows.filter(r=>(!site||r.site_id===site)&&(!owner||(state.sites.find(s=>s.id===r.site_id)?.owner_id||'none')===owner)&&query.every(q=>normalize([r.label,r.party||'',...r.aliases].join(' ')).includes(q)));
}
function valueFor(row,index){return index===state.days.indexOf(state.day)&&pending.has(row.id)?pending.get(row.id):row.values[index];}
function displayedValue(row,index){return valueFor(row,index)??(index<=state.days.indexOf(state.day)?0:null);}
function sum(rows,index){const vals=rows.map(r=>valueFor(r,index)).filter(v=>v!==null&&v!==undefined);return vals.length?vals.reduce((a,b)=>a+b,0):null;}
function number(value){return value===null||value===undefined?'<span class="muted">—</span>':esc(value);}
function metrics(){
 const rows=filtered(),index=state.days.indexOf(state.day),total=sum(rows,index);
 $('todayTotal').textContent=total??0;$('weekTotal').textContent=Array.from({length:index+1},(_,i)=>sum(rows,i)||0).reduce((a,b)=>a+b,0);
 const complete=rows.filter(r=>valueFor(r,index)!==null&&valueFor(r,index)!==undefined).length;
 $('completion').textContent=complete+' / '+rows.length;$('missing').textContent=(rows.length-complete)+' صف يظهر بصفر افتراضي';$('siteCount').textContent=new Set(rows.map(r=>r.site_id)).size;
}
function render(){
 if(!state)return;
 $('weekLabel').textContent=`الأسبوع من ${state.days[0]} إلى ${state.days[6]} · الجمعة — الخميس`;
 $('days').innerHTML=state.days.map((d,i)=>`<button class="day ${d===state.day?'selected':''}" data-day="${d}" aria-pressed="${d===state.day}"><strong>${days[i]}</strong><span>${d.slice(5).replace('-',' / ')}</span></button>`).join('');
 const rows=filtered(),index=state.days.indexOf(state.day),groups=new Map();
 rows.forEach(r=>{if(!groups.has(r.site_id))groups.set(r.site_id,[]);groups.get(r.site_id).push(r);});
 const header=mode==='daily'?'<th>المقاول / العامل / المعدة</th><th>العدد اليوم</th><th>المورد / الشخص</th><th>إدارة</th>':'<th>المقاول / العامل / المعدة</th>'+days.map((d,i)=>`<th class="number ${i===index?'selected-col':''}">${d}<br>${state.days[i].slice(5)}</th>`).join('')+'<th class="number">الأسبوع</th><th>إدارة</th>';
 let body='';
 for(const group of groups.values()){
  body+=`<tr class="site-heading"><td colspan="${mode==='daily'?4:10}"><div class="site-title"><span>${esc(group[0].site)} <span class="site-owner">${esc(group[0].owner||'بدون جهة')}</span></span><button class="site-export" data-export-site="${esc(group[0].site_id)}" aria-label="تصدير موقع ${esc(group[0].site)}">تصدير الموقع ↓</button></div></td></tr>`;
  for(const r of group){
   const label=`<td class="row-label">${esc(r.label)} ${r.ended?'<span class="archived">موقوف للأسابيع التالية</span>':''}${r.aliases.length?`<span class="alias">${r.aliases.map(esc).join(' · ')}</span>`:''}</td>`;
   const action=`<td><button class="icon-button" data-edit="${r.id}" aria-label="إدارة ${esc(r.label)}">⋯</button></td>`;
   if(mode==='daily')body+=`<tr>${label}<td><input class="quantity ${pending.has(r.id)?'dirty':''}" inputmode="numeric" data-row="${r.id}" value="${displayedValue(r,index)}" placeholder="0" aria-label="عدد ${esc(r.label)} في ${esc(r.site)}"></td><td class="muted">${esc(r.party||'—')}</td>${action}</tr>`;
   else body+=`<tr>${label}`+r.values.map((_,i)=>`<td class="number ${i===index?'selected-col':''}">${number(displayedValue(r,i))}</td>`).join('')+`<td class="number">${r.values.reduce((a,_,i)=>a+(valueFor(r,i)||0),0)}</td>${action}</tr>`;
  }
  body+=mode==='daily'?`<tr class="subtotal"><td>إجمالي الموقع</td><td class="number">${number(sum(group,index)??0)}</td><td colspan="2"></td></tr>`:`<tr class="subtotal"><td>إجمالي الموقع</td>${days.map((_,i)=>`<td class="number">${number(sum(group,i)??(i<=index?0:null))}</td>`).join('')}<td class="number">${days.reduce((a,_,i)=>a+(sum(group,i)||0),0)}</td><td></td></tr>`;
 }
 $('table').innerHTML=rows.length?`<table><thead><tr>${header}</tr></thead><tbody>${body}</tbody></table>`:'<div class="empty">لا توجد صفوف مطابقة. غيّر الفلاتر أو أضف صفًا جديدًا لهذا الموقع.</div>';
 $('rowCount').textContent=`${rows.length} صف · ${groups.size} موقع`;
 metrics();updatePending();
}
function updatePending(){
 $('save').disabled=busy||!pending.size||!!document.querySelector('.quantity:invalid');$('discard').disabled=busy||!pending.size;
 $('pendingLabel').textContent=pending.size?`${pending.size} صف به تغييرات غير محفوظة`:'كل التغييرات محفوظة';
 $('saveState').textContent=pending.size?'تعديلات لم تحفظ بعد':'محفوظ على جهازك';
}
function focusQuantity(input){
 if(!input)return;
 input.focus({preventScroll:true});input.select();
 input.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
}
function navigateQuantity(e){
 const input=e.target;
 if(!input.matches('[data-row]')||e.isComposing||e.altKey)return;
 const inputs=[...$('table').querySelectorAll('[data-row]')],index=inputs.indexOf(input);
 let target;
 if(e.ctrlKey||e.metaKey){
  if(e.key==='Home')target=0;
  else if(e.key==='End')target=inputs.length-1;
  else return;
 }else if(e.key==='Enter'||e.key==='Tab')target=index+(e.shiftKey?-1:1);
 else if(e.key==='ArrowDown')target=index+1;
 else if(e.key==='ArrowUp')target=index-1;
 else return;
 // Tab can leave the grid at its edges; never trap keyboard users.
 if(e.key==='Tab'&&(target<0||target>=inputs.length))return;
 e.preventDefault();
 if(!input.checkValidity()){input.reportValidity();return;}
 focusQuantity(inputs[Math.max(0,Math.min(target,inputs.length-1))]);
}
async function changeDay(day){if(!mayLeave()){$('date').value=state.day;return;}await load(day);}
function modal(title,html){$('modalTitle').textContent=title;$('modalBody').innerHTML=html;$('modal').showModal();}
function closeModal(){$('modal').close();}
function field(label,html,full=false){return `<div class="field ${full?'full':''}"><label>${label}</label>${html}</div>`;}
function form(title,fields,submitLabel,callback,extra=''){
 modal(title,`<form id="dialogForm"><div class="form-grid">${fields}</div>${extra}<div class="form-error" id="formError" role="alert"></div><div class="form-actions"><button type="button" class="button secondary" id="cancelForm">إلغاء</button><button type="submit" class="button primary">${submitLabel}</button></div></form>`);
 $('cancelForm').onclick=closeModal;
 $('dialogForm').onsubmit=async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{await callback(new FormData(e.target));closeModal();await load(state.day);toast('تم الحفظ');}catch(error){$('formError').textContent=error.message;button.disabled=false;}};
}
function manage(kind){
 if(!mayLeave())return;
 if(pending.size){pending.clear();render();}
 if(kind==='row'){
  const sites=options(state.sites),parties=options(state.parties);
  form('إضافة صف للموقع',field('الموقع',`<select name="site_id" required aria-label="موقع الصف">${sites}</select>`)+field('المورد / الشخص (اختياري)',`<select name="party_id"><option value="">بدون ربط</option>${parties}</select>`)+field('عنوان الصف والتخصص','<input name="label" maxlength="240" required placeholder="مثال: مصطفى (حدادين) أو لودر" aria-label="عنوان الصف">',true),'إضافة الصف',f=>api('/api/manage',{kind,revision:state.revision,day:state.day,...Object.fromEntries(f)}),'<p class="hint">الصف هيظهر في الأسبوع كله. الأيام السابقة لتاريخ التسجيل المختار تُسجل صفرًا، وباقي الأيام تظل فارغة.</p>');
  if($('site').value)$('dialogForm').elements.site_id.value=$('site').value;
 }else if(kind==='site')form('إضافة موقع',field('اسم الموقع','<input name="name" maxlength="240" required aria-label="اسم الموقع">')+field('الجهة (اختياري)',`<select name="owner_id"><option value="">بدون جهة</option>${options(state.organizations)}</select>`),'حفظ الموقع',f=>api('/api/manage',{kind,revision:state.revision,...Object.fromEntries(f)}));
 else if(kind==='organization')form('إضافة جهة',field('اسم الجهة','<input name="name" maxlength="240" required aria-label="اسم الجهة">',true),'حفظ الجهة',f=>api('/api/manage',{kind,revision:state.revision,...Object.fromEntries(f)}));
 else if(kind==='party')partyForm();
}
function partyForm(party){
 form(party?'تعديل الشخص وأسماء الشهرة':'إضافة مورد أو شخص',field('الاسم',`<input name="name" required maxlength="240" value="${esc(party?.name||'')}" aria-label="اسم الشخص">`,true)+field('أسماء الشهرة (افصل بينها بفاصلة)',`<input name="aliases" value="${esc((party?.aliases||[]).join('، '))}" placeholder="أبو علي، محمد النجار" aria-label="أسماء الشهرة">`,true),'حفظ',f=>api('/api/manage',{kind:party?'party_edit':'party',id:party?.id,revision:state.revision,name:f.get('name'),aliases:f.get('aliases').split(/[,،]/).map(s=>s.trim()).filter(Boolean)}));
}
function management(){
 if(!mayLeave())return;if(pending.size){pending.clear();render();}
 modal('الجهات والمواقع والصفوف',`<div class="manage-buttons"><button class="button primary" data-manage="row">＋ صف جديد</button><button class="button secondary" data-manage="site">＋ موقع</button><button class="button secondary" data-manage="organization">＋ جهة</button><button class="button secondary" data-manage="party">＋ مورد / شخص</button></div><p class="hint">اربط صفوف التخصصات بنفس الشخص ليظهر البحث بأسماء شهرته في كل صفوفه. الجهة والمورد اختياريان.</p><h3>الأشخاص والموردون</h3>${state.parties.length?state.parties.map(p=>`<div class="history-item">${esc(p.name)} <span class="muted">${p.aliases.map(esc).join(' · ')}</span><button class="button secondary" data-party="${p.id}">تعديل الأسماء</button></div>`).join(''):'<p class="hint">لم تضف أشخاصًا بعد. صفوف الإكسل محفوظة بأسمائها الأصلية؛ يمكنك ربطها من زر إدارة الصف.</p>'}`);
}
function editRow(id){
 if(!mayLeave())return;if(pending.size){pending.clear();render();}
 const row=state.rows.find(r=>r.id===id);
 form('إدارة الصف',field('عنوان الصف',`<input name="label" value="${esc(row.label)}" maxlength="240" required>`,true)+field('المورد / الشخص',`<select name="party_id"><option value="">بدون ربط</option>${options(state.parties)}</select>`,true),'حفظ التعديل',f=>api('/api/manage',{kind:'row_edit',id,revision:state.revision,...Object.fromEntries(f)}),'<p class="hint">تعديل الاسم يطبق من الأسبوع المختار وما بعده. إيقاف الصف يحفظ أعداده ويمنع ترحيله للأسابيع التالية.</p><div class="manage-buttons"><button type="button" class="button secondary" id="archiveRow">إيقاف للأسابيع التالية</button><button type="button" class="button danger" id="deleteRow">حذف الصف الخالي من الأعداد</button></div>');
 $('dialogForm').elements.party_id.value=row.party_id||'';
 for(const [button,kind,message] of [['archiveRow','archive','إيقاف الصف للأسابيع التالية مع الاحتفاظ ببياناته؟'],['deleteRow','delete_row','حذف الصف من الأسبوع المختار وإيقافه مستقبلاً؟ لا يسمح بالحذف إذا كان له عدد مسجل، حتى لو كان صفرًا.']])$(button).onclick=async()=>{if(!confirm(message))return;try{await api('/api/manage',{kind,id,revision:state.revision});closeModal();await load(state.day);toast('تم تحديث الصف');}catch(e){$('formError').textContent=e.message;}};
}
async function save(){
 const invalid=document.querySelector('.quantity:invalid');if(invalid){invalid.reportValidity();return;}
 if(!pending.size||busy)return;busy=true;updatePending();
 try{await api('/api/save',{day:state.day,changes:[...pending].map(([id,value])=>({id,value})),revision:state.revision});await load(state.day);toast('تم حفظ أعداد اليوم');}
 catch(e){toast(e.message,true);}finally{busy=false;updatePending();}
}
async function upload(file,path){const r=await fetch(path,{method:'POST',headers:{'X-Kayan-Token':state.token},body:file});const result=await r.json();if(!r.ok)throw new Error(result.error);return result;}
async function importFile(file){
 try{
  toast('جارٍ قراءة الملف ومقارنته بالبيانات…');const p=await upload(file,'/api/import/preview');
  const diff=p.differences.map(d=>`<li>${esc(d.cell)}: إجمالي الملف ${d.source}، المحسوب ${d.calculated}</li>`).join('');
  const conflicts=p.conflicts.map(c=>`<tr><td>${esc(c.site)} / ${esc(c.label)}</td><td>${c.day}</td><td>${c.before}</td><td>${c.after}</td></tr>`).join('');
  modal('مراجعة استيراد Excel',`<p>${esc(p.sheet)} · ${p.start} إلى ${p.end}</p><div class="summary-strip"><span><strong>${p.rows.length}</strong>صف في الملف</span><span><strong>${p.additions}</strong>صف جديد</span><span><strong>${p.updates}</strong>تغيير في الأعداد</span><span><strong>${p.weekly}</strong>إجمالي الملف المحسوب</span></div>${p.already_imported?'<div class="notice">سبق اعتماد نفس الملف. لم تتم مضاعفة البيانات.</div>':''}${diff?`<div class="notice">فروق مجاميع المصدر؛ سيتم استخدام الأعداد الأصلية:<ul>${diff}</ul></div>`:''}${p.warnings.length?`<div class="notice">${p.warnings.map(esc).join('<br>')}</div>`:''}<p class="hint">الأوراق الأخرى لا تُدمج مع هذا الأسبوع: ${p.other_sheets.map(esc).join('، ')||'لا توجد'}. الخلايا الفارغة لا تمسح الأعداد المحفوظة.</p>${conflicts?`<h3>أعداد محفوظة ستتغير</h3><div class="import-preview"><table><thead><tr><th>الصف</th><th>التاريخ</th><th>قبل</th><th>بعد</th></tr></thead><tbody>${conflicts}</tbody></table></div><label class="checkline"><input id="overwrite" type="checkbox">راجعت الفروق وأوافق على استبدال الأعداد الموضحة.</label>`:''}<details><summary>معاينة كل الصفوف (${p.rows.length})</summary><div class="import-preview"><table><thead><tr><th>الموقع</th><th>الصف</th>${days.map(d=>`<th>${d}</th>`).join('')}</tr></thead><tbody>${p.rows.map(r=>`<tr><td>${esc(r.site)}</td><td>${esc(r.label)}</td>${r.values.map(v=>`<td>${number(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details><div id="importError" class="form-error"></div><div class="form-actions"><button class="button secondary" id="cancelImport">إلغاء</button><button class="button primary" id="commitImport" ${p.already_imported?'disabled':''}>اعتماد الاستيراد</button></div>`);
  $('cancelImport').onclick=closeModal;$('commitImport').onclick=async()=>{const button=$('commitImport');button.disabled=true;try{await api('/api/import/commit',{preview_id:p.preview_id,overwrite:!!$('overwrite')?.checked});closeModal();await load(p.end);toast('تم اعتماد الملف وحفظ نسخة احتياطية');}catch(e){$('importError').textContent=e.message;button.disabled=false;}};
 }catch(e){toast(e.message,true);}
}
async function download(url,post=false){
 if(pending.size){toast('احفظ التعديلات قبل التصدير أو النسخ الاحتياطي.',true);return;}
 try{const response=await fetch(url,post?{method:'POST',headers:{'X-Kayan-Token':state.token,'Content-Type':'application/json'},body:'{}'}:{});if(!response.ok)throw new Error((await response.json()).error);const blob=await response.blob();const a=document.createElement('a');a.href=URL.createObjectURL(blob);const disposition=response.headers.get('Content-Disposition')||'',unicodeName=disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];a.download=unicodeName?decodeURIComponent(unicodeName):disposition.match(/filename="([^"]+)"/)?.[1]||'kayan-export';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);toast('تم تجهيز الملف للتنزيل');return true;}catch(e){toast(e.message,true);return false;}
}
function exportFile(fmt){const params=new URLSearchParams({day:state.day});if($('site').value)params.set('site',$('site').value);if($('owner').value)params.set('owner',$('owner').value);download('/api/export/'+fmt+'?'+params);}
function exportSite(siteId=$('site').value){
 if(!state||busy)return;
 if(pending.size||document.querySelector('.quantity:invalid')){toast('احفظ الأعداد أو صححها قبل تصدير التقرير.',true);return;}
 modal('تصدير تقرير موقع',`<form id="siteExportForm"><div class="form-grid">${field('الموقع',`<select name="site" required aria-label="الموقع المراد تصديره"><option value="">اختر الموقع</option>${state.sites.map(s=>`<option value="${esc(s.id)}">${esc(s.name)} — ${esc(s.owner||'بدون جهة')}</option>`).join('')}</select>`,true)}${field('نوع التقرير','<select name="period" aria-label="نوع التقرير"><option value="daily">يومي — اليوم المختار فقط</option><option value="weekly">أسبوعي — حتى التاريخ المختار</option></select>')}${field('التاريخ',`<input type="date" name="day" value="${esc(state.day)}" required aria-label="تاريخ التقرير">`)}${field('صيغة الملف','<select name="format" aria-label="صيغة التقرير"><option value="xlsx">Excel</option><option value="pdf">PDF</option></select>')}</div><p class="hint" id="siteExportHint"></p><div class="form-actions"><button type="button" class="button secondary" id="cancelSiteExport">إلغاء</button><button type="submit" class="button primary">تنزيل التقرير</button></div></form>`);
 const form=$('siteExportForm');form.elements.site.value=siteId||'';form.elements.period.value=mode==='weekly'?'weekly':'daily';
 const hint=()=>{$('siteExportHint').textContent=form.elements.period.value==='daily'?'تقرير مستقل لليوم المحدد، يشمل كل صفوف الموقع وإجمالي اليوم.':'تقرير من الجمعة للخميس، بأعداد حتى التاريخ المحدد. يتضمن كل صفوف الموقع بغض النظر عن بحث الشاشة.';};
 form.elements.period.onchange=hint;hint();$('cancelSiteExport').onclick=closeModal;
 form.onsubmit=async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{const params=new URLSearchParams({site:form.elements.site.value,day:form.elements.day.value,period:form.elements.period.value});if(await download('/api/export/'+form.elements.format.value+'?'+params))closeModal();}finally{button.disabled=false;}};
}
$('date').onchange=()=>{if($('date').value)changeDay($('date').value);};
$('days').onclick=e=>{const b=e.target.closest('[data-day]');if(b)changeDay(b.dataset.day);};
$('search').oninput=render;$('site').onchange=render;$('owner').onchange=()=>{populateFilters();render();};
$('dailyTab').onclick=()=>{mode='daily';$('dailyTab').classList.add('selected');$('weeklyTab').classList.remove('selected');$('dailyTab').setAttribute('aria-selected','true');$('weeklyTab').setAttribute('aria-selected','false');render();};
$('weeklyTab').onclick=()=>{mode='weekly';$('weeklyTab').classList.add('selected');$('dailyTab').classList.remove('selected');$('dailyTab').setAttribute('aria-selected','false');$('weeklyTab').setAttribute('aria-selected','true');render();};
$('table').addEventListener('input',e=>{const input=e.target;if(!input.matches('[data-row]'))return;let raw=input.value.replace(/[٠-٩]/g,c=>String(c.charCodeAt(0)-1632));if(raw!==input.value)input.value=raw;if(!/^\d*$/.test(raw)||Number(raw)>1000000){input.setCustomValidity('أدخل عددًا صحيحًا من صفر إلى مليون');input.reportValidity();$('save').disabled=true;return;}input.setCustomValidity('');const value=raw===''?0:Number(raw),row=state.rows.find(r=>r.id===input.dataset.row),original=row.values[state.days.indexOf(state.day)];if(value===original)pending.delete(row.id);else pending.set(row.id,value);input.classList.toggle('dirty',pending.has(row.id));metrics();updatePending();});
$('table').addEventListener('focusout',e=>{if(e.target.matches('[data-row]')&&e.target.value==='')e.target.value='0';});
$('table').addEventListener('keydown',navigateQuantity);
$('table').onclick=e=>{const exportButton=e.target.closest('[data-export-site]');if(exportButton){exportSite(exportButton.dataset.exportSite);return;}const button=e.target.closest('[data-edit]');if(button)editRow(button.dataset.edit);};
$('save').onclick=save;$('discard').onclick=()=>{if(confirm('تجاهل التعديلات غير المحفوظة؟')){pending.clear();render();}};
$('newWeek').onclick=()=>{const next=new Date(state.week+'T12:00:00Z');next.setUTCDate(next.getUTCDate()+7);changeDay(next.toISOString().slice(0,10));};
$('addRow').onclick=()=>manage('row');$('navManage').onclick=management;$('navWork').onclick=()=>window.scrollTo({top:0,behavior:'smooth'});
$('closeModal').onclick=closeModal;
$('modalBody').onclick=e=>{const b=e.target.closest('[data-manage]');if(b){closeModal();manage(b.dataset.manage);}const p=e.target.closest('[data-party]');if(p){closeModal();partyForm(state.parties.find(x=>x.id===p.dataset.party));}};
$('navImport').onclick=()=>{if(mayLeave()){if(pending.size){pending.clear();render();}$('importFile').click();}};
$('importFile').onchange=e=>{if(e.target.files[0])importFile(e.target.files[0]);e.target.value='';};
$('excel').onclick=()=>exportFile('xlsx');$('pdf').onclick=()=>exportFile('pdf');$('backup').onclick=()=>download('/api/backup',true);
$('siteExport').onclick=()=>exportSite();
$('restore').onclick=()=>{if(mayLeave())$('restoreFile').click();};
$('restoreFile').onchange=async e=>{const file=e.target.files[0];e.target.value='';if(!file||!confirm('استعادة النسخة ستستبدل البيانات الحالية. سيتم حفظ نسخة احتياطية من الحالة الحالية أولًا. هل تريد المتابعة؟'))return;try{await upload(file,'/api/restore');closeModal();await load();toast('تمت استعادة النسخة');}catch(error){toast(error.message,true);}};
$('navHistory').onclick=async()=>{try{const history=await api('/api/history');modal('آخر التعديلات',history.map(item=>`<article class="history-item"><strong>${esc(item.action)}</strong><br><time>${esc(item.at)}</time><pre>${esc(JSON.stringify(JSON.parse(item.detail),null,2))}</pre></article>`).join('')||'<p>لا توجد تعديلات بعد.</p>');}catch(e){toast(e.message,true);}};
window.addEventListener('beforeunload',e=>{if(pending.size){e.preventDefault();e.returnValue='';}});
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='s'){e.preventDefault();save();}});
load();
