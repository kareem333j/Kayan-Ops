'use strict';
// Search normalization is local to works: stored text and exports stay unchanged.
window.WorkSearch = (() => {
 const normalizeText = value => String(value ?? '').normalize('NFKC').toLowerCase()
  .replace(/[\u064b-\u065f\u0670\u0640]/g,'').replace(/[أإآٱ]/g,'ا')
  .replace(/ى/g,'ي').replace(/ة/g,'ه').replace(/[٠-٩]/g,c=>String(c.charCodeAt(0)-1632))
  .replace(/[۰-۹]/g,c=>String(c.charCodeAt(0)-1776))
  .replace(/(^|\s)(?:ا|م|د|ا\s*د)\s*[./\\:ـ-]+\s*/g,'$1')
  .replace(/(^|\s)(?:استاذ|الاستاذ|مهندس|المهندس|دكتور|الدكتور|لواء)\s+/g,'$1')
  .replace(/[^\p{L}\p{N}]+/gu,' ').trim()
  .replace(/عبد\s+(?=[\u0621-\u064a])/g,'عبد').replace(/\s+/g,' ');
 function oneEdit(a,b){
  if(Math.abs(a.length-b.length)>1)return false;
  if(a.length===b.length){const diff=[];for(let i=0;i<a.length;i++)if(a[i]!==b[i])diff.push(i);
   return diff.length<=1||(diff.length===2&&diff[1]===diff[0]+1&&a[diff[0]]===b[diff[1]]&&a[diff[1]]===b[diff[0]]);}
  if(a.length>b.length)[a,b]=[b,a];let i=0,j=0,skipped=false;
  while(i<a.length&&j<b.length){if(a[i]===b[j]){i++;j++;}else{if(skipped)return false;skipped=true;j++;}}return true;
 }
 function compile(query){
  const terms=normalizeText(query).split(' ').filter(Boolean);
  return value=>{const text=normalizeText(value),words=text.split(' ');
   return terms.every(term=>text.includes(term)||(term.length>=5&&!/\d/.test(term)&&words.some(word=>word.length>=5&&oneEdit(term,word))));};
 }
 return {normalize:normalizeText,compile};
})();

