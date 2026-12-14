'use strict';
(() => {
 let fleet, selected='', saving=false, request=0;
 const money=n=>(n/100).toLocaleString('ar-EG',{minimumFractionDigits:2,maximumFractionDigits:2});
 const today=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
 const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
 const nav=document.createElement('button');nav.className='nav';nav.id='navFleet';nav.innerHTML='<span class="nav-ico" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M5 17h14v-5l-2-5H7l-2 5v5z"/><circle cx="7.5" cy="17.5" r="1.5"/><circle cx="16.5" cy="17.5" r="1.5"/></svg></span><span>السيارات والصيانة</span>';$('navWork').after(nav);
 const panel=document.createElement('section');panel.id='fleetPanel';panel.hidden=true;document.querySelector('main').append(panel);
 panel.innerHTML=`<header class="topbar"><span>إدارة السيارات / الصيانة والتشغيل</span><button class="button secondary" id="fleetRefresh">تحديث البيانات ↻</button></header>
 <section class="page-heading"><div><p class="eyebrow">سجل الأسطول</p><h1>السيارات والصيانة</h1><p>متابعة أسبوعية وشهرية للأعمال والتكاليف وبيانات السائقين</p></div><button class="button primary" id="vehicleAdd">＋ إضافة سيارة</button></section>
 <section class="period-panel fleet-period"><label>الفترة<select id="fleetPeriod"><option value="all">كل السجل</option><option value="week">أسبوعي</option><option value="month">شهري</option><option value="custom">فترة مخصصة</option></select></label><label>تاريخ مرجعي<input type="date" id="fleetAnchor"></label><label>من<input type="date" id="fleetStart"></label><label>إلى<input type="date" id="fleetEnd"></label><button class="button primary" id="fleetApply">عرض الفترة</button></section>
 <section class="metrics" id="fleetMetrics"></section>
 <section class="workspace"><div class="workspace-top"><h2>دليل السيارات</h2><div class="heading-actions"><button class="button secondary" data-fleet-export="xlsx">Excel لكل السيارات ↓</button><button class="button secondary" data-fleet-export="pdf">PDF لكل السيارات ↓</button></div></div><div class="filters"><div class="search"><input type="search" id="fleetSearch" placeholder="ابحث باسم السيارة أو رقمها أو السائق…" aria-label="بحث السيارات"></div></div><div id="vehicleList" class="fleet-cards"></div></section>
 <section id="vehicleDetail" class="workspace fleet-detail"></section>`;
 $('fleetAnchor').value=today();
 function params(){const p=new URLSearchParams();if(fleet?.start)p.set('start',fleet.start);if(fleet?.end)p.set('end',fleet.end);return p;}
 async function refresh(){
  const ticket=++request;
  const p=new URLSearchParams();if($('fleetStart').value)p.set('start',$('fleetStart').value);if($('fleetEnd').value)p.set('end',$('fleetEnd').value);
  try{const result=await api('/api/fleet?'+p);if(ticket!==request)return;fleet=result;draw();}catch(e){toast(e.message,true);}
 }
 function periodChange(){
  const type=$('fleetPeriod').value, d=new Date(($('fleetAnchor').value||today())+'T12:00:00');
  let a='',b='';
  if(type==='week'){d.setDate(d.getDate()-((d.getDay()+2)%7));a=iso(d);d.setDate(d.getDate()+6);b=iso(d);}
  if(type==='month'){a=iso(new Date(d.getFullYear(),d.getMonth(),1));b=iso(new Date(d.getFullYear(),d.getMonth()+1,0));}
  if(type!=='custom'){$('fleetStart').value=a;$('fleetEnd').value=b;}
  $('fleetAnchor').disabled=!['week','month'].includes(type);
  $('fleetStart').disabled=$('fleetEnd').disabled=type!=='custom';
 }
 function license(v){const days=Math.round((new Date(v.license_expiry+'T12:00:00')-new Date(today()+'T12:00:00'))/86400000);return days<0?['منتهية','expired']:days<=30?['تنتهي خلال '+days+' يوم','soon']:['سارية','valid'];}
 function draw(){
  const vs=fleet.vehicles, records=vs.reduce((n,v)=>n+v.records.length,0), alerts=vs.filter(v=>license(v)[1]!=='valid').length;
  $('fleetMetrics').innerHTML=[['السيارات المسجلة',vs.length,'كل سيارات الشركة'],['عمليات الصيانة',records,'خلال الفترة المعروضة'],['تكلفة الفترة (ج.م)',money(fleet.total_cents),'مجموع تكاليف الصيانة'],['رخص تحتاج متابعة',alerts,'منتهية أو تنتهي خلال 30 يومًا'],['مكونات تحتاج متابعة',vs.reduce((n,v)=>n+(v.lifetime_alerts||0),0),'مستحقة أو تستحق خلال 30 يومًا']].map(([t,n,h])=>`<article><span>${t}</span><strong>${n}</strong><small>${h}</small></article>`).join('');
  const q=normalize($('fleetSearch').value), shown=vs.filter(v=>normalize(v.name+' '+v.plate+' '+v.model+' '+v.driver).includes(q));
  $('vehicleList').innerHTML=shown.map(v=>{const [label,status]=license(v);return `<button class="fleet-card ${selected===v.id?'chosen':''}" data-vehicle="${v.id}"><span class="fleet-badge ${status}">رخصة ${label}</span>${v.lifetime_alerts?`<span class="fleet-badge soon">${v.lifetime_alerts} مكون يحتاج متابعة</span>`:""}<h3>${esc(v.name)}</h3><strong>${esc(v.plate)}</strong><p>${esc(v.model)} · ${esc(v.driver)}</p><div>${v.records.length} صيانة <b>${money(v.total_cents)} ج.م</b></div></button>`;}).join('')||'<div class="empty">'+(vs.length?'لا توجد سيارات تطابق البحث.':'ابدأ بإضافة أول سيارة وبيانات سائقها، ثم سجل أعمال الصيانة.')+'</div>';
  const v=vs.find(v=>v.id===selected);$('vehicleDetail').hidden=!v;if(!v)return;
  $('vehicleDetail').innerHTML=`<div class="workspace-top"><div><p class="eyebrow">ملف السيارة</p><h2>${esc(v.name)} — ${esc(v.plate)}</h2></div><div class="heading-actions"><button class="button secondary" id="vehicleEdit">تعديل البيانات</button><button class="button danger" id="vehicleDelete">حذف السيارة</button></div></div><div class="fleet-data">${[['النوع / الموديل',v.model],['السائق',v.driver],['التواصل',v.phone],['الرقم القومي',v.national_id],['انتهاء الرخصة',v.license_expiry]].map(([k,x])=>`<div><small>${k}</small><strong>${esc(x)}</strong></div>`).join('')}</div><div class="filters"><button class="button primary" id="recordAdd">＋ إضافة صيانة</button><button class="button secondary" data-fleet-export="xlsx" data-single="true">Excel للسيارة ↓</button><button class="button secondary" data-fleet-export="pdf" data-single="true">PDF للسيارة ↓</button><span>إجمالي الفترة: <b>${money(v.total_cents)} ج.م</b></span></div><div class="table-wrap"><table><thead><tr><th>التاريخ</th><th>نوع الصيانة</th><th>بيانات الأعمال والتغييرات والتركيبات</th><th>التكلفة (ج.م)</th><th>إجراءات</th></tr></thead><tbody>${[...v.records].reverse().map(r=>`<tr><td>${r.day}</td><td>${esc(r.kind)}</td><td class="fleet-notes">${esc(r.details)}</td><td>${money(r.cost_cents)}</td><td><button class="site-export" data-edit-record="${r.id}">تعديل</button> <button class="site-export" data-delete-record="${r.id}">حذف</button></td></tr>`).join('')||'<tr><td colspan="5" class="empty">لا توجد أعمال صيانة في الفترة المختارة.</td></tr>'}</tbody></table></div><p class="hint fleet-footnote">التصدير يضم بيانات السيارة والسائق وكل سجلات الفترة المعروضة. اختر «كل السجل» لتصدير التاريخ بالكامل.</p>`;
  $('vehicleDetail').insertAdjacentHTML('beforeend',`<section class="lifetime-section"><div class="workspace-top"><div><p class="eyebrow">متابعة المكونات</p><h2>العمر الافتراضي ومواعيد الاستبدال</h2><p class="hint">${v.lifetime_alerts||0} بند يحتاج متابعة · الحالة حتى ${esc(fleet.as_of)}</p></div><button class="button primary" id="lifetimeAdd">＋ إضافة بند</button></div><p class="hint fleet-footnote">سجّل الموعد المتوقع لكل مكون حسب بياناته. تنبيه قبل الموعد بـ30 يومًا. هذه البنود مستقلة عن فلتر فترة الصيانة وتظهر كاملة في جدول منفصل بالتقرير.</p><div class="table-wrap"><table><thead><tr><th>البند</th><th>تاريخ التركيب</th><th>الاستبدال المتوقع / الانتهاء</th><th>الحالة</th><th>ملاحظات</th><th>إجراءات</th></tr></thead><tbody>${(v.lifetimes||[]).map(r=>`<tr><td><strong>${esc(r.name)}</strong></td><td>${esc(r.installed_on||'غير محدد')}</td><td>${esc(r.due_on)}</td><td><span class="fleet-badge ${esc(r.status)}">${esc(r.status_label)}</span></td><td class="fleet-notes">${esc(r.notes||'—')}</td><td><button class="site-export" data-edit-lifetime="${r.id}">تعديل</button> <button class="site-export" data-delete-lifetime="${r.id}">حذف</button></td></tr>`).join('')||'<tr><td colspan="6" class="empty">أضف البطارية أو الكاوتش أو أي مكون آخر لمتابعة موعد استبداله.</td></tr>'}</tbody></table></div></section>`);
  $('lifetimeAdd').onclick=()=>lifetimeForm(v);
  $('vehicleEdit').onclick=()=>vehicleForm(v);$('vehicleDelete').onclick=()=>remove('vehicle_delete',v.id,`حذف السيارة «${v.name}» وكل سجلات صيانتها وبنود العمر الافتراضي نهائيًا؟ يُنصح بتنزيل نسخة احتياطية أولًا.`);$('recordAdd').onclick=()=>recordForm(v);
 }
 async function write(payload){
  const response=await fetch('/api/fleet',{method:'POST',headers:{'Content-Type':'application/json','X-Kayan-Token':fleet.token},body:JSON.stringify({...payload,revision:fleet.revision})});
  const result=await response.json();if(!response.ok)throw new Error(result.error);return result;
 }
 function form(title,html,submit){
  modal(title,`<form id="fleetForm"><div class="form-grid">${html}</div><p id="fleetError" class="form-error" role="alert"></p><div class="form-actions"><button type="button" class="button secondary" id="fleetCancel">إلغاء</button><button class="button primary" type="submit">حفظ البيانات</button></div></form>`);
  $('fleetCancel').onclick=closeModal;
  $('fleetForm').onsubmit=async e=>{e.preventDefault();if(saving)return;saving=true;const button=e.submitter;button.disabled=true;try{await submit(Object.fromEntries(new FormData(e.target)));closeModal();await refresh();toast('تم الحفظ بنجاح');}catch(error){$('fleetError').textContent=error.message;}finally{saving=false;button.disabled=false;}};
 }
 function field(key,label,value='',type='text',extra='',required=true){return `<div class="field"><label for="fleet-${key}">${label}</label><input id="fleet-${key}" name="${key}" type="${type}" value="${esc(value)}" ${required?'required':''} maxlength="240" ${extra}></div>`;}
 function lifetimeForm(v,r={}){form(r.id?'تعديل بند العمر الافتراضي':'إضافة بند — '+v.name,
  field('name','اسم البند',r.name||'','text','list="lifetimeNames"')+'<datalist id="lifetimeNames"><option value="البطارية"><option value="الكاوتش الأمامي"><option value="الكاوتش الخلفي"><option value="سير الكاتينة"><option value="طفاية الحريق"></datalist>'+field('installed_on','تاريخ التركيب (اختياري)',r.installed_on||'','date','',false)+field('due_on','تاريخ الاستبدال المتوقع / الانتهاء',r.due_on||'','date')+`<div class="field full"><label for="fleet-lifetime-notes">ملاحظات (اختياري)</label><textarea id="fleet-lifetime-notes" name="notes" maxlength="1000" rows="3" placeholder="الماركة، الضمان، مواصفات المكون أو ملاحظات المتابعة">${esc(r.notes||'')}</textarea><small>بعد الاستبدال، حدّث التواريخ وسجّل أعمال الاستبدال وتكلفتها في سجل الصيانة.</small></div>`,values=>write({...values,id:r.id,vehicle_id:v.id,action:'lifetime_save'}));}
 function vehicleForm(v={}){form(v.id?'تعديل بيانات السيارة والسائق':'إضافة سيارة وسائق',[
  ['name','اسم السيارة'],['plate','رقم السيارة / اللوحة'],['model','النوع / الموديل'],['driver','اسم السائق'],['phone','رقم التواصل'],['national_id','الرقم القومي (14 رقمًا)'],['license_expiry','انتهاء رخصة القيادة','date']
 ].map(([k,l,t])=>field(k,l,v[k],t||'text',k==='national_id'?'inputmode="numeric" pattern="[0-9٠-٩]{14}"':'')).join(''),async values=>{const result=await write({...values,id:v.id,action:'vehicle_save'});selected=result.id;});}
 function recordForm(v,r={}){form(r.id?'تعديل سجل الصيانة':'إضافة صيانة — '+v.name,
  field('day','التاريخ',r.day||today(),'date')+field('kind','نوع الصيانة',r.kind||'دورية','text','list="maintenanceKinds"')+'<datalist id="maintenanceKinds"><option value="دورية"><option value="تشغيلية"><option value="إصلاح طارئ"></datalist>'+field('cost','التكلفة (جنيه مصري)',r.cost_cents===undefined?'':(r.cost_cents/100).toFixed(2),'number','min="0" max="999999999" step="0.01"')+`<div class="field full"><label for="fleet-details">بيانات الأعمال والتغييرات والتركيبات</label><textarea id="fleet-details" name="details" rows="5" maxlength="6000" required>${esc(r.details||'')}</textarea></div>`,values=>write({...values,id:r.id,vehicle_id:v.id,action:'record_save'}));}
 async function remove(action,id,message){if(saving||!confirm(message))return;saving=true;try{await write({action,id});await refresh();toast('تم الحذف');}catch(e){toast(e.message,true);}finally{saving=false;}}
 nav.onclick=async()=>{if(pending.size){toast('احفظ أعداد المواقع أو ألغِ تعديلاتها قبل فتح قسم السيارات.',true);return;}document.body.classList.add('fleet-mode');panel.hidden=false;nav.classList.add('active');$('navWork').classList.remove('active');await refresh();};
 $('navWork').onclick=async()=>{document.body.classList.remove('fleet-mode');panel.hidden=true;nav.classList.remove('active');$('navWork').classList.add('active');if(!pending.size)await load(state?.day);};
 $('vehicleAdd').onclick=()=>{if(fleet)vehicleForm();};$('fleetRefresh').onclick=refresh;$('fleetSearch').oninput=()=>{if(fleet)draw();};
 $('fleetPeriod').onchange=periodChange;$('fleetAnchor').onchange=periodChange;$('fleetApply').onclick=refresh;
 panel.onclick=async e=>{
  const card=e.target.closest('[data-vehicle]');if(card){selected=card.dataset.vehicle;draw();$('vehicleDetail').scrollIntoView({behavior:'smooth',block:'start'});}
  const edit=e.target.closest('[data-edit-record]'),del=e.target.closest('[data-delete-record]');
  const v=fleet?.vehicles.find(v=>v.id===selected);
  if(edit&&v)recordForm(v,v.records.find(r=>r.id===edit.dataset.editRecord));
  if(del)await remove('record_delete',del.dataset.deleteRecord,'حذف سجل الصيانة نهائيًا؟');
  const lifeEdit=e.target.closest('[data-edit-lifetime]'),lifeDelete=e.target.closest('[data-delete-lifetime]');
  if(lifeEdit&&v)lifetimeForm(v,v.lifetimes.find(r=>r.id===lifeEdit.dataset.editLifetime));
  if(lifeDelete)await remove('lifetime_delete',lifeDelete.dataset.deleteLifetime,'حذف بند العمر الافتراضي؟ ستبقى سجلات الصيانة كما هي.');
  const ex=e.target.closest('[data-fleet-export]');if(ex&&fleet){const p=params();if(ex.dataset.single)p.set('vehicle',selected);ex.disabled=true;try{await download('/api/fleet/export/'+ex.dataset.fleetExport+'?'+p);}finally{ex.disabled=false;}}
 };
 periodChange();
})();
