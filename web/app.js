'use strict';
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const normalize = value => String(value).normalize('NFKC').replace(/[\u064b-\u065f\u0670\u0640]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي').toLowerCase();
const days = ['الجمعة','السبت','الأحد','الإثنين','الثلاثاء','الأربعاء','الخميس'];
let state, mode='daily', pending=new Map(), busy=false, toastTimer;
function toast(message,error=false){$('toast').textContent=message;$('toast').className=error?'error':'';$('toast').style.display='block';clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').style.display='none',error?9000:4500);}
async function api(path,body){
 const response=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Kayan-Token':state?.token||window.KayanAuth.getState().user?.csrf_token||''},body:JSON.stringify(body)});
 const result=await response.json();if(!response.ok)throw new Error(result.error||'تعذر الاتصال');return result;
}
function mayLeave(){return !pending.size||confirm('فيه أعداد لسه ما اتحفظتش. تتجاهل التعديلات وتكمل؟');}
let stateRequest = 0;
let openingSites;
function openSites(){
 if(!openingSites){
  openingSites=load(state?.day || localToday(),true).finally(()=>{openingSites=null;});
 }
 return openingSites;
}
async function load(day,fromNavigation=false){
 const request=++stateRequest;
 try{busy=true;const result=await api('/api/state'+(day?'?day='+encodeURIComponent(day):''));
 if(request!==stateRequest||(fromNavigation && pending.size))return;
 state=result;pending.clear();$('date').value=result.day;populateFilters();render();}
 catch(e){if(request!==stateRequest)return;toast(e.message,true);if(!state)$('table').innerHTML='<div class="error-block">تعذر تحميل البيانات. تأكد أن البرنامج المحلي يعمل ثم أعد تحميل الصفحة.</div>';}
 finally{if(request===stateRequest){busy=false;updatePending();}}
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
  body+=`<tr class="site-heading"><td colspan="${mode==='daily'?4:10}"><div class="site-title"><span>${esc(group[0].site)} <span class="site-owner">${esc(group[0].owner||'بدون جهة')}</span></span><span class="site-tools"><button class="site-export" data-edit-site="${esc(group[0].site_id)}" aria-label="تعديل موقع ${esc(group[0].site)}">✎ تعديل الموقع</button><button class="site-export" data-order-site="${esc(group[0].site_id)}" aria-label="ترتيب صفوف ${esc(group[0].site)}">↕ ترتيب الصفوف</button><button class="site-export" data-export-site="${esc(group[0].site_id)}" aria-label="تصدير موقع ${esc(group[0].site)}">تصدير الموقع ↓</button></span></div></td></tr>`;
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
function siteForm(site){
 form(site?'تعديل الموقع':'إضافة موقع',field('اسم الموقع',`<input name="name" maxlength="240" required value="${esc(site?.name||'')}" aria-label="اسم الموقع">`,true)+field('الجهة (اختياري)',`<select name="owner_id"><option value="">بدون جهة</option>${options(state.organizations)}</select>`,true),site?'حفظ التعديل':'حفظ الموقع',f=>api('/api/manage',{kind:site?'site_edit':'site',id:site?.id,revision:state.revision,...Object.fromEntries(f)}));
 if(site)$('dialogForm').elements.owner_id.value=site.owner_id||'';
}
function organizationForm(org){
 form(org?'تعديل الجهة':'إضافة جهة',field('اسم الجهة',`<input name="name" maxlength="240" required value="${esc(org?.name||'')}" aria-label="اسم الجهة">`,true),org?'حفظ التعديل':'حفظ الجهة',f=>api('/api/manage',{kind:org?'organization_edit':'organization',id:org?.id,revision:state.revision,...Object.fromEntries(f)}));
}
function manage(kind){
 if(!mayLeave())return;
 if(pending.size){pending.clear();render();}
 if(kind==='row'){
  const sites=options(state.sites),parties=options(state.parties);
  form('إضافة صف للموقع',field('الموقع',`<select name="site_id" required aria-label="موقع الصف">${sites}</select>`)+field('المورد / الشخص (اختياري)',`<select name="party_id"><option value="">بدون ربط</option>${parties}</select>`)+field('عنوان الصف والتخصص','<input name="label" maxlength="240" required placeholder="مثال: مصطفى (حدادين) أو لودر" aria-label="عنوان الصف">',true),'إضافة الصف',f=>api('/api/manage',{kind,revision:state.revision,day:state.day,...Object.fromEntries(f)}),'<p class="hint">الصف هيظهر في الأسبوع كله. الأيام السابقة لتاريخ التسجيل المختار تُسجل صفرًا، وباقي الأيام تظل فارغة.</p>');
  if($('site').value)$('dialogForm').elements.site_id.value=$('site').value;
 }else if(kind==='site')siteForm();
 else if(kind==='organization')organizationForm();
 else if(kind==='party')partyForm();
}
function partyForm(party){
 form(party?'تعديل الشخص وأسماء الشهرة':'إضافة مورد أو شخص',field('الاسم',`<input name="name" required maxlength="240" value="${esc(party?.name||'')}" aria-label="اسم الشخص">`,true)+field('أسماء الشهرة (افصل بينها بفاصلة)',`<input name="aliases" value="${esc((party?.aliases||[]).join('، '))}" placeholder="أبو علي، محمد النجار" aria-label="أسماء الشهرة">`,true),'حفظ',f=>api('/api/manage',{kind:party?'party_edit':'party',id:party?.id,revision:state.revision,name:f.get('name'),aliases:f.get('aliases').split(/[,،]/).map(s=>s.trim()).filter(Boolean)}));
}
function management(){
 if(!mayLeave())return;if(pending.size){pending.clear();render();}
 const sitesHtml=state.sites.length?state.sites.map(s=>`<div class="history-item"><strong>${esc(s.name)}</strong> <span class="muted">${esc(s.owner||'بدون جهة')}</span> <button class="button secondary" data-site-edit="${esc(s.id)}">تعديل</button></div>`).join(''):'<p class="hint">لا توجد مواقع بعد.</p>';
 const orgsHtml=state.organizations.length?state.organizations.map(o=>`<div class="history-item"><strong>${esc(o.name)}</strong> <button class="button secondary" data-org-edit="${esc(o.id)}">تعديل</button></div>`).join(''):'<p class="hint">لا توجد جهات بعد.</p>';
 const partiesHtml=state.parties.length?state.parties.map(p=>`<div class="history-item">${esc(p.name)} <span class="muted">${p.aliases.map(esc).join(' · ')}</span><button class="button secondary" data-party="${p.id}">تعديل الأسماء</button></div>`).join(''):'<p class="hint">لم تضف أشخاصًا بعد. صفوف الإكسل محفوظة بأسمائها الأصلية؛ يمكنك ربطها من زر إدارة الصف.</p>';
 modal('الجهات والمواقع والصفوف',`<div class="manage-buttons"><button class="button primary" data-manage="row">＋ صف جديد</button><button class="button secondary" data-manage="site">＋ موقع</button><button class="button secondary" data-manage="organization">＋ جهة</button><button class="button secondary" data-manage="party">＋ مورد / شخص</button></div><p class="hint">اربط صفوف التخصصات بنفس الشخص ليظهر البحث بأسماء شهرته في كل صفوفه. الجهة والمورد اختياريان.</p><h3>المواقع (${state.sites.length})</h3>${sitesHtml}<h3>الجهات (${state.organizations.length})</h3>${orgsHtml}<h3>الأشخاص والموردون</h3>${partiesHtml}`);
}
function editRow(id){
 if(!mayLeave())return;if(pending.size){pending.clear();render();}
 const row=state.rows.find(r=>r.id===id);
 form('إدارة الصف',field('عنوان الصف',`<input name="label" value="${esc(row.label)}" maxlength="240" required>`,true)+field('المورد / الشخص',`<select name="party_id"><option value="">بدون ربط</option>${options(state.parties)}</select>`,true),'حفظ التعديل',f=>api('/api/manage',{kind:'row_edit',id,revision:state.revision,...Object.fromEntries(f)}),'<p class="hint">تعديل الاسم يطبق من الأسبوع المختار وما بعده. إيقاف الصف يحفظ أعداده ويمنع ترحيله للأسابيع التالية، أما الحذف فيزيل الصف من الأيام الصفرية والأيام المستقبلية مع الحفاظ على السجل السابق غير الصفري.</p><div class="manage-buttons"><button type="button" class="button secondary" id="archiveRow">إيقاف للأسابيع التالية</button><button type="button" class="button danger" id="deleteRow">حذف الصف</button></div>');
 $('dialogForm').elements.party_id.value=row.party_id||'';
 $('archiveRow').onclick=async()=>{if(!confirm('إيقاف الصف للأسابيع التالية مع الاحتفاظ ببياناته؟'))return;try{await api('/api/manage',{kind:'archive',id,revision:state.revision});closeModal();await load(state.day);toast('تم إيقاف الصف');}catch(e){$('formError').textContent=e.message;}};
 $('deleteRow').onclick=async()=>{if(!confirm('سيتم حذف الصف من الأسابيع التي بها صفر ومن جميع الأسابيع المستقبلية نهائيًا بحيث لا يظهر مرة أخرى (مع الحفاظ على الأيام السابقة التي سُجّلت بها أعداد أكبر من صفر). هل تريد المتابعة؟'))return;try{await api('/api/manage',{kind:'delete_row',id,force:true,revision:state.revision});closeModal();await load(state.day);toast('تم حذف الصف');}catch(e){$('formError').textContent=e.message;}};
}
async function save(){
 const invalid=document.querySelector('.quantity:invalid');if(invalid){invalid.reportValidity();return;}
 if(!pending.size||busy)return;busy=true;updatePending();
 try{await api('/api/save',{day:state.day,changes:[...pending].map(([id,value])=>({id,value})),revision:state.revision});await load(state.day);toast('تم حفظ أعداد اليوم');}
 catch(e){toast(e.message,true);}finally{busy=false;updatePending();}
}
async function upload(file,path){if(!state&&!window.KayanAuth.getState().require_auth)await openSites();const r=await fetch(path,{method:'POST',headers:{'X-Kayan-Token':state?.token||window.KayanAuth.getState().user?.csrf_token||''},body:file});const result=await r.json();if(!r.ok)throw new Error(result.error);return result;}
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
 try{const response=await fetch(url,post?{method:'POST',headers:{'X-Kayan-Token':state?.token||window.KayanAuth.getState().user?.csrf_token||'','Content-Type':'application/json'},body:'{}'}:{});if(!response.ok)throw new Error((await response.json()).error);const blob=await response.blob();const a=document.createElement('a');a.href=URL.createObjectURL(blob);const disposition=response.headers.get('Content-Disposition')||'',unicodeName=disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];a.download=unicodeName?decodeURIComponent(unicodeName):disposition.match(/filename="([^"]+)"/)?.[1]||'kayan-export';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);toast('تم تجهيز الملف للتنزيل');return true;}catch(e){toast(e.message,true);return false;}
}
function exportFile(fmt){const params=new URLSearchParams({day:state.day});if($('site').value)params.set('site',$('site').value);if($('owner').value)params.set('owner',$('owner').value);download('/api/export/'+fmt+'?'+params);}
function orderSite(siteId){
 if(!state||busy)return;
 const invalid=document.querySelector('.quantity:invalid');if(invalid){invalid.reportValidity();return;}
 const original=state.rows.filter(r=>r.site_id===siteId),draft=[...original],revision=state.revision;
 if(!original.length)return;
 let saving=false,dragged=null;
 modal('ترتيب صفوف '+original[0].site,`<p class="hint">اسحب الصف إلى مكانه، أو استخدم الأسهم. الترتيب يشمل كل صفوف الموقع ويطبق من الأسبوع المختار وما بعده، ويظهر في التصدير. أعدادك غير المحفوظة تبقى كما هي.</p><div id="orderList" class="order-list" role="list" aria-label="ترتيب صفوف الموقع"></div><p id="orderStatus" class="hint" aria-live="polite"></p><div id="orderError" class="form-error" role="alert"></div><div class="form-actions"><button id="resetOrder" class="button secondary">إعادة الترتيب السابق</button><button id="cancelOrder" class="button secondary">إلغاء</button><button id="saveOrder" class="button primary">حفظ الترتيب</button></div>`);
 const draw=(focusId,action='up')=>{
  $('orderList').innerHTML=draft.map((r,i)=>`<div class="order-row" role="listitem" draggable="${!saving}" data-order-id="${r.id}"><span class="order-grip" aria-hidden="true">⠿</span><span class="order-index">${i+1}</span><span class="order-name">${esc(r.label)}</span><span class="order-buttons">${[['first','⇈','أول القائمة',i===0],['up','↑','لأعلى',i===0],['down','↓','لأسفل',i===draft.length-1],['last','⇊','آخر القائمة',i===draft.length-1]].map(([key,icon,label,edge])=>`<button class="order-arrow" data-order-action="${key}" aria-label="${label}: ${esc(r.label)}" title="${label}" ${edge||saving?'disabled':''}>${icon}</button>`).join('')}</span></div>`).join('');
  const changed=draft.some((r,i)=>r.id!==original[i].id);$('saveOrder').disabled=saving||!changed;$('resetOrder').disabled=saving||!changed;
  if(focusId){const row=$('orderList').querySelector(`[data-order-id="${focusId}"]`);row.classList.add('order-moved');const button=row.querySelector(`[data-order-action="${action}"]:not(:disabled)`)||row.querySelector('button:not(:disabled)');button?.focus({preventScroll:true});row.scrollIntoView({block:'nearest'});}
 };
 const move=(id,to,action)=>{if(saving)return;const from=draft.findIndex(r=>r.id===id);if(from<0||to<0||to>=draft.length||from===to)return;draft.splice(to,0,draft.splice(from,1)[0]);draw(id,action);$('orderStatus').textContent=`${draft[to].label} — الموضع ${to+1} من ${draft.length}`;};
 $('orderList').onclick=e=>{const button=e.target.closest('[data-order-action]');if(!button||button.disabled)return;const id=button.closest('[data-order-id]').dataset.orderId,i=draft.findIndex(r=>r.id===id),action=button.dataset.orderAction;move(id,({first:0,up:i-1,down:i+1,last:draft.length-1})[action],action);};
 $('orderList').ondragstart=e=>{const row=e.target.closest('[data-order-id]');if(!row||saving){e.preventDefault();return;}dragged=row.dataset.orderId;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',dragged);row.classList.add('order-dragging');};
 $('orderList').ondragover=e=>{const row=e.target.closest('[data-order-id]');if(!dragged||!row||saving)return;e.preventDefault();e.dataTransfer.dropEffect='move';$('orderList').querySelectorAll('.order-target').forEach(r=>r.classList.remove('order-target'));row.classList.add('order-target');};
 $('orderList').ondrop=e=>{e.preventDefault();const row=e.target.closest('[data-order-id]');if(dragged&&row)move(dragged,draft.findIndex(r=>r.id===row.dataset.orderId));dragged=null;};
 $('orderList').ondragend=()=>{dragged=null;$('orderList').querySelectorAll('.order-dragging,.order-target').forEach(r=>r.classList.remove('order-dragging','order-target'));};
 $('resetOrder').onclick=()=>{draft.splice(0,draft.length,...original);draw();$('orderStatus').textContent='تمت إعادة الترتيب السابق؛ لم يتم الحفظ بعد.';};
 $('cancelOrder').onclick=closeModal;
 $('saveOrder').onclick=async()=>{
  if(saving)return;saving=true;busy=true;draw();$('orderError').textContent='';$('cancelOrder').disabled=true;$('closeModal').disabled=true;
  const preventCancel=e=>e.preventDefault();$('modal').addEventListener('cancel',preventCancel);
  try{const result=await api('/api/rows/reorder',{day:state.day,site_id:siteId,row_ids:draft.map(r=>r.id),revision});let i=0;state.rows=state.rows.map(r=>r.site_id===siteId?draft[i++]:r);state.revision=result.revision;closeModal();render();toast('تم حفظ ترتيب الصفوف — الأعداد لم تتغير');}
  catch(e){$('orderError').textContent=e.message;}
  finally{saving=false;busy=false;$('closeModal').disabled=false;$('modal').removeEventListener('cancel',preventCancel);if($('modal').open){$('cancelOrder').disabled=false;draw();}updatePending();}
 };
 draw();
}
function exportSite(siteId=$('site').value){
 if(!state||busy)return;
 if(pending.size||document.querySelector('.quantity:invalid')){toast('احفظ الأعداد أو صححها قبل تصدير التقرير.',true);return;}
 modal('تصدير تقرير موقع',`<form id="siteExportForm"><div class="form-grid">${field('الموقع',`<select name="site" required aria-label="الموقع المراد تصديره"><option value="">اختر الموقع</option>${state.sites.map(s=>`<option value="${esc(s.id)}">${esc(s.name)} — ${esc(s.owner||'بدون جهة')}</option>`).join('')}</select>`,true)}${field('نوع التقرير','<select name="period" aria-label="نوع التقرير"><option value="daily">يومي — اليوم المختار فقط</option><option value="weekly">أسبوعي — حتى التاريخ المختار</option></select>')}${field('التاريخ',`<input type="date" name="day" value="${esc(state.day)}" required aria-label="تاريخ التقرير">`)}${field('صيغة الملف','<select name="format" aria-label="صيغة التقرير"><option value="xlsx">Excel</option><option value="pdf">PDF</option></select>')}</div><p class="hint" id="siteExportHint"></p><div class="form-actions"><button type="button" class="button secondary" id="cancelSiteExport">إلغاء</button><button type="submit" class="button primary">تنزيل التقرير</button></div></form>`);
 const form=$('siteExportForm');form.elements.site.value=siteId||'';form.elements.period.value=mode==='weekly'?'weekly':'daily';
 const hint=()=>{$('siteExportHint').textContent=form.elements.period.value==='daily'?'تقرير مستقل لليوم المحدد، يشمل كل صفوف الموقع وإجمالي اليوم.':'تقرير من الجمعة للخميس، بأعداد حتى التاريخ المحدد. يتضمن كل صفوف الموقع بغض النظر عن بحث الشاشة.';};
 form.elements.period.onchange=hint;hint();$('cancelSiteExport').onclick=closeModal;
 form.onsubmit=async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{const params=new URLSearchParams({site:form.elements.site.value,day:form.elements.day.value,period:form.elements.period.value});if(await download('/api/export/'+form.elements.format.value+'?'+params))closeModal();}finally{button.disabled=false;}};
}
function openRangeExport(totals=false){
 if(!state||busy)return;
 if(pending.size){toast('احفظ التعديلات قبل تصدير التقرير.',true);return;}
 // Default: last 7 days ending on current state.day
 const endDefault=state.day;
 const startDefault=(()=>{const d=new Date(state.day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()-6);return d.toISOString().slice(0,10);})();
 const siteOptions=state.sites.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}${s.owner?' — '+esc(s.owner):''}</option>`).join('');
 const ownerOptions=state.organizations.map(o=>`<option value="${esc(o.id)}">${esc(o.name)}</option>`).join('');
 modal(totals?'طباعة إجمالي المقاولين':'تصدير تقرير نطاق زمني',`<form id="rangeExportForm"><div class="form-grid">
  ${totals?field('الفترة','<select id="totalPeriod" aria-label="الفترة"><option value="week">أسبوع كامل (الجمعة إلى الخميس)</option><option value="range">من يوم إلى يوم</option></select>',true):''}
  ${field('من تاريخ',`<input type="date" name="from" id="rangeFrom" value="${esc(startDefault)}" required aria-label="تاريخ البداية">`)}\
  ${field('إلى تاريخ',`<input type="date" name="to" id="rangeTo" value="${esc(endDefault)}" required aria-label="تاريخ النهاية">`)}\
  ${field('الموقع (اختياري)',`<select name="site" id="rangeSite" aria-label="فلتر الموقع"><option value="">كل المواقع</option>${siteOptions}</select>`)}\
  ${field('الجهة (اختياري)',`<select name="owner" id="rangeOwner" aria-label="فلتر الجهة"><option value="">كل الجهات</option><option value="none">بدون جهة</option>${ownerOptions}</select>`)}\
  ${totals?'<input type="hidden" name="format" value="pdf">':field('صيغة الملف',`<select name="format" aria-label="صيغة التقرير" ><option value="xlsx">Excel (XLSX)</option><option value="pdf">PDF</option></select>`)}\
 </div>
 <p class="hint" id="rangeDaysHint" style="margin:6px 0 0;"></p>
 <div class="form-error" id="rangeError" role="alert"></div>
 <div class="form-actions"><button type="button" class="button secondary" id="cancelRange">إلغاء</button><button type="submit" class="button primary" id="submitRange">${totals?"فتح PDF للطباعة":"تنزيل التقرير"}</button></div>
</form>`);
 const updateHint=()=>{
  const f=$('rangeFrom').value,t=$('rangeTo').value;
  if(!f||!t){$('rangeDaysHint').textContent='';return;}
  const days=Math.round((new Date(t)-new Date(f))/86400000)+1;
  if(days<1){$('rangeDaysHint').innerHTML='<span style="color:#c0392b">⚠ تاريخ البداية يجب أن يكون قبل تاريخ النهاية</span>';return;}
  const warn=days>30?` <span style="color:#e67e22">· لتحسين الأداء يُفضّل ≤30 يومًا</span>`:'';
  $('rangeDaysHint').innerHTML=`<span style="color:#526579">النطاق: <strong>${days}</strong> يوم${warn}</span>${totals?'<br>جدول لكل موقع بإجمالي البنود غير الصفرية، ثم ملخص لكل المواقع.':''}`;
 };
 const start=$('rangeFrom'),end=$('rangeTo');
 function syncDates(){
  if(totals && $('totalPeriod').value==='week' && start.valueAsDate){
   const d=start.valueAsDate;
   d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+2)%7);
   start.valueAsDate=d;
   d.setUTCDate(d.getUTCDate()+6);
   end.valueAsDate=d;
  }
  updateHint();
 }
 if(totals){
  const period=$('totalPeriod');
  start.value=state.days[0];
  period.onchange=()=>{
   end.readOnly=period.value==='week';
   start.previousElementSibling.textContent=end.readOnly?'اختر أي يوم في الأسبوع':'من تاريخ';
   syncDates();
  };
  period.onchange();
 }
 start.onchange=syncDates;
 start.oninput=end.oninput=updateHint;
 updateHint();
 // Auto-link owner→site filter
 $('rangeOwner').onchange=()=>{
  const oid=$('rangeOwner').value;
  const siteSel=$('rangeSite');
  const prev=siteSel.value;
  siteSel.innerHTML='<option value="">كل المواقع</option>'+state.sites.filter(s=>!oid||(s.owner_id||'none')===oid).map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  if([...siteSel.options].some(o=>o.value===prev))siteSel.value=prev;
 };
 $('cancelRange').onclick=closeModal;
 $('rangeExportForm').onsubmit=async e=>{
  e.preventDefault();const btn=$('submitRange');btn.disabled=true;$('rangeError').textContent='';
  syncDates();
  const fd=new FormData(e.target);
  const from=fd.get('from'),to=fd.get('to'),site=fd.get('site'),owner=fd.get('owner'),fmt=fd.get('format');
  const days=Math.round((new Date(to)-new Date(from))/86400000)+1;
  if(days<1){$('rangeError').textContent='تاريخ البداية يجب أن يكون قبل تاريخ النهاية';btn.disabled=false;return;}
  if(days>90){$('rangeError').textContent='النطاق لا يتجاوز 90 يومًا';btn.disabled=false;return;}
  const params=new URLSearchParams({from,to});
  if(site)params.set('site',site);
  if(owner)params.set('owner',owner);
  const url='/api/export/range/'+fmt+'?'+params;
  try{
   if(totals){
    const preview=window.open('about:blank','_blank');
    try{
     const response=await fetch(url+'&summary=contractors&period='+$('totalPeriod').value);
     if(!response.ok)throw new Error((await response.json()).error);
     const pdf=URL.createObjectURL(await response.blob());
     if(preview && !preview.closed)preview.location.replace(pdf);
     else{
      const link=document.createElement('a');
      link.href=pdf;link.download=`إجمالي-المقاولين-${from}-${to}.pdf`;link.click();
     }
     setTimeout(()=>URL.revokeObjectURL(pdf),300000);
     closeModal();
    }catch(err){preview?.close();throw err;}
   }else if(await download(url))closeModal();
  }
  catch(err){$('rangeError').textContent=err.message;}
  finally{btn.disabled=false;}
 };
}
$('date').onchange=()=>{if($('date').value)changeDay($('date').value);};
$('days').onclick=e=>{const b=e.target.closest('[data-day]');if(b)changeDay(b.dataset.day);};
$('search').oninput=render;$('site').onchange=render;$('owner').onchange=()=>{populateFilters();render();};
$('dailyTab').onclick=()=>{mode='daily';$('dailyTab').classList.add('selected');$('weeklyTab').classList.remove('selected');$('dailyTab').setAttribute('aria-selected','true');$('weeklyTab').setAttribute('aria-selected','false');render();};
$('weeklyTab').onclick=()=>{mode='weekly';$('weeklyTab').classList.add('selected');$('dailyTab').classList.remove('selected');$('dailyTab').setAttribute('aria-selected','false');$('weeklyTab').setAttribute('aria-selected','true');render();};
$('table').addEventListener('input',e=>{const input=e.target;if(!input.matches('[data-row]'))return;let raw=input.value.replace(/[٠-٩]/g,c=>String(c.charCodeAt(0)-1632));if(raw!==input.value)input.value=raw;if(!/^\d*$/.test(raw)||Number(raw)>1000000){input.setCustomValidity('أدخل عددًا صحيحًا من صفر إلى مليون');input.reportValidity();$('save').disabled=true;return;}input.setCustomValidity('');const value=raw===''?0:Number(raw),row=state.rows.find(r=>r.id===input.dataset.row),original=row.values[state.days.indexOf(state.day)];if(value===original)pending.delete(row.id);else pending.set(row.id,value);input.classList.toggle('dirty',pending.has(row.id));metrics();updatePending();});
$('table').addEventListener('focusout',e=>{if(e.target.matches('[data-row]')&&e.target.value==='')e.target.value='0';});
$('table').addEventListener('keydown',navigateQuantity);
$('table').onclick=e=>{const editSiteButton=e.target.closest('[data-edit-site]');if(editSiteButton){const s=state.sites.find(x=>x.id===editSiteButton.dataset.editSite);if(s)siteForm(s);return;}const orderButton=e.target.closest('[data-order-site]');if(orderButton){orderSite(orderButton.dataset.orderSite);return;}const exportButton=e.target.closest('[data-export-site]');if(exportButton){exportSite(exportButton.dataset.exportSite);return;}const button=e.target.closest('[data-edit]');if(button)editRow(button.dataset.edit);};
$('save').onclick=save;$('discard').onclick=()=>{if(confirm('تجاهل التعديلات غير المحفوظة؟')){pending.clear();render();}};
$('newWeek').onclick=()=>{const next=new Date(state.week+'T12:00:00Z');next.setUTCDate(next.getUTCDate()+7);changeDay(next.toISOString().slice(0,10));};
$('addRow').onclick=()=>manage('row');$('navManage').onclick=async()=>{if(!state)await openSites();if(state)management();};$('navWork').onclick=()=>window.scrollTo({top:0,behavior:'smooth'});
$('closeModal').onclick=closeModal;
$('modalBody').onclick=e=>{const b=e.target.closest('[data-manage]');if(b){closeModal();manage(b.dataset.manage);}const p=e.target.closest('[data-party]');if(p){closeModal();partyForm(state.parties.find(x=>x.id===p.dataset.party));}const s=e.target.closest('[data-site-edit]');if(s){closeModal();siteForm(state.sites.find(x=>x.id===s.dataset.siteEdit));}const o=e.target.closest('[data-org-edit]');if(o){closeModal();organizationForm(state.organizations.find(x=>x.id===o.dataset.orgEdit));}};
$('navImport').onclick=()=>{if(mayLeave()){if(pending.size){pending.clear();render();}$('importFile').click();}};
$('importFile').onchange=e=>{if(e.target.files[0])importFile(e.target.files[0]);e.target.value='';};
$('excel').onclick=()=>exportFile('xlsx');$('pdf').onclick=()=>exportFile('pdf');$('backup').onclick=async()=>{if(!state&&!window.KayanAuth.getState().require_auth)await openSites();await download('/api/backup',true);};
$('siteExport').onclick=()=>exportSite();
$('rangeExport').onclick=()=>openRangeExport();
$('contractorExport').onclick=()=>openRangeExport(true);
$('restore').onclick=()=>{if(mayLeave())$('restoreFile').click();};
$('restoreFile').onchange=async e=>{const file=e.target.files[0];e.target.value='';if(!file||!confirm('استعادة النسخة ستستبدل البيانات الحالية. سيتم حفظ نسخة احتياطية من الحالة الحالية أولًا. هل تريد المتابعة؟'))return;try{await upload(file,'/api/restore');closeModal();await load();toast('تمت استعادة النسخة');}catch(error){toast(error.message,true);}};
$('navHistory').onclick=async()=>{try{const history=await api('/api/history');modal('آخر التعديلات',history.map(item=>`<article class="history-item"><strong>${esc(item.action)}</strong><br><time>${esc(item.at)}</time><pre>${esc(JSON.stringify(JSON.parse(item.detail),null,2))}</pre></article>`).join('')||'<p>لا توجد تعديلات بعد.</p>');}catch(e){toast(e.message,true);}};
window.addEventListener('beforeunload',e=>{if(pending.size){e.preventDefault();e.returnValue='';}});
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='s'){e.preventDefault();save();}});
// Restore the current screen only after its handlers and initial data are ready.
function localToday(){
 const now=new Date();
 const two=n=>String(n).padStart(2,'0');
 return `${now.getFullYear()}-${two(now.getMonth()+1)}-${two(now.getDate())}`;
}
function buildHome(){
 const {user,require_auth,system_settings:settings}=window.KayanAuth.getState();
 const readOnly=settings?.read_only_mode && user?.role_id!=='admin';
 if(!require_auth&&!user)$('navUsers').hidden=true;
 const sections=[
  ['التشغيل والمتابعة',[
   ['navWork','قوة المواقع والمعدات','الأعداد اليومية والأسبوعية لكل موقع'],
   ['navWorks','جدول الأعمال والمتابعة','المهام وحالة التنفيذ والمواعيد'],
   ['navFleet','السيارات والصيانة','سجل السيارات والتكاليف والصيانة'],
   ['navSiteReports','تقرير أعمال موقع','توثيق أعمال اليوم بالصور']
  ]],
  ['التقارير والبيانات',[
   ['siteExport','تصدير تقرير موقع','تقرير يومي أو أسبوعي لموقع محدد'],
   ['contractorExport','طباعة بالإجمالي','إجمالي المقاولين لأسبوع أو فترة محددة'],
   ['rangeExport','تقرير فترة زمنية','تجميع بيانات المواقع بين تاريخين'],
   ['navImport','استيراد ملف Excel','مراجعة بيانات الملف قبل اعتمادها'],
   ['navHistory','سجل التعديلات','متابعة آخر التغييرات في النظام']
  ]],
  ['الإدارة والإعدادات',[
   ['navManage','الجهات والمواقع والصفوف','إدارة بيانات المواقع والمقاولين والمعدات'],
   ['navUsers','المستخدمون والإعدادات','الحسابات والأدوار وصلاحيات الوصول'],
   ['backup','نسخة احتياطية','تنزيل نسخة من بيانات النظام'],
   ['restore','استعادة نسخة','استرجاع البيانات من نسخة محفوظة']
  ]]
 ];
 $('homeGreeting').textContent=user?.display_name?'أهلًا، '+user.display_name:'مرحبًا بك في كيان';
 $('homeDate').textContent=new Intl.DateTimeFormat('ar-EG',{weekday:'long',day:'numeric',month:'long',year:'numeric'}).format(new Date());
 const svg=body=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
 const icons={
  siteExport:svg('<path d="M14 3H5v18h14V8l-5-5v5h5M12 11v7m-3-3 3 3 3-3"/>'),
  contractorExport:svg('<path d="M6 9V3h12v6M6 17H3V9h18v8h-3M6 14h12v7H6z"/>'),
  rangeExport:svg('<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18M7 15h10"/>')
 };
 const lock=svg('<rect x="4" y="10" width="16" height="11" rx="3"/><path d="M7 10V7a5 5 0 0 1 10 0v3m-5 4v3"/>');
 const arrow=svg('<path d="M20 12H4m7-7-7 7 7 7"/>');
 const container=$('homeServices');
 for(const [title,items] of sections){
  const section=document.createElement('section');
  section.innerHTML=`<h2>${title}</h2><div class="service-grid"></div>`;
  for(const [id,label,description] of items){
   const target=$(id);
   const exportAction=id in icons;
   const restricted=target.hidden || (exportAction && $('navWork').hidden);
   const unavailable=id==='navUsers'&&!require_auth&&!user;
   const blocked=readOnly && ['navImport','restore','backup'].includes(id);
   const reason=unavailable?'غير متاحة محليًا':restricted?'ليست لديك صلاحية':blocked?'وضع القراءة فقط':'';
   const card=document.createElement('button');
   card.type='button';
   card.className='service-card';
   card.dataset.service=id;
   card.disabled=!!reason;
   const icon=icons[id]||target.querySelector('.nav-ico')?.innerHTML||arrow;
   card.innerHTML=`<span class="service-head"><span class="service-icon" aria-hidden="true">${icon}</span><span class="service-status">${reason?lock+reason:arrow}</span></span><strong>${label}</strong><span class="service-description">${description}</span>`;
   card.onclick=async()=>{
    if(target.hidden||card.disabled)return;
    if(exportAction&&!state){await openSites();if(!state)return;}
    target.click();
   };
   section.lastElementChild.append(card);
  }
  container.append(section);
 }
}

function startNavigation(){
 buildHome();
 $('navHome').onclick=()=>{
  document.body.classList.remove('works-mode','fleet-mode','site-reports-mode');
  for(const id of ['worksPanel','fleetPanel','siteReportsPanel'])$(id).hidden=true;
  $('navHome').classList.add('active');
 };
 const routes={navHome:'#home',navWork:'#sites',navWorks:'#works',navFleet:'#fleet',navSiteReports:'#site-reports'};
 const sidebar=document.querySelector('.sidebar');
 const notice=document.createElement('section');
 notice.id='accessNotice';
 notice.hidden=true;
 notice.setAttribute('role','alert');
 notice.innerHTML='<h2>ليس لديك صلاحية للوصول إلى هذه الصفحة</h2><p>اختر صفحة متاحة من القائمة أو تواصل مع مدير النظام.</p>';
 document.body.append(notice);
 function deny(){
  $('mobileTitle').textContent='غير مصرح بالدخول';
  notice.hidden=false;
  document.body.classList.add('access-denied');
 }
 sidebar.addEventListener('click',event=>{
  const button=event.target.closest('button.nav');
  if(button?.hidden){
   event.preventDefault();
   event.stopImmediatePropagation();
   deny();
  }
 },true);
 sidebar.addEventListener('click',event=>{
  const button=event.target.closest('button');
  if(!button||!routes[button.id]||!button.classList.contains('active')||event.defaultPrevented)return;
  const home=button.id==='navHome';
  $('homePanel').hidden=!home;
  $('sitesPanel').hidden=button.id!=='navWork' || $('navWork').hidden;
  document.body.classList.toggle('home-mode',home);
  for(const id of Object.keys(routes))$(id).classList.toggle('active',id===button.id);
  window.scrollTo(0,0);
  $('mobileTitle').textContent=button.textContent.trim();
  document.title='كيان | '+button.textContent.trim();
  notice.hidden=true;
  document.body.classList.remove('access-denied');
  history.replaceState(null,'',location.pathname+location.search+routes[button.id]);
 });
 function route(){
  const ids=Object.keys(routes);
  const id=location.hash ? ids.find(key=>routes[key]===location.hash) : 'navHome';
  if(!id||$(id).hidden)return deny();
  $(id).click();
 }
 window.addEventListener('hashchange',route);
 route();
}
