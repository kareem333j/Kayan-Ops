"""Flexible work register; all edits share the existing transactional audit/backup."""
from core.db import read_batch
import json
import re
import uuid
from datetime import datetime, date
from pathlib import Path

DEFAULTS = [('department','القسم','select',22),('serial','م','text',6),
            ('site','الموقع','select',22),('description','البيان','text',60),
            ('status','الحالة','select',18),('owner','المسؤول','select',22),
            ('followup','مسؤول المتابعة','select',22),('notes','ملاحظات','text',30)]


def today():
    # Windows may not ship IANA timezone data; tzdata is declared for installations.
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo('Africa/Cairo')).date().isoformat()
    except ImportError:
        return date.today().isoformat()
    except KeyError:
        return date.today().isoformat()


def initialize(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS work_columns(id TEXT PRIMARY KEY,label TEXT NOT NULL,kind TEXT NOT NULL,position INTEGER NOT NULL,width INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS work_options(column_id TEXT NOT NULL REFERENCES work_columns(id),value TEXT NOT NULL,completed INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(column_id,value));
    CREATE TABLE IF NOT EXISTS work_tasks(id TEXT PRIMARY KEY,cells TEXT NOT NULL,created_on TEXT NOT NULL,updated_at TEXT NOT NULL,position INTEGER NOT NULL,archived INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS work_views(id TEXT PRIMARY KEY,name TEXT NOT NULL,settings TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS work_imports(hash TEXT PRIMARY KEY);
    ''')
    first_setup=not db.execute('SELECT 1 FROM work_columns').fetchone()
    for i,(key,label,kind,width) in enumerate(DEFAULTS):
        db.execute('INSERT OR IGNORE INTO work_columns VALUES(?,?,?,?,?)',(key,label,kind,i,width))
    for value,done in ([('لم يبدأ',0),('جارٍ التنفيذ',0),('متوقف',0),('مكتمل',1)] if first_setup else []):
        db.execute('INSERT OR IGNORE INTO work_options(column_id,value,completed) VALUES(?,?,?)',('status',value,done))


def snapshot(store, *, report_ids=None):
    tasks_query = ('SELECT * FROM work_tasks ORDER BY position,id', ())
    views_query = ('SELECT * FROM work_views ORDER BY name', ())
    if report_ids is not None:
        predicate = 'id = ANY(?)' if store.is_postgres else 'id IN (SELECT value FROM json_each(?))'
        ids = report_ids if store.is_postgres else json.dumps(report_ids)
        tasks_query = ('SELECT id,cells,created_on FROM work_tasks WHERE ' + predicate, (ids,))
        views_query = ('SELECT 1 WHERE FALSE', ())
    with store.reader() as db:
        revision, columns, options, tasks, views = read_batch(
            db,
            ("SELECT value FROM meta WHERE key='revision'", ()),
            ('SELECT * FROM work_columns ORDER BY position', ()),
            ('SELECT column_id,value,completed FROM work_options ORDER BY rowid', ()),
            tasks_query,
            views_query,
        )
        columns = list(map(dict, columns))
        opts_by_col={}
        for opt in options:
            opts_by_col.setdefault(opt['column_id'],[]).append({'value':opt['value'],'completed':opt['completed']})
        for c in columns:
            c['options']=opts_by_col.get(c['id'],[])
        completed={r['value'] for c in columns if c['id']=='status' for r in c['options'] if r['completed']}
        tasks = list(map(dict, tasks))
        for r in tasks:
            r['cells']=json.loads(r['cells']);r['completed']=r['cells'].get('status','') in completed
        return dict(columns=columns,rows=tasks,today=today(),revision=int(revision[0][0]),
                    views=[dict(id=r['id'],name=r['name'],settings=json.loads(r['settings'])) for r in views])


def clean(value, limit=6000):
    if not isinstance(value,str) or len(value)>limit or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',value):
        raise ValueError(f'النص غير صالح أو أطول من {limit} حرفًا')
    return value.strip()


def save_cells(db,cells):
    if not isinstance(cells,dict):raise ValueError('بيانات الصف غير صحيحة')
    columns={r['id']:r for r in db.execute('SELECT * FROM work_columns')}
    if set(cells)-set(columns):raise ValueError('عمود غير موجود؛ أعد تحميل الصفحة')
    result={k:clean(v,240 if columns[k]['kind']=='select' else 6000) for k,v in cells.items()}
    if not result.get('description'):raise ValueError('بيان العمل مطلوب')
    for k,v in result.items():
        if v and columns[k]['kind']=='select':db.execute('INSERT OR IGNORE INTO work_options(column_id,value,completed) VALUES(?,?,0)',(k,v))
    return result


def next_serial(db,site):
    highest=0
    for row in db.execute('SELECT cells FROM work_tasks'):
        cells=json.loads(row['cells'])
        value=cells.get('serial','').strip()
        if cells.get('site','').strip()==site.strip() and re.fullmatch(r'\d{1,18}',value):
            highest=max(highest,int(value))
    return str(highest+1)


def mutate(store,data):
    if not isinstance(data,dict) or type(data.get('revision')) is not int:raise ValueError('أعد تحميل البيانات قبل الحفظ')
    action=data.get('action'); ident=data.get('id') or uuid.uuid4().hex
    with store.mutation(data['revision']) as db:
        if action=='save_many':
            changes=data.get('changes')
            if not isinstance(changes,list) or not changes or len(changes)>10000:raise ValueError('تعديلات غير صالحة')
            seen=set()
            for change in changes:
                key=change.get('id')
                if key in seen or not db.execute('SELECT 1 FROM work_tasks WHERE id=?',(key,)).fetchone():raise ValueError('صف مكرر أو غير موجود')
                seen.add(key);cells=save_cells(db,change.get('cells'))
                db.execute('UPDATE work_tasks SET cells=?,updated_at=? WHERE id=?',(json.dumps(cells,ensure_ascii=False),datetime.now().isoformat(),key))
        elif action=='save':
            cells=save_cells(db,data.get('cells'))
            old=db.execute('SELECT * FROM work_tasks WHERE id=?',(ident,)).fetchone()
            if data.get('id') and not old:raise ValueError('العمل غير موجود')
            stamp=datetime.now().isoformat(timespec='seconds')
            if old:db.execute('UPDATE work_tasks SET cells=?,updated_at=? WHERE id=?',(json.dumps(cells,ensure_ascii=False),stamp,ident))
            else:
                if data.get('auto_serial') is True or not cells.get('serial'):
                    cells['serial']=next_serial(db,cells.get('site',''))
                pos=db.execute('SELECT COALESCE(MAX(position),0)+1 FROM work_tasks').fetchone()[0]
                site=cells.get('site','')
                siblings=[r['position'] for r in db.execute('SELECT cells,position FROM work_tasks WHERE archived=0 ORDER BY position,id') if json.loads(r['cells']).get('site','')==site]
                if site and siblings:
                    pos=siblings[-1]+1
                    db.execute('UPDATE work_tasks SET position=position+1 WHERE position>=?',(pos,))
                db.execute('INSERT INTO work_tasks VALUES(?,?,?,?,?,0)',(ident,json.dumps(cells,ensure_ascii=False),today(),stamp,pos))
        elif action in ('archive','restore','bulk_status','delete'):
            ids=data.get('ids',[])
            if not isinstance(ids,list) or not ids or len(ids)>10000 or len(set(ids))!=len(ids):raise ValueError('اختر أعمالًا صحيحة')
            for key in ids:
                row=db.execute('SELECT * FROM work_tasks WHERE id=?',(key,)).fetchone()
                if not row:raise ValueError('أحد الأعمال غير موجود')
                if action=='bulk_status':
                    cells=json.loads(row['cells']);cells['status']=clean(data.get('status'),240);cells=save_cells(db,cells)
                    db.execute('UPDATE work_tasks SET cells=?,updated_at=? WHERE id=?',(json.dumps(cells,ensure_ascii=False),datetime.now().isoformat(),key))
                elif action=='delete':
                    db.execute('DELETE FROM work_tasks WHERE id=?',(key,))
                else:db.execute('UPDATE work_tasks SET archived=? WHERE id=?',(int(action=='archive'),key))
        elif action=='column':
            label=clean(data.get('label'),80)
            if not label:raise ValueError('اسم العمود مطلوب')
            kind=data.get('kind')
            if kind not in ('text','select'):raise ValueError('نوع العمود غير صالح')
            if db.execute('SELECT 1 FROM work_columns WHERE label=?',(label,)).fetchone():raise ValueError('اسم العمود موجود')
            if db.execute('SELECT COUNT(*) FROM work_columns').fetchone()[0]>=40:raise ValueError('الحد الأقصى 40 عمودًا')
            db.execute('INSERT INTO work_columns VALUES(?,?,?,?,?)',(ident,label,kind,db.execute('SELECT MAX(position)+1 FROM work_columns').fetchone()[0],24))
            for v in data.get('options',[]):
                v=clean(v,240)
                if v:db.execute('INSERT OR IGNORE INTO work_options(column_id,value,completed) VALUES(?,?,0)',(ident,v))
        elif action=='option_rename':
            key=data.get('column');old=clean(data.get('old_value'),240);value=clean(data.get('value'),240)
            col=db.execute('SELECT * FROM work_columns WHERE id=?',(key,)).fetchone()
            option=db.execute('SELECT * FROM work_options WHERE column_id=? AND value=?',(key,old)).fetchone()
            if not col or col['kind']!='select' or not option or not value:raise ValueError('اختر قيمة موجودة وأدخل اسمًا صحيحًا')
            target=db.execute('SELECT * FROM work_options WHERE column_id=? AND value=?',(key,value)).fetchone() if old!=value else None
            if target:
                # Merge labels only. Keep the destination's completion semantics and
                # every task (including its serial, position, and archived flag).
                db.execute('DELETE FROM work_options WHERE column_id=? AND value=?',(key,old))
            else:
                done=int(data.get('completed',bool(option['completed'])) is True) if key=='status' else 0
                db.execute('UPDATE work_options SET value=?,completed=? WHERE column_id=? AND value=?',(value,done,key,old))
            for row in db.execute('SELECT id,cells FROM work_tasks').fetchall():
                cells=json.loads(row['cells'])
                if cells.get(key)==old:
                    cells[key]=value
                    db.execute('UPDATE work_tasks SET cells=?,updated_at=? WHERE id=?',(json.dumps(cells,ensure_ascii=False),datetime.now().isoformat(),row['id']))
            for view in db.execute('SELECT * FROM work_views').fetchall():
                settings=json.loads(view['settings'])
                if settings.get('filters',{}).get(key)==old:
                    settings['filters'][key]=value
                    db.execute('UPDATE work_views SET settings=? WHERE id=?',(json.dumps(settings,ensure_ascii=False),view['id']))
        elif action=='option_delete':
            key=data.get('column');value=clean(data.get('value'),240)
            col=db.execute('SELECT * FROM work_columns WHERE id=?',(key,)).fetchone()
            option=db.execute('SELECT * FROM work_options WHERE column_id=? AND value=?',(key,value)).fetchone()
            if not col or col['kind']!='select' or not option:raise ValueError('الاختيار غير موجود أو تم حذفه مسبقًا')
            db.execute('DELETE FROM work_options WHERE column_id=? AND value=?',(key,value))
            for row in db.execute('SELECT id,cells FROM work_tasks').fetchall():
                cells=json.loads(row['cells'])
                if cells.get(key)==value:
                    cells[key]=''
                    db.execute('UPDATE work_tasks SET cells=?,updated_at=? WHERE id=?',(json.dumps(cells,ensure_ascii=False),datetime.now().isoformat(),row['id']))
            for view in db.execute('SELECT * FROM work_views').fetchall():
                settings=json.loads(view['settings'])
                if settings.get('filters',{}).get(key)==value:
                    del settings['filters'][key]
                    db.execute('UPDATE work_views SET settings=? WHERE id=?',(json.dumps(settings,ensure_ascii=False),view['id']))
        elif action=='option':
            key=data.get('column'); value=clean(data.get('value'),240)
            col=db.execute('SELECT * FROM work_columns WHERE id=?',(key,)).fetchone()
            if not col or col['kind']!='select' or not value:raise ValueError('اختر عمود اختيارات وأدخل قيمة')
            db.execute('INSERT INTO work_options(column_id,value,completed) VALUES(?,?,?) ON CONFLICT(column_id,value) DO UPDATE SET completed=excluded.completed',(key,value,int(key=='status' and data.get('completed') is True)))
        elif action=='reorder':
            ids=data.get('ids',[]); existing={r[0] for r in db.execute('SELECT id FROM work_tasks')}
            if len(ids)!=len(existing) or set(ids)!=existing:raise ValueError('ترتيب غير مكتمل؛ حدّث البيانات')
            for i,key in enumerate(ids):db.execute('UPDATE work_tasks SET position=? WHERE id=?',(i,key))
        elif action=='view':
            name=clean(data.get('name'),80)
            if not name or not isinstance(data.get('settings'),dict):raise ValueError('اسم العرض وإعداداته مطلوبان')
            db.execute('INSERT INTO work_views(id,name,settings) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,settings=excluded.settings',(ident,name,json.dumps(data['settings'],ensure_ascii=False)))
        elif action=='view_delete':db.execute('DELETE FROM work_views WHERE id=?',(ident,))
        elif action=='import_reference':
            source=Path(__file__).with_name('work_reference.json')
            import hashlib
            content=source.read_bytes();digest=hashlib.sha256(content).hexdigest()
            if db.execute('SELECT 1 FROM work_imports WHERE hash=?',(digest,)).fetchone():raise ValueError('تم استيراد هذا النموذج بالفعل')
            pos=db.execute('SELECT COALESCE(MAX(position),0) FROM work_tasks').fetchone()[0]
            for i,cells in enumerate(json.loads(content)):
                cells=save_cells(db,cells)
                db.execute('INSERT INTO work_tasks VALUES(?,?,?,?,?,0)',(uuid.uuid4().hex,json.dumps(cells,ensure_ascii=False),today(),datetime.now().isoformat(),pos+i+1))
            db.execute('INSERT INTO work_imports VALUES(?)',(digest,))
        else:raise ValueError('عملية غير مدعومة')
        store.audit(db,'جدول الأعمال: '+str(action),data)
    return ident


def report(store,data):
    ids=data.get('ids'); keys=data.get('columns')
    if not isinstance(ids,list) or not ids or not all(isinstance(key,str) for key in ids) or len(set(ids))!=len(ids):raise ValueError('لا توجد أعمال محددة للتصدير')
    snap=snapshot(store, report_ids=ids)
    if data.get('revision')!=snap['revision']:raise ValueError('تغيرت البيانات؛ حدّث الجدول قبل التصدير')
    rows={r['id']:r for r in snap['rows']}; cols={c['id']:c for c in snap['columns']}
    if set(ids)-set(rows):raise ValueError('أعمال غير موجودة')
    if not isinstance(keys,list) or not keys or len(set(keys))!=len(keys) or set(keys)-set(cols):raise ValueError('اختر أعمدة صحيحة')
    orientation=data.get('orientation','landscape');paper=data.get('paper','A4')
    blank_rows=data.get('blank_rows',0)
    if type(blank_rows) is not int or not 0<=blank_rows<=200:raise ValueError('عدد الصفوف الفارغة يجب أن يكون عددًا صحيحًا من 0 إلى 200')
    if orientation not in ('landscape','portrait') or paper not in ('A4','A3'):raise ValueError('حجم الصفحة غير صالح')
    title=clean(str(data['title']),200) if data.get('title') and str(data['title']).strip() else ''
    dates={}
    for k in ('from','to','printed'):
        v=data.get(k) or (snap['today'] if k=='printed' else '')
        dates[k]=date.fromisoformat(v).isoformat() if v else ''
    if dates['from'] and dates['to'] and dates['from']>dates['to']:raise ValueError('بداية فترة التقرير بعد نهايتها')
    selected=[rows[k] for k in ids]
    if data.get('unfinished'):selected=[r for r in selected if not r['completed']]
    if not selected:raise ValueError('لا توجد أعمال توافق اختيارات الطباعة')
    return dict(rows=selected,columns=[cols[k] for k in keys],today=snap['today'],orientation=orientation,paper=paper,blank_rows=blank_rows,title=title,**dates)