// One shared, opaque, keyboard-accessible popup replaces native datalists.
window.createWorkChoices = ({options,manage}) => {
 let input=null,items=[],active=-1;
 const popup=document.createElement('div');popup.className='work-choice-popup';popup.id='workChoicePopup';popup.setAttribute('popover','manual');
 const selector='input[data-work-choice]';
 let moving=false;
 function close(){if(input){input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');}if(popup.matches(':popover-open'))popup.hidePopover();input=null;}
 function position(){if(!input?.isConnected){close();return;}const r=input.getBoundingClientRect(),width=Math.min(Math.max(r.width,300),innerWidth-16);
  popup.style.width=width+'px';popup.style.left=Math.max(8,Math.min(r.right-width,innerWidth-width-8))+'px';
  const below=innerHeight-r.bottom-12,above=r.top-12,height=Math.min(310,Math.max(below,above));popup.style.maxHeight=height+'px';
  popup.style.top=(below>=Math.min(250,above)?r.bottom+4:Math.max(8,r.top-Math.min(popup.scrollHeight,height)-4))+'px';
 }
 function highlight(){popup.querySelectorAll('[role=option]').forEach((el,i)=>{el.classList.toggle('active',i===active);el.setAttribute('aria-selected',String(i===active));});
  if(active>=0){input.setAttribute('aria-activedescendant','workChoice-'+active);popup.querySelector('#workChoice-'+active)?.scrollIntoView({block:'nearest'});}else input.removeAttribute('aria-activedescendant');}
 function choose(index){const target=input,value=items[index]?.value;if(value===undefined)return;close();target.value=value;target.dispatchEvent(new Event('input',{bubbles:true}));target.dispatchEvent(new Event('change',{bubbles:true}));close();target.focus();close();}
 function render(query=''){
  const match=WorkSearch.compile(query);items=options(input.dataset.workChoice).filter(o=>match(o.value));active=-1;
  popup.replaceChildren();const list=document.createElement('div');list.id='workChoiceList';list.setAttribute('role','listbox');list.setAttribute('aria-label','الاختيارات المستخدمة');popup.append(list);
  items.forEach((item,index)=>{const row=document.createElement('div');row.className='work-choice-row';
   const choice=document.createElement('button');choice.type='button';choice.id='workChoice-'+index;choice.className='work-choice-value';choice.setAttribute('role','option');choice.setAttribute('aria-selected','false');choice.textContent=item.value;choice.onclick=()=>choose(index);row.append(choice);
   const count=document.createElement('small');count.textContent=`${item.count} صف`;row.append(count);
   for(const [action,label] of [['rename','تعديل'],['delete','حذف']]){const button=document.createElement('button');button.type='button';button.className='work-choice-'+action;button.textContent=label;button.setAttribute('aria-label',`${label} ${item.value}`);button.onclick=()=>{const key=input.dataset.workChoice;close();manage(key,item.value,action);};row.append(button);}
   list.append(row);
  });
  const help=document.createElement('p');help.className='work-choice-help';help.textContent=items.length?'اختر قيمة أو اكتب قيمة جديدة. التعديل والحذف يشملان كل الصفوف المرتبطة.':'لا توجد اختيارات مستخدمة مطابقة. يمكنك كتابة قيمة جديدة وحفظها مع الصف.';popup.append(help);highlight();position();
 }
 function open(target,query=''){input=target;target.setAttribute('role','combobox');target.setAttribute('aria-autocomplete','list');target.setAttribute('aria-controls','workChoiceList');target.setAttribute('aria-expanded','true');target.autocomplete='off';
  const host=target.closest('dialog')||document.body;if(popup.parentElement!==host){if(popup.matches(':popover-open'))popup.hidePopover();host.append(popup);}if(!popup.matches(':popover-open'))popup.showPopover();render(query);}
 document.addEventListener('focusin',ev=>{if(ev.target.matches(selector)&&!moving&&!ev.target.closest("#workGrid"))open(ev.target);else if(!popup.contains(ev.target))close();});
 document.addEventListener('click',ev=>{if(ev.target.matches(selector)){
  // In the RTL grid the dropdown indicator occupies the left edge.
  if(!ev.target.closest('#workGrid')||ev.offsetX<=28||ev.detail===0)open(ev.target);
  else close();
 }else if(!popup.contains(ev.target))close();});
 document.addEventListener('input',ev=>{if(ev.target.matches(selector))open(ev.target,ev.target.value);});
 document.addEventListener('keydown',ev=>{if(!ev.target.matches(selector)||ev.isComposing)return;
  if(ev.key==='Escape'){if(input){ev.preventDefault();ev.stopPropagation();close();}return;}
  if(ev.key==='Tab'){close();return;}
  if(ev.key==='ArrowDown'||ev.key==='ArrowUp'){if(!input&&!ev.altKey&&ev.target.closest('#workGrid'))return;ev.preventDefault();if(!input)open(ev.target);active=items.length?(active+(ev.key==='ArrowDown'?1:-1)+items.length)%items.length:-1;highlight();}
  if(ev.key==='Enter'&&input&&active>=0){ev.preventDefault();choose(active);}
 },true);
 document.addEventListener('scroll',ev=>{if(input&&!popup.contains(ev.target))close();},true);
 document.addEventListener('close',close,true);window.addEventListener('resize',close);
 function focusCell(target){
  close();
  moving=true;
  try{target.focus({preventScroll:true});}finally{moving=false;}
 }
 return {close,focusCell,open};
};

'use strict';
(() => {
 let data, drafts=new Map(), selected=new Set(), filters={}, order=[], hidden=[], saving=false, loaded=false, displayLimit=50, searchTimer, viewKey=null;
 const byId=id=>document.getElementById(id), e=esc;
 const nav=document.createElement('button');nav.id='navWorks';nav.className='nav';nav.innerHTML='<span class="nav-ico" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2"/><rect x="9" y="3" width="6" height="4" rx="1"/><line x1="9" y1="12" x2="15" y2="12"/><line x1="9" y1="16" x2="13" y2="16"/></svg></span><span>جدول الأعمال والمتابعة</span>';byId('navWork').after(nav);
 const panel=document.createElement('section');panel.id='worksPanel';panel.hidden=true;document.querySelector('main').append(panel);
 panel.innerHTML=`<header class="topbar"><span>متابعة التنفيذ / جدول الأعمال</span><span id="workSaveState" role="status">كل التغييرات محفوظة</span></header>
 <section class="page-heading"><div><p class="eyebrow">مساحة المتابعة</p><h1>جدول الأعمال</h1><p>سجّل الأعمال، تابع التنفيذ، وجهّز تقاريرك.</p></div><div class="heading-actions"><button class="button secondary" id="workPrint">الطباعة والتصدير ↓</button><button class="button primary" id="workAdd">＋ إضافة عمل</button></div></section>
 <div class="work-stats" id="workStats" role="group" aria-label="توزيع الأعمال غير المؤرشفة"></div><section class="workspace">
 <div class="work-toolbar"><input class="work-search" type="search" id="workSearch" placeholder="ابحث في كل الأعمدة… أكثر من كلمة، بأي ترتيب" aria-label="البحث في جميع بيانات الأعمال"><button class="button secondary" id="workRefresh">تحديث</button><button class="button secondary" id="workColumns">الأعمدة</button><button class="button secondary" id="workOptions">إدارة الاختيارات</button><button class="button secondary" id="workImport">استيراد نموذج أكتوبر (١٨٨ عملًا)</button></div>
 <div class="work-controls" id="workFilters"></div>
 <div class="work-controls"><label>حالة الإنجاز<select id="workCompletion"><option value="">كل الحالات</option><option value="open">غير المكتمل فقط</option><option value="done">المكتمل فقط</option></select></label><label>السجل<select id="workArchive"><option value="active">الأعمال الحالية</option><option value="archived">الأرشيف</option><option value="all">الحالي والأرشيف</option></select></label><label>أضيف من<input type="date" id="workFrom"></label><label>إلى<input type="date" id="workTo"></label><label>ترتيب أساسي<select id="workSort"></select></label><label>ثم حسب<select id="workSort2"></select></label><label>الاتجاه<select id="workDirection"><option value="asc">تصاعدي</option><option value="desc">تنازلي</option></select></label><button class="button secondary" id="workClear">مسح الفلاتر</button></div>
 <div class="work-controls"><label>طرق العرض المحفوظة<select id="workViews"><option value="">اختر عرضًا…</option></select></label><button class="button secondary" id="workSaveView">حفظ العرض الحالي</button><button class="button secondary" id="workDeleteView">حذف العرض</button><button class="button secondary" id="workKeepOrder">تثبيت الترتيب الحالي</button></div>
 <div class="work-selection"><span id="workSelected">٠ محدد</span><button class="button secondary" id="workBulk">تغيير الحالة للمحدد</button><button class="button secondary" id="workArchiveRows">أرشفة المحدد</button><button class="button secondary" id="workRestoreRows">استرجاع المحدد</button><button class="button danger" id="workDeleteRows">حذف المحدد نهائيًا</button><button class="button primary" id="workSave">حفظ التعديلات</button><button class="button secondary" id="workDiscard">إلغاء التعديلات</button></div>
 <div class="work-grid" id="workGrid"></div><div class="work-footer"><span id="workCount"></span><span>العلامة الخضراء: أضيف اليوم · Shift + Tab للرجوع · Ctrl + S للحفظ</span></div></section>`;
 const toolbar=panel.querySelector('.work-toolbar');
 const filterToggle=document.createElement('button');filterToggle.className='button secondary';filterToggle.id='workFilterToggle';filterToggle.type='button';filterToggle.setAttribute('aria-expanded','false');filterToggle.setAttribute('aria-controls','workFilterPanel');filterToggle.textContent='الفلاتر والترتيب';toolbar.insertBefore(filterToggle,byId('workRefresh'));
 const tools=document.createElement('details');tools.className='work-tools-menu';tools.innerHTML='<summary>إعدادات الجدول <span>⌄</span></summary><div class="work-tools-content"></div>';toolbar.append(tools);
 for(const id of ['workColumns','workOptions','workImport'])tools.lastElementChild.append(byId(id));
 tools.addEventListener('click',ev=>{if(ev.target.closest('button'))tools.open=false;});
 const filterPanel=document.createElement('div');filterPanel.id='workFilterPanel';filterPanel.hidden=true;toolbar.after(filterPanel);
 const controls=[...panel.querySelectorAll('.work-controls')];
 filterPanel.append(controls[0],controls[1]);
 const savedViews=document.createElement('details');savedViews.className='work-saved-views';savedViews.innerHTML='<summary>طرق العرض المحفوظة وإعدادات الترتيب</summary>';savedViews.append(controls[2]);filterPanel.append(savedViews);
 filterToggle.onclick=()=>{filterPanel.hidden=!filterPanel.hidden;filterToggle.setAttribute('aria-expanded',String(!filterPanel.hidden));};
 const tableHeading=document.createElement('div');tableHeading.className='work-table-heading';tableHeading.innerHTML='<div><strong>سجل الأعمال</strong><span id="workResultSummary"></span></div><span>الأسهم للتنقل · F2 للتحرير · Esc للتنقل · Alt + ↓ للقائمة</span>';byId('workGrid').before(tableHeading);
 const selection=panel.querySelector('.work-selection');tableHeading.after(selection);
 const saveGroup=document.createElement('div');saveGroup.className='work-save-group';saveGroup.append(byId('workDiscard'),byId('workSave'));selection.append(saveGroup);
 const more=document.createElement('button');more.id='workShowMore';more.type='button';more.className='button secondary';more.hidden=true;more.textContent='إظهار المزيد (50)';byId('workGrid').after(more);
 let renderedRows=[],renderedCols=[];
 more.onclick=()=>{
  if(drafts.size||JSON.stringify(settings())!==viewKey){displayLimit+=50;draw();}
  else appendBatch();
 };
 // Separate layout writes from reads, including when all rows have been expanded.
 function sizeCells(cells){
  cells.forEach(el=>el.style.height='auto');
  const heights=cells.map(el=>Math.min(132,Math.max(44,el.scrollHeight)));
  cells.forEach((el,i)=>el.style.height=heights[i]+'px');
 }
 function setHTML(el,html){if(el._workHTML!==html){el.innerHTML=html;el._workHTML=html;}}
 const workGrid=byId('workGrid');
 let editing=null;
 function editCell(cell){
  if(cell.matches('[data-work-choice]'))choices.open(cell);
  else editing=cell;
 }
 workGrid.addEventListener('dblclick',ev=>{
  if(ev.target.matches('.work-cell'))editCell(ev.target);
 });
 workGrid.addEventListener('focusout',ev=>{
  if(editing===ev.target)editing=null;
 });
 workGrid.addEventListener('keydown',ev=>{
  const cell=ev.target;
  if(!cell.matches('.work-cell')||ev.defaultPrevented||ev.isComposing||ev.metaKey||ev.ctrlKey||ev.altKey)return;
  const key=ev.key;
  if(key==='F2'){
   ev.preventDefault();
   cell.setSelectionRange(cell.value.length,cell.value.length);
   editCell(cell);
   return;
  }
  if(key==='Escape'){
   editing=null;
   cell.select();
   return;
  }
  if(key==='Enter'&&ev.shiftKey&&cell.tagName==='TEXTAREA')return;
  const arrow=key.startsWith('Arrow');
  if(arrow&&(ev.shiftKey||editing===cell))return;
  if(!arrow&&key!=='Tab'&&key!=='Enter')return;
  const row=cell.closest('tr'), index=cell.closest('td').cellIndex;
  let target;
  if(key==='Enter'||key==='ArrowUp'||key==='ArrowDown'){
   const up=key==='ArrowUp'||ev.shiftKey;
   let next=up?row.previousElementSibling:row.nextElementSibling;
   if(!next&&!up&&!more.hidden){
    appendBatch();
    next=row.nextElementSibling;
   }
   target=next?.cells[index]?.querySelector('.work-cell');
  }else{
   const back=ev.shiftKey||key==='ArrowRight';
   target=row.cells[index+(back?-1:1)]?.querySelector('.work-cell');
   if(!target&&key==='Tab'){
    const next=back?row.previousElementSibling:row.nextElementSibling;
    target=next?.cells[back?next.cells.length-2:1].querySelector('.work-cell');
   }
  }
  if(!target&&key==='Tab')return;
  ev.preventDefault();
  if(!target)return;
  choices.focusCell(target);
  target.select();
  target.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
 });
 const sizeCell=el=>{if(el.tagName==='TEXTAREA'){el.style.height='auto';el.style.height=Math.min(132,Math.max(44,el.scrollHeight))+'px';}};
 function current(row){return drafts.get(row.id)||row.cells;}
 function columns(){return order.map(k=>data.columns.find(c=>c.id===k)).filter(c=>c&&!hidden.includes(c.id));}
 function settings(){return {filters:{...filters},order:[...order],hidden:[...hidden],search:byId('workSearch').value,completion:byId('workCompletion').value,archive:byId('workArchive').value,from:byId('workFrom').value,to:byId('workTo').value,sort:byId('workSort').value,sort2:byId('workSort2').value,direction:byId('workDirection').value};}
 function applySettings(s){filters=s.filters||{};order=[...(s.order||[]).filter(k=>data.columns.some(c=>c.id===k)),...data.columns.map(c=>c.id).filter(k=>!(s.order||[]).includes(k))];hidden=s.hidden||[];for(const [key,id] of Object.entries({search:'workSearch',completion:'workCompletion',archive:'workArchive',from:'workFrom',to:'workTo',sort:'workSort',sort2:'workSort2',direction:'workDirection'}))byId(id).value=s[key]||({archive:'active',direction:'asc'}[key]||'');drawFilters();draw();}
 function isDone(row){return data.columns.find(c=>c.id==='status').options.some(o=>o.value===current(row).status&&o.completed);}
 function sorted(rows){const a=byId('workSort').value,b=byId('workSort2').value,sign=byId('workDirection').value==='desc'?-1:1;return [...rows].sort((x,y)=>{for(const key of [a,b].filter(Boolean)){const cmp=String(current(x)[key]||'').localeCompare(String(current(y)[key]||''),'ar',{numeric:true,sensitivity:'base'});if(cmp)return cmp*sign;}return x.position-y.position;});}
 function visible(){if(!data)return [];const matches=WorkSearch.compile(byId('workSearch').value),completion=byId('workCompletion').value,archive=byId('workArchive').value;return sorted(data.rows.filter(r=>{const cells=current(r),hay=Object.values(cells).join(' ');return matches(hay)&&Object.entries(filters).every(([k,v])=>!v||(v==='__blank__'?!cells[k]:cells[k]===v))&&(!completion||(completion==='done'?isDone(r):!isDone(r)))&&(archive==='all'||Boolean(r.archived)===(archive==='archived'))&&(!byId('workFrom').value||r.created_on>=byId('workFrom').value)&&(!byId('workTo').value||r.created_on<=byId('workTo').value);}));}
 function usedOptions(key){
  const counts=new Map();for(const row of data.rows){const value=current(row)[key];if(value)counts.set(value,(counts.get(value)||0)+1);}
  return [...counts].map(([value,count])=>({value,count})).sort((a,b)=>a.value.localeCompare(b.value,'ar',{numeric:true}));
 }
 const choices=createWorkChoices({options:usedOptions,manage:manageChoice});
 function drawFilters(){setHTML(byId('workFilters'),data.columns.filter(c=>c.kind==='select').map(c=>`<label>${e(c.label)}<select data-work-filter="${e(c.id)}"><option value="">الكل</option><option value="__blank__">بدون قيمة</option>${usedOptions(c.id).map(o=>`<option value="${e(o.value)}">${e(o.value)}</option>`).join('')}</select></label>`).join(''));panel.querySelectorAll('[data-work-filter]').forEach(el=>el.value=filters[el.dataset.workFilter]||'');}
 const actionIcon=path=>`<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`;
 const icons={
  done:actionIcon('M4 12l5 5L20 6'), reopen:actionIcon('M4 10h10a6 6 0 010 12h-3M9 5l-5 5 5 5'),
  copy:actionIcon('M9 9h12v12H9z M15 6V3H3v12h3'),
  up:actionIcon('M12 20V4m-6 6 6-6 6 6'),down:actionIcon('M12 4v16m-6-6 6 6 6-6'),
  remove:actionIcon('M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7')
 };
 // Only numeric hues reach the DOM. Custom statuses stay stable across sort and reload.
 function statusHue(row){
  const status=(current(row).status||'').trim();
  if(!status)return null;
  if(isDone(row))return 158;
  const label=status.replace(/[ً-ٟ]/g,'');
  if(label==='لم يبدأ')return 220;
  if(label==='جاري التنفيذ'||label==='جار التنفيذ')return 37;
  if(label==='متوقف')return 354;
  if(label==='قيد المتابعة')return 193;
  let hash=0;
  for(const char of label)hash=(Math.imul(hash,31)+char.codePointAt(0))>>>0;
  return hash%360;
 }
 function tintRow(tr,row){
  const hue=statusHue(row);
  tr.classList.toggle('work-done',isDone(row));
  if(hue===null)tr.style.removeProperty('--status-hue');
  else tr.style.setProperty('--status-hue',hue);
  tr.classList.toggle('work-tinted',hue!==null);
 }
 function rowHTML(r,cols){return `<tr data-work-row="${r.id}" class="${r.created_on===data.today?'work-new ':''}${isDone(r)?'work-done':''}"><td class="work-check"><input type="checkbox" data-work-select="${r.id}" aria-label="تحديد العمل" ></td>${cols.map(c=>`<td>${c.kind==='select'?`<input data-work-choice="${c.id}" value="${e(current(r)[c.id]||'')}"`:`<textarea rows="1"` } class="work-cell ${drafts.has(r.id)?'dirty':''}" data-row="${r.id}" data-col="${c.id}" aria-label="${e(c.label)}" ${c.kind==='select'?'maxlength="240">':`maxlength="6000">${e(current(r)[c.id]||'')}</textarea>`}</td>`).join('')}<td class="work-row-actions"><div class="work-actions-inner"><button data-work-done="${r.id}" title="${isDone(r)?'إعادة فتح':'تعليم كمكتمل'}" aria-label="${isDone(r)?'إعادة فتح':'إكمال'}">${isDone(r)?icons.reopen:icons.done}</button><button data-work-copy="${r.id}" title="نسخ العمل" aria-label="نسخ العمل">${icons.copy}</button><button data-work-move="${r.id}" data-step="-1" aria-label="نقل لأعلى" title="نقل لأعلى">${icons.up}</button><button data-work-move="${r.id}" data-step="1" aria-label="نقل لأسفل" title="نقل لأسفل">${icons.down}</button><button data-work-delete="${r.id}" class="work-btn-delete" title="حذف هذا العمل نهائيًا" aria-label="حذف">${icons.remove}</button></div></td></tr>`;}
 function drawWorkStats(){
  let total=0,done=0,today=0;
  for(const row of data.rows){
   if(row.archived)continue;
   total++;
   if(isDone(row))done++;
   if(row.created_on===data.today)today++;
  }
  const share=total?100*done/total:0;
  const percent=count=>{
   if(!total||!count)return '0%';
   if(count===total)return '100%';
   const rounded=Math.round(count*1000/total)/10;
   return rounded===0?'&lt;0.1%':rounded===100?'&gt;99.9%':rounded+'%';
  };
  const metric=(label,count,type)=>`<div class="work-metric ${type}">
   <span>${label}</span><div><strong>${count}</strong><b dir="ltr">${percent(count)}</b></div>
  </div>`;
  setHTML(byId('workStats'),`
   <div class="work-ring" aria-hidden="true" style="--share:${share}%;${total?'':'--pending:#dce5eb'}">
    <div><b dir="ltr">${percent(done)}</b>الإنجاز</div>
   </div>
   ${metric('كل الأعمال الحالية',total,'total')}
   ${metric('مكتملة',done,'complete')}
   ${metric('قيد المتابعة',total-done,'pending')}
   <div class="work-metric today"><span>أضيف اليوم</span><div><strong>${today}</strong></div></div>`);
 }
 function buildRow(row,html,resize){
   const template=document.createElement('template');template.innerHTML=html;const replacement=template.content.firstElementChild;replacement._workHTML=html;
   tintRow(replacement,row);
   resize.push(...replacement.querySelectorAll('textarea.work-cell'));
   return replacement;
 }
 function updateBatchCount(count){
 const rows=renderedRows,cols=renderedCols;
 more.hidden=count>=rows.length;more.textContent=`إظهار المزيد (${Math.min(50,rows.length-count)})`;
 byId('workCount').textContent=`عرض ${count} من ${rows.length} نتيجة — إجمالي السجلات ${data.rows.length} — ${cols.length} أعمدة`;
 byId('workResultSummary').textContent=`${rows.length} نتيجة`;
 }
 // Keep the displayed order while editing. Only mount the next 50 rows.
 function appendBatch(){
  const body=workGrid.querySelector('tbody');
  if(!body||more.hidden)return;
  const fragment=document.createDocumentFragment(),resize=[];
  displayLimit+=50;
  for(const row of renderedRows.slice(body.rows.length,displayLimit)){
   const tr=buildRow(row,rowHTML(row,renderedCols),resize);
   tr.querySelector('[data-work-select]').checked=selected.has(row.id);
   fragment.append(tr);
  }
  body.append(fragment);
  updateBatchCount(body.rows.length);
  sizeCells(resize);
 }
 function draw(){if(!data)return;choices.close();
 const key=JSON.stringify(settings());if(key!==viewKey){displayLimit=50;viewKey=key;}
 const rows=visible(),shown=rows.slice(0,displayLimit),cols=columns(),ids=new Set(rows.map(r=>r.id));
 selected=new Set([...selected].filter(id=>ids.has(id)));
 drawWorkStats();
 const grid=byId('workGrid');
 const layout=JSON.stringify(cols.map(c=>[c.id,c.label,c.kind]));
 let table=grid.querySelector('table');
 if(!table||table._workLayout!==layout){
  if(table)table.remove();table=document.createElement('table');table._workLayout=layout;
  table.innerHTML=`<colgroup><col style="width:36px">${cols.map(c=>`<col style="width:${c.id==='description'?24:c.id==='serial'?4:c.id==='notes'?13:10}%">`).join('')}<col style="width:148px"></colgroup><thead><tr><th class="work-check"><input type="checkbox" id="workSelectAll" aria-label="تحديد كل نتائج البحث"></th>${cols.map(c=>`<th>${e(c.label)}</th>`).join('')}<th>الإجراءات</th></tr></thead><tbody></tbody>`;grid.append(table);
 }
 const body=table.tBodies[0],existing=new Map([...body.rows].map(tr=>[tr.dataset.workRow,tr])),keep=new Set(shown.map(r=>r.id)),resize=[];
 for(const [id,tr] of existing)if(!keep.has(id))tr.remove();
 let cursor=body.firstElementChild;
 for(const row of shown){
  const html=rowHTML(row,cols);let tr=existing.get(row.id);
  if(!tr||tr._workHTML!==html){
   const replacement=buildRow(row,html,resize);
   if(tr&&tr.isConnected){if(cursor===tr)cursor=replacement;tr.replaceWith(replacement);}tr=replacement;
  }
  tr.querySelector('[data-work-select]').checked=selected.has(row.id);
  if(tr!==cursor)body.insertBefore(tr,cursor);cursor=tr.nextElementSibling;
 }
 let empty=grid.querySelector('.work-empty');if(!empty){empty=document.createElement('div');empty.className='work-empty';empty.textContent='لا توجد أعمال مطابقة للبحث والفلاتر.';grid.append(empty);}empty.hidden=!!rows.length;table.hidden=!rows.length;
 const all=byId('workSelectAll');all.checked=rows.length>0&&selected.size===rows.length;all.indeterminate=selected.size>0&&selected.size<rows.length;
 renderedRows=rows;
 renderedCols=cols;
 updateBatchCount(shown.length);
 if(panel.classList.contains('view-only')){
  for(const field of grid.querySelectorAll('.work-cell')){
   field.readOnly=true;
   field.removeAttribute('data-work-choice');
  }
 }
 sizeCells(resize);updateSave();}
 function updateSave(){byId('workSaveState').textContent=saving?'جارٍ الحفظ…':drafts.size?`${drafts.size} صف به تعديلات لم تحفظ`:'كل التغييرات محفوظة';byId('workSave').disabled=saving||!drafts.size;byId('workDiscard').disabled=saving||!drafts.size;byId('workSelected').textContent=`${selected.size} عمل محدد`;panel.querySelector('.work-selection').hidden=!selected.size&&!drafts.size;for(const id of ['workSelected','workBulk','workArchiveRows','workRestoreRows','workDeleteRows'])byId(id).hidden=!selected.size;panel.querySelector('.work-save-group').hidden=!drafts.size;const count=Object.values(filters).filter(Boolean).length+['workCompletion','workFrom','workTo'].filter(id=>byId(id).value).length+(byId('workArchive').value!=='active'?1:0);byId('workFilterToggle').textContent='الفلاتر والترتيب'+(count?` (${count})`:'');}
 async function refresh(){
  workGrid.setAttribute('aria-busy','true');
  if(!loaded)workGrid.innerHTML='<div class="work-load-state" role="status">جارٍ تحميل جدول الأعمال…</div>';
  try{
   data=await api('/api/works');
   workGrid.querySelector('.work-load-state')?.remove();
   order=[...order.filter(k=>data.columns.some(c=>c.id===k)),...data.columns.map(c=>c.id).filter(k=>!order.includes(k))];for(const id of ['workSort','workSort2']){const v=byId(id).value;setHTML(byId(id),'<option value="">الترتيب اليدوي</option>'+data.columns.map(c=>`<option value="${c.id}">${e(c.label)}</option>`).join(''));byId(id).value=v;}setHTML(byId('workViews'),'<option value="">اختر عرضًا…</option>'+data.views.map(v=>`<option value="${v.id}">${e(v.name)}</option>`).join(''));drawFilters();draw();
   loaded=true;
  }catch(err){
   if(loaded){toast(err.message,true);throw err;}
   workGrid.innerHTML='<div class="work-load-state" role="alert">تعذر تحميل جدول الأعمال<button type="button" class="button secondary">إعادة المحاولة</button></div>';
   workGrid.querySelector('button').onclick=refresh;
  }finally{
   workGrid.removeAttribute('aria-busy');
  }
 }
 async function write(payload){const response=await fetch('/api/works',{method:'POST',headers:{'Content-Type':'application/json','X-Kayan-Token':data.token},body:JSON.stringify({...payload,revision:data.revision})});const result=await response.json();if(!response.ok)throw Error(result.error);data.revision++;return result;}
 async function save(){if(saving)return false;saving=true;panel.inert=true;updateSave();try{if(drafts.size){await write({action:'save_many',changes:[...drafts].map(([id,cells])=>({id,cells}))});drafts.clear();}await refresh();toast('تم حفظ الأعمال');return true;}catch(err){toast(err.message+' — تعديلاتك ما زالت في الخلايا. انسخها قبل تحديث الصفحة عند وجود تعارض.',true);return false;}finally{saving=false;panel.inert=false;updateSave();}}
 async function ready(){if(saving)return false;if(drafts.size)return await save();return true;}
 async function action(payload){if(!await ready())return false;try{await write(payload);await refresh();return true;}catch(err){toast(err.message,true);return false;}}
 function form(title,content,onSubmit,extra=''){modal(title,`<form id="workForm" class="work-form">${content}<p class="form-error" id="workError" role="alert"></p><div class="form-actions"><button class="button primary" type="submit">حفظ</button>${extra}<button class="button secondary" type="button" id="workCancel">إغلاق</button></div></form>`);byId('workCancel').onclick=()=>byId('modal').close();byId('workForm').onsubmit=async ev=>{ev.preventDefault();const btn=ev.submitter;btn.disabled=true;try{await onSubmit(new FormData(ev.target),ev); }catch(err){byId('workError').textContent=err.message;}finally{btn.disabled=false;}};}
 async function add(row){if(!await ready())return;let serialManual=false;const suggestSerial=()=>{const f=byId('workForm');if(!f||serialManual)return;const site=f.elements.site.value.trim();let highest=0n;for(const r of data.rows){const v=(r.cells.serial||'').trim().replace(/[٠-٩]/g,c=>String(c.charCodeAt(0)-1632)).replace(/[۰-۹]/g,c=>String(c.charCodeAt(0)-1776));if((r.cells.site||'').trim()===site&&/^\d{1,18}$/.test(v))highest=BigInt(v)>highest?BigInt(v):highest;}f.elements.serial.value=String(highest+1n);};const initial=row?{...row.cells,serial:'',status:'لم يبدأ'}:{};form(row?'نسخ عمل':'إضافة عمل',`<p class="work-help">اختر من القائمة أو اكتب قيمة جديدة؛ تُضاف تلقائيًا للقائمة عند الحفظ. المسلسل تلقائي حسب أعلى رقم للموقع + 1 (بما فيه الأرشيف)، ويمكن تعديله يدويًا. مسحه يعيد الترقيم التلقائي.</p><div class="form-grid">${data.columns.map(c=>`<div class="field ${c.id==='description'||c.id==='notes'?'full':''}"><label>${e(c.label)}</label>${c.kind==='select'?`<input name="${c.id}" data-work-choice="${c.id}" maxlength="240" value="${e(initial[c.id]|| (c.id==='status'?'لم يبدأ':''))}">`:`<textarea name="${c.id}" rows="${c.id==='description'?3:2}" maxlength="6000" ${c.id==='description'?'required':''}>${e(initial[c.id]||'')}</textarea>`}</div>`).join('')}</div>`,async(fd,ev)=>{await write({action:'save',cells:Object.fromEntries(fd),auto_serial:!serialManual});await refresh();if(ev.submitter.id==='workSaveAnother'){byId('workForm').elements.description.value='';serialManual=false;suggestSerial();byId('workForm').elements.description.focus();toast('تم الحفظ؛ أضف العمل التالي بنفس الاختيارات');}else byId('modal').close();},'<button class="button secondary" id="workSaveAnother" type="submit">حفظ وإضافة آخر</button>');byId('workForm').elements.site.addEventListener('input',suggestSerial);byId('workForm').elements.serial.addEventListener('input',ev=>{serialManual=!!ev.target.value.trim();if(!serialManual)suggestSerial();});suggestSerial();}
 byId('workAdd').onclick=()=>add();
 let changingOption=false;
 async function changeChoice(key,old,value,action,completed){
  if(changingOption)return false;
  const count=data.rows.filter(r=>current(r)[key]===old).length;
  const target=action==='rename'&&old!==value?data.columns.find(c=>c.id===key)?.options.find(o=>o.value===value):null;
  let question=action==='delete'?`حذف الاختيار «${old}» وإفراغ هذا الحقل في ${count} صف (بما فيها الأرشيف)؟ لن يتم حذف أي سجل أعمال أو أي حقل آخر.`:`تغيير «${old}» إلى «${value}» في ${count} صف (بما فيها الأرشيف)؟`;
  if(target){
   const destinationCount=data.rows.filter(r=>current(r)[key]===value).length;
   question=`الاختيار «${value}» موجود بالفعل في ${destinationCount} صف. دمج «${old}» فيه ونقل ${count} صف إليه، بما فيها الأرشيف؟ لن تُحذف أو تُدمج سجلات الأعمال نفسها، ولن تتغير باقي حقولها.`;
   if(key==='status')question+=` ستُستخدم إعدادات الحالة الموجودة «${value}»: ${target.completed?'عمل مكتمل':'عمل غير مكتمل'}.`;
  }
  if(!confirm(question))return false;
  changingOption=true;
  try{
   if(!await ready())return false;
   await write({action:action==='delete'?'option_delete':'option_rename',column:key,old_value:old,value:action==='delete'?old:value,...(completed===undefined?{}:{completed})});
   if(filters[key]===old){if(action==='delete')delete filters[key];else filters[key]=value;}
   // Keep an open add/edit form and its other unsaved fields intact.
   document.querySelectorAll('input[data-work-choice]').forEach(input=>{if(input.dataset.workChoice===key&&input.value===old&&!input.classList.contains('work-cell')){input.value=action==='delete'?'':value;input.dispatchEvent(new Event('change',{bubbles:true}));}});
   await refresh();toast(action==='delete'?'تم حذف الاختيار وإفراغ قيمته فقط من الصفوف المرتبطة':'تم تحديث الاختيار في كل الصفوف المرتبطة');return true;
  }catch(err){toast(err.message,true);return false;}finally{changingOption=false;}
 }
 async function manageChoice(key,old,action){
  let value=old;if(action==='rename'){value=prompt('الاسم الجديد للاختيار (سيتم تحديث كل الصفوف المرتبطة):',old);if(value===null||!value.trim()||value.trim()===old)return;value=value.trim();}
  await changeChoice(key,old,value,action);
 }
 byId('workOptions').onclick=async()=>{
  if(!await ready())return;
  form('إدارة الاختيارات',`<div class="field"><label>الحقل</label><select name="column" id="workOptionColumn">${data.columns.filter(c=>c.kind==='select').map(c=>`<option value="${c.id}">${e(c.label)}</option>`).join('')}</select></div><div class="field"><label>الاختيار المستخدم المطلوب تعديله</label><select name="old_value" id="workOptionExisting"></select></div><div class="field"><label>اسم الاختيار</label><input name="value" id="workOptionValue" required maxlength="240"></div><label id="workDoneLabel"><input type="checkbox" name="completed" style="width:auto"> هذه الحالة تعني أن العمل مكتمل</label><p class="work-help" id="workOptionHelp"></p>`,async fd=>{
   const key=fd.get('column'),old=fd.get('old_value'),value=fd.get('value').trim();
   if(old){if(await changeChoice(key,old,value,'rename',fd.has('completed')))byId('modal').close();}
   else{await write({action:'option',column:key,value,completed:fd.has('completed')});await refresh();byId('modal').close();toast('تم حفظ تعريف الاختيار. سيظهر في الاقتراحات عند استخدامه في صف.');}
  },'<button type="button" class="button danger" id="workOptionDelete">حذف الاختيار من الحقل بكل الصفوف</button>');
  const selectOption=()=>{const c=data.columns.find(c=>c.id===byId('workOptionColumn').value),old=byId('workOptionExisting').value,opt=c.options.find(o=>o.value===old);byId('workOptionValue').value=old;byId('workForm').elements.completed.checked=!!opt?.completed;byId('workDoneLabel').hidden=c.id!=='status';byId('workOptionDelete').hidden=!old;const count=data.rows.filter(r=>r.cells[c.id]===old).length;byId('workOptionHelp').textContent=old?`مستخدم في ${count} صف، بما فيها الأرشيف. التعديل يشمل كل هذه الصفوف. الحذف يفرغ هذا الحقل فقط ولا يحذف سجلات الأعمال.`:'يمكنك كتابة قيمة جديدة مباشرة في أي صف. تظهر الاقتراحات المستخدمة فقط.';};
  const selectColumn=()=>{const key=byId('workOptionColumn').value;byId('workOptionExisting').innerHTML='<option value="">+ تعريف اختيار جديد</option>'+usedOptions(key).map(o=>`<option value="${e(o.value)}">${e(o.value)} (${o.count} صف)</option>`).join('');selectOption();};
  byId('workOptionColumn').onchange=selectColumn;byId('workOptionExisting').onchange=selectOption;
  byId('workOptionDelete').onclick=async()=>{if(await changeChoice(byId('workOptionColumn').value,byId('workOptionExisting').value,'','delete'))byId('modal').close();};selectColumn();
 };
 byId('workColumns').onclick=async()=>{if(!await ready())return;modal('الأعمدة وترتيب ظهورها',`<div class="work-form"><p class="work-help">الترتيب والاختيارات هنا يطبقان على الجدول والتصدير. البيانات في الأعمدة المخفية تظل قابلة للبحث.</p><div id="workColumnList"></div><button class="button primary" id="workNewColumn">＋ إضافة عمود</button><button class="button secondary" id="workColumnsClose">تم</button></div>`);const render=()=>{byId('workColumnList').innerHTML=order.map((key,i)=>`<div class="work-column-row"><input type="checkbox" data-visible="${key}" ${hidden.includes(key)?'':'checked'} aria-label="إظهار العمود"><span>${e(data.columns.find(c=>c.id===key).label)}</span><button class="button secondary" data-column-up="${i}" ${i===0?'disabled':''}>&#8593;</button><button class="button secondary" data-column-down="${i}" ${i===order.length-1?'disabled':''}>&#8595;</button></div>`).join('');};render();byId('workColumnList').onchange=ev=>{const k=ev.target.dataset.visible;if(k){if(!ev.target.checked&&columns().length===1){ev.target.checked=true;toast('يجب إظهار عمود واحد على الأقل',true);return;}hidden=ev.target.checked?hidden.filter(x=>x!==k):[...hidden,k];draw();}};byId('workColumnList').onclick=ev=>{const up=ev.target.dataset.columnUp,down=ev.target.dataset.columnDown;if(up!==undefined||down!==undefined){const i=Number(up??down),j=i+(up!==undefined?-1:1);[order[i],order[j]]=[order[j],order[i]];render();draw();}};byId('workColumnsClose').onclick=()=>byId('modal').close();byId('workNewColumn').onclick=()=>{byId('modal').close();form('إضافة عمود',`<div class="field"><label>اسم العمود</label><input name="label" required maxlength="80"></div><div class="field"><label>النوع</label><select name="kind"><option value="text">نص حر</option><option value="select">قائمة اختيارات قابلة للزيادة</option></select></div><div class="field"><label>الاختيارات الأولية (كل اختيار في سطر)</label><textarea name="options"></textarea></div>`,async fd=>{await write({action:'column',label:fd.get('label'),kind:fd.get('kind'),options:fd.get('options').split('\n').filter(Boolean)});await refresh();byId('modal').close();});};};
 byId('workBulk').onclick=async()=>{if(!selected.size)return toast('حدد الأعمال أولًا',true);if(!await ready())return;form(`تغيير حالة ${selected.size} عملًا`,`<div class="field"><label>الحالة</label><input name="status" data-work-choice="status" required maxlength="240"></div>`,async fd=>{await write({action:'bulk_status',ids:[...selected],status:fd.get('status')});await refresh();byId('modal').close();});};
 byId('workArchiveRows').onclick=()=>{if(selected.size&&confirm(`أرشفة ${selected.size} عملًا؟ يمكن استرجاعها من الأرشيف.`))action({action:'archive',ids:[...selected]});};
 byId('workRestoreRows').onclick=()=>selected.size?action({action:'restore',ids:[...selected]}):toast('حدد الأعمال أولًا',true);
 byId('workDeleteRows').onclick=()=>{if(selected.size&&confirm(`تحذير: سيتم حذف ${selected.size} عمل بشكل نهائي ولا يمكن التراجع.\nهل أنت متأكد؟`))action({action:'delete',ids:[...selected]});};
 byId('workSave').onclick=save;byId('workDiscard').onclick=()=>{if(confirm('إلغاء تعديلات الخلايا غير المحفوظة؟')){drafts.clear();draw();}};
 byId('workRefresh').onclick=async()=>{if(await ready())await refresh();};
 byId('workImport').onclick=async()=>{if(confirm('استيراد ١٨٨ عملًا من ملف أكتوبر المرفق؟ ستُضاف للقوائم الحالية بنفس بيانات الملف، بدون افتراض اكتمال أي عمل.'))await action({action:'import_reference'});};
 byId('workClear').onclick=()=>applySettings({order,hidden});
 for(const id of ['workSearch','workCompletion','workArchive','workFrom','workTo','workSort','workSort2','workDirection'])byId(id).addEventListener(id==='workSearch'?'input':'change',()=>{clearTimeout(searchTimer);if(id==='workSearch')searchTimer=setTimeout(draw,200);else draw();});
 byId('workFilters').onchange=ev=>{filters[ev.target.dataset.workFilter]=ev.target.value;draw();};
 byId('workViews').onchange=()=>{const v=data.views.find(v=>v.id===byId('workViews').value);if(v)applySettings(v.settings);};
 byId('workSaveView').onclick=async()=>{if(!await ready())return;form('حفظ طريقة عرض','<div class="field"><label>اسم العرض (مثل: متابعة أعمال أحمد)</label><input name="name" required maxlength="80"></div>',async fd=>{await write({action:'view',name:fd.get('name'),settings:settings()});await refresh();byId('modal').close();});};
 byId('workDeleteView').onclick=()=>{const id=byId('workViews').value;if(id&&confirm('حذف طريقة العرض المحفوظة؟'))action({action:'view_delete',id});};
 byId('workKeepOrder').onclick=async()=>{if(!await ready())return;const rows=visible(),ids=new Set(rows.map(r=>r.id)),queue=rows.map(r=>r.id);const all=data.rows.map(r=>ids.has(r.id)?queue.shift():r.id);if(await action({action:'reorder',ids:all})){byId('workSort').value='';byId('workSort2').value='';draw();toast('تم تثبيت الترتيب ويمكن تحريك الصفوف بالأسهم');}};
 panel.addEventListener('input',ev=>{const el=ev.target;if(!el.matches('.work-cell'))return;const row=data.rows.find(r=>r.id===el.dataset.row);drafts.set(row.id,{...current(row),[el.dataset.col]:el.value});el.closest('tr')._workHTML=null;el.classList.add('dirty');sizeCell(el);if(el.dataset.col==='status'){tintRow(el.closest('tr'),row);drawWorkStats();}updateSave();});
 panel.addEventListener('paste',ev=>{const el=ev.target,text=ev.clipboardData?.getData('text/plain');if(!el.matches('.work-cell')||!text?.includes('\t'))return;ev.preventDefault();const matrix=text.replace(/\r/g,'').replace(/\n$/,'').split('\n').map(line=>line.split('\t')),rows=visible(),cols=columns(),start=rows.findIndex(r=>r.id===el.dataset.row),column=cols.findIndex(c=>c.id===el.dataset.col);if(start+matrix.length>rows.length||matrix.some(line=>column+line.length>cols.length)){toast('النطاق المنسوخ أكبر من المساحة المتاحة. أضف الصفوف أو الأعمدة المطلوبة أولًا.',true);return;}matrix.forEach((line,i)=>{const row=rows[start+i],cells={...current(row)};line.forEach((value,j)=>cells[cols[column+j].id]=value);drafts.set(row.id,cells);});draw();toast(`تم لصق ${matrix.length} صف. راجع الخلايا ثم احفظ التعديلات.`);});
 panel.addEventListener('change',ev=>{const el=ev.target;if(el.dataset.workSelect){el.checked?selected.add(el.dataset.workSelect):selected.delete(el.dataset.workSelect);updateSave();}if(el.id==='workSelectAll'){selected=el.checked?new Set(visible().map(r=>r.id)):new Set();draw();}});
 panel.addEventListener('click',async ev=>{const el=ev.target.closest('button');if(!el||!data)return;if(el.dataset.workCopy)add(data.rows.find(r=>r.id===el.dataset.workCopy));if(el.dataset.workDone){const row=data.rows.find(r=>r.id===el.dataset.workDone),done=isDone(row),opts=data.columns.find(c=>c.id==='status').options;const status=opts.find(o=>Boolean(o.completed)!==done)?.value;if(status===undefined)return toast('أضف حالة مناسبة وحدد هل تعني الاكتمال من إدارة الاختيارات',true);await action({action:'bulk_status',ids:[row.id],status});}if(el.dataset.workMove){if(byId('workSort').value||byId('workSort2').value)return toast('اضغط «تثبيت الترتيب الحالي» قبل التحريك اليدوي',true);if(!await ready())return;const rows=visible(),i=rows.findIndex(r=>r.id===el.dataset.workMove),j=i+Number(el.dataset.step);if(j<0||j>=rows.length)return;const all=data.rows.map(r=>r.id),a=all.indexOf(rows[i].id),b=all.indexOf(rows[j].id);[all[a],all[b]]=[all[b],all[a]];await action({action:'reorder',ids:all});}if(el.dataset.workDelete){const row=data.rows.find(r=>r.id===el.dataset.workDelete);const desc=(current(row).description||'').slice(0,60);if(confirm(`حذف نهائي: "${desc}"؟\nهذا الإجراء لا يمكن التراجع عنه.`))await action({action:'delete',ids:[el.dataset.workDelete]});}});
 document.addEventListener('keydown',ev=>{if(!panel.hidden&&(ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==='s'){ev.preventDefault();ev.stopImmediatePropagation();save();}},true);
 window.addEventListener('beforeunload',ev=>{if(drafts.size){ev.preventDefault();ev.returnValue='';}});
 nav.onclick=async()=>{if(pending.size)return toast('احفظ تعديلات قوة المواقع أولًا',true);document.body.classList.remove('fleet-mode','site-reports-mode');document.body.classList.add('works-mode');document.querySelectorAll('.sidebar .nav').forEach(n=>n.classList.remove('active'));nav.classList.add('active');panel.hidden=false;if(!loaded)await refresh();};
 document.querySelectorAll('.sidebar .nav').forEach(btn=>{if(btn===nav)return;btn.addEventListener('click',ev=>{if(!panel.hidden&&drafts.size){ev.preventDefault();ev.stopImmediatePropagation();toast('احفظ تعديلات جدول الأعمال أو ألغها قبل الانتقال',true);return;}document.body.classList.remove('works-mode');panel.hidden=true;nav.classList.remove('active');},true);});
 byId('modal').addEventListener('close',()=>byId('modal').classList.remove('work-wide'));
 function buildZip(files){
  const enc=new TextEncoder();
  const crcTable=new Uint32Array(256);
  for(let i=0;i<256;i++){let c=i;for(let k=0;k<8;k++)c=(c&1)?(0xedb88320^(c>>>1)):(c>>>1);crcTable[i]=c>>>0;}
  const crc32=bytes=>{let c=0xffffffff;for(let i=0;i<bytes.length;i++)c=crcTable[(c^bytes[i])&0xff]^(c>>>8);return(c^0xffffffff)>>>0;};
  const localParts=[],centralParts=[];
  let offset=0;
  for(const file of files){
   const name=enc.encode(file.name),data=file.bytes,crc=crc32(data),len=data.length;
   const lh=new DataView(new ArrayBuffer(30));
   lh.setUint32(0,0x04034b50,true);lh.setUint16(4,20,true);lh.setUint16(6,0x0800,true);
   lh.setUint16(8,0,true);lh.setUint16(10,0,true);lh.setUint16(12,0,true);
   lh.setUint32(14,crc,true);lh.setUint32(18,len,true);lh.setUint32(22,len,true);
   lh.setUint16(26,name.length,true);lh.setUint16(28,0,true);
   localParts.push(new Uint8Array(lh.buffer),name,data);

   const ch=new DataView(new ArrayBuffer(46));
   ch.setUint32(0,0x02014b50,true);ch.setUint16(4,20,true);ch.setUint16(6,20,true);
   ch.setUint16(8,0x0800,true);ch.setUint16(10,0,true);ch.setUint16(12,0,true);ch.setUint16(14,0,true);
   ch.setUint32(16,crc,true);ch.setUint32(20,len,true);ch.setUint32(24,len,true);
   ch.setUint16(28,name.length,true);ch.setUint16(30,0,true);ch.setUint16(32,0,true);
   ch.setUint16(34,0,true);ch.setUint16(36,0,true);ch.setUint32(38,0,true);
   ch.setUint32(42,offset,true);
   centralParts.push(new Uint8Array(ch.buffer),name);
   offset+=30+name.length+len;
  }
  let centralSize=0;for(const p of centralParts)centralSize+=p.length;
  const eocd=new DataView(new ArrayBuffer(22));
  eocd.setUint32(0,0x06054b50,true);eocd.setUint16(4,0,true);eocd.setUint16(6,0,true);
  eocd.setUint16(8,files.length,true);eocd.setUint16(10,files.length,true);
  eocd.setUint32(12,centralSize,true);eocd.setUint32(16,offset,true);eocd.setUint16(20,0,true);
  return new Blob([...localParts,...centralParts,new Uint8Array(eocd.buffer)],{type:'application/zip'});
 }
 byId('workPrint').onclick=async()=>{
  if(!await ready())return;
  const splitCols=data.columns.filter(c=>c.kind==='select');
  const splitOptions=splitCols.map(c=>`<option value="${e(c.id)}">كل ${e(c.label)} في ملف PDF منفصل</option>`).join('');
  modal('معاينة وطباعة وتصدير الأعمال',`<div class="work-form"><div class="form-grid"><div class="field full"><label>عنوان التقرير (الجملة أعلى التقرير)</label><input type="text" id="wpTitle" placeholder="مثال: الأعمال المطلوبة (17/10 حتي 22/10)... أو اتركه فارغًا للعنوان التلقائي" maxlength="200"></div><div class="field"><label>الأعمال المراد تصديرها</label><select id="wpScope"><option value="filtered">نتائج البحث والفلاتر الحالية (${visible().length})</option><option value="all">كل الأعمال الحالية (${data.rows.filter(r=>!r.archived).length})</option><option value="selected">الأعمال المحددة (${selected.size})</option><option value="everything">كل الأعمال مع الأرشيف (${data.rows.length})</option></select></div><div class="field"><label>تقسيم وتصدير PDF منفصل حسب</label><select id="wpSplitBy"><option value="">ملف واحد مجمع (الوضع العادي)</option>${splitOptions}</select></div><div class="field"><label>اتجاه الصفحة</label><select id="wpOrientation"><option value="landscape">أفقي — Landscape</option><option value="portrait">رأسي — Portrait</option></select></div><div class="field"><label>صفوف فارغة في نهاية الجدول للملاحظات اليدوية</label><input type="number" id="wpBlankRows" value="0" min="0" max="200" step="1"><small>لا تُضاف إلى سجلات الأعمال ولا تُحسب ضمن عدد المهام.</small></div><div class="field"><label>حجم الورق</label><select id="wpPaper"><option>A4</option><option>A3</option></select></div><div class="field"><label>الأعمال من (افتراضي إذا لم يُحدد عنوان)</label><input type="date" id="wpFrom"></div><div class="field"><label>الأعمال إلى (افتراضي إذا لم يُحدد عنوان)</label><input type="date" id="wpTo"></div><div class="field"><label>تاريخ الطباعة</label><input type="date" id="wpPrinted" value="${data.today}" required></div></div><label><input type="checkbox" id="wpOpen" style="width:auto"> غير المكتمل فقط</label><p class="work-help">التقرير بنفس ترتيب العرض والأعمدة الظاهرة. يمكنك كتابة أي عنوان حر بالأعلى أو تركه فارغًا ليُكتب تلقائيًا حسب تواريخ السجل. عند اختيار «تقسيم حسب» يتم تصدير ملف PDF منفصل لكل مجموعة داخل ملف ZIP واحد. Excel يضبط العرض على صفحة واحدة.</p><p id="wpStatus" class="work-status" role="status" hidden></p><p id="wpError" class="form-error" role="alert"></p><div class="form-actions"><button class="button secondary" id="wpPreview">تحديث المعاينة</button><button class="button secondary" id="wpPrint">طباعة</button><button class="button primary" id="wpPdf">تنزيل PDF</button><button class="button primary" id="wpBatchPdf" hidden>تنزيل ملفات PDF منفصلة (ZIP)</button><button class="button secondary" id="wpExcel">تنزيل Excel</button></div><iframe title="معاينة جدول الأعمال" id="wpFrame" class="work-print-preview"></iframe></div>`);byId('modal').classList.add('work-wide');
  const scopedRows=()=>{const scope=byId('wpScope').value;let rows=scope==='filtered'?visible():scope==='selected'?visible().filter(r=>selected.has(r.id)):sorted(data.rows.filter(r=>scope==='everything'||!r.archived));if(byId('wpOpen').checked)rows=rows.filter(r=>!isDone(r));return rows;};
  const buildGroups=()=>{const splitKey=byId('wpSplitBy').value;if(!splitKey)return [];const col=data.columns.find(c=>c.id===splitKey);const map=new Map();for(const r of scopedRows()){const val=String(current(r)[splitKey]||'').trim()||`بدون ${col?.label||'تحديد'}`;if(!map.has(val))map.set(val,[]);map.get(val).push(r);}return [...map.entries()].map(([label,rows])=>({colLabel:col?.label||'',label,rows}));};
  const updateSplitUI=()=>{const splitKey=byId('wpSplitBy').value,batchBtn=byId('wpBatchPdf'),pdfBtn=byId('wpPdf');if(!batchBtn||!pdfBtn)return;if(splitKey){const groups=buildGroups();batchBtn.hidden=false;batchBtn.textContent=`تنزيل ${groups.length} ملف PDF منفصل (ZIP)`;batchBtn.disabled=groups.length===0;pdfBtn.classList.remove('primary');pdfBtn.classList.add('secondary');}else{batchBtn.hidden=true;pdfBtn.classList.add('primary');pdfBtn.classList.remove('secondary');}};
  const payload=(overrideRows=null,overrideTitle=null)=>{const scope=byId('wpScope').value;const rows=overrideRows||(scope==='filtered'?visible():scope==='selected'?visible().filter(r=>selected.has(r.id)):sorted(data.rows.filter(r=>scope==='everything'||!r.archived)));return {revision:data.revision,ids:rows.map(r=>r.id),columns:columns().map(c=>c.id),orientation:byId('wpOrientation').value,paper:byId('wpPaper').value,from:byId('wpFrom').value,to:byId('wpTo').value,title:overrideTitle!==null?overrideTitle:byId('wpTitle').value.trim(),printed:byId('wpPrinted').value,blank_rows:Number(byId('wpBlankRows').value),unfinished:byId('wpOpen').checked};};
  let exporting=false;
  let pendingPreview=false;
  async function fetchPdfBlob(request){
   const response=await fetch('/api/works/export/pdf',{
    method:'POST',headers:{'Content-Type':'application/json','X-Kayan-Token':data.token},
    body:JSON.stringify(request),signal:AbortSignal.timeout(35000)
   });
   if(!response.ok){
    const result=await response.json().catch(()=>({}));
    throw Error(result.error||`تعذر تجهيز التقرير (HTTP ${response.status}). حاول مرة أخرى.`);
   }
   let file=response;
   if(response.headers.get('X-Kayan-Chromium-Pdf')==='1'){
    const html=await response.text();
    file=await fetch('/api/pdf',{
     method:'POST',headers:{'Content-Type':'application/json'},signal:AbortSignal.timeout(25000),
     body:JSON.stringify({html,format:request.paper,landscape:request.orientation==='landscape'})
    });
    if(!file.ok||!file.headers.get('Content-Type')?.includes('application/pdf'))throw Error('تعذر توليد ملف PDF عبر السحابة.');
   }
   const blob=await file.blob();
   if(!blob.size||await blob.slice(0,5).text()!=='%PDF-')throw Error('لم يصل ملف PDF صالح.');
   return blob;
  }
  async function exportBatchPdf(){
   if(exporting)return;
   const error=byId('wpError'),status=byId('wpStatus'),frame=byId('wpFrame');
   if(!error||!status||!frame)return;
   const groups=buildGroups();
   if(!groups.length){error.textContent='لا توجد أعمال توافق اختيارات التصدير.';return;}
   exporting=true;error.textContent='';status.hidden=false;
   const buttons=['wpPreview','wpPrint','wpPdf','wpBatchPdf','wpExcel'].map(id=>byId(id));
   buttons.forEach(button=>{if(button)button.disabled=true;});
   try{
    const baseTitle=byId('wpTitle').value.trim();
    const fromTxt=byId('wpFrom').value||'بداية السجل',toTxt=byId('wpTo').value||'نهاية السجل';
    const files=[],usedNames=new Set();
    for(let i=0;i<groups.length;i++){
     const g=groups[i];
     status.textContent=`جارٍ تجهيز ملف ${i+1} من ${groups.length}: ${g.label}…`;
     const groupTitle=baseTitle?`${baseTitle} — ${g.label}`:`${g.colLabel}: ${g.label} (من ${fromTxt} إلى ${toTxt})`;
     const blob=await fetchPdfBlob(payload(g.rows,groupTitle));
     const bytes=new Uint8Array(await blob.arrayBuffer());
     const safeBase=g.label.replace(/[\\/:*?"<>|\x00-\x1f]/g,'-').trim()||`مجموعة-${i+1}`;
     let fileName=`${safeBase}-${byId('wpPrinted').value}.pdf`,n=2;
     while(usedNames.has(fileName)){fileName=`${safeBase}-${n++}-${byId('wpPrinted').value}.pdf`;}
     usedNames.add(fileName);
     files.push({name:fileName,bytes});
    }
    const zipBlob=buildZip(files);
    const colLabel=(groups[0].colLabel||'التصنيف').replace(/[\\/:*?"<>|\x00-\x1f]/g,'-');
    const url=URL.createObjectURL(zipBlob),a=document.createElement('a');
    a.href=url;a.download=`جدول-الأعمال-حسب-${colLabel}-${byId('wpPrinted').value}.zip`;
    document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),60000);
    status.textContent=`تم تجهيز وتنزيل ${files.length} ملف PDF منفصل داخل ملف ZIP بنجاح.`;
   }catch(err){
    status.hidden=true;
    error.textContent=err.name==='TimeoutError'?'انتهت مهلة تجهيز أحد الملفات. حاول مرة أخرى.':err.message;
   }finally{
    exporting=false;
    buttons.forEach(button=>{if(button)button.disabled=false;});
    updateSplitUI();
   }
  }
  async function exportReport(fmt,print=false){
   if(exporting){if(fmt==='html')pendingPreview=true;return;}
   const error=byId('wpError'),status=byId('wpStatus'),frame=byId('wpFrame');
   if(!error||!frame)return;
   exporting=true;
   error.textContent='';
   if(status)status.hidden=true;
   const buttons=['wpPreview','wpPrint','wpPdf','wpBatchPdf','wpExcel'].map(id=>byId(id));
   buttons.forEach(button=>{if(button)button.disabled=true;});
   try{
    const request=payload();
    const response=await fetch('/api/works/export/'+fmt,{
     method:'POST',headers:{'Content-Type':'application/json','X-Kayan-Token':data.token},
     body:JSON.stringify(request),signal:AbortSignal.timeout(35000)
    });
    if(!response.ok){
     const result=await response.json().catch(()=>({}));
     throw Error(result.error||`تعذر تجهيز التقرير (HTTP ${response.status}). حاول مرة أخرى.`);
    }
    let file=response, fallbackHtml;
    if(fmt==='pdf'&&response.headers.get('X-Kayan-Chromium-Pdf')==='1'){
     const html=await response.text();
     try{
      file=await fetch('/api/pdf',{
       method:'POST',headers:{'Content-Type':'application/json'},signal:AbortSignal.timeout(20000),
       body:JSON.stringify({html,format:request.paper,landscape:request.orientation==='landscape'})
      });
      if(!file.ok||!file.headers.get('Content-Type')?.includes('application/pdf'))throw Error();
     }catch{
      fallbackHtml=html;
      error.textContent='تعذّر التنزيل المباشر. اختر «حفظ كملف PDF» من نافذة الطباعة.';
      print=true;
     }
    }
    if(fmt==='html'||fallbackHtml){
     const html=fallbackHtml||await response.text();
     if(!frame.isConnected)return;
     await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('تأخر تحميل المعاينة. يمكنك تنزيل الملف مباشرة.')),10000);
      frame.onload=async()=>{
       try{await frame.contentDocument.fonts.ready;resolve();}
       catch(err){reject(err);}
       finally{clearTimeout(timer);}
      };
      frame.srcdoc=html;
     });
     if(print&&frame.isConnected){frame.contentWindow.focus();frame.contentWindow.print();}
    }else{
     const blob=await file.blob();
     if(!blob.size||(fmt==='pdf'&&await blob.slice(0,5).text()!=='%PDF-'))
      throw Error('لم يصل ملف صالح. حاول التصدير مرة أخرى.');
     const url=URL.createObjectURL(blob),a=document.createElement('a');
     a.href=url;
     a.download=`جدول-الأعمال-${request.printed}.${fmt}`;
     document.body.append(a);a.click();a.remove();
     setTimeout(()=>URL.revokeObjectURL(url),60000);
    }
   }catch(err){
    error.textContent=err.name==='TimeoutError'?'انتهت مهلة تجهيز التقرير. جرّب تحديد عدد أقل من الصفوف.':err.message;
   }finally{
    exporting=false;
    buttons.forEach(button=>{if(button)button.disabled=false;});
    updateSplitUI();
    if(pendingPreview&&frame.isConnected){pendingPreview=false;void exportReport('html');}
   }
  }
  byId('wpPreview').onclick=()=>exportReport('html');byId('wpPrint').onclick=()=>exportReport('html',true);byId('wpPdf').onclick=()=>exportReport('pdf');byId('wpBatchPdf').onclick=()=>exportBatchPdf();byId('wpExcel').onclick=()=>exportReport('xlsx');
  byId('wpSplitBy').onchange=()=>updateSplitUI();
  let wpTitleDebounce;byId('wpTitle').oninput=()=>{clearTimeout(wpTitleDebounce);wpTitleDebounce=setTimeout(()=>exportReport('html'),400);};
  for(const id of ['wpScope','wpOrientation','wpPaper','wpBlankRows','wpFrom','wpTo','wpPrinted','wpOpen']){byId(id).onchange=()=>{updateSplitUI();exportReport('html');};}
  updateSplitUI();
  await exportReport('html');
 };

})();
