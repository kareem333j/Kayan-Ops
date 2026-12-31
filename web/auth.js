'use strict';
(() => {
    let authState = { authenticated: false, require_auth: true, user: null, system_settings: null };
    let usersCache = null;

    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));

    // A modal dialog makes the background inert, including open editing forms.
    const loader = document.createElement('dialog');
    loader.id = 'kayanLoading';
    loader.setAttribute('aria-labelledby', 'kayanLoadTitle');
    loader.innerHTML = `
        <div class="load-emblem" aria-hidden="true"><img src="/favicon.svg" alt=""></div>
        <strong id="kayanLoadTitle" role="status"></strong>
        <div class="load-track" aria-hidden="true"></div>`;
    document.body.append(loader);
    loader.addEventListener('cancel', event => event.preventDefault());
    window.addEventListener('keydown', event => {
        if (loader.open) {
            event.stopImmediatePropagation();
            if (event.key === 'Escape' || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's')) {
                event.preventDefault();
            }
        }
    }, true);

    const labels = {
        '/api/state': 'جارٍ تحميل قوة المواقع والمعدات',
        '/api/works': 'جارٍ تحميل جدول الأعمال',
        '/api/fleet': 'جارٍ تحميل بيانات السيارات',
        '/api/history': 'جارٍ تحميل سجل التعديلات',
        '/api/auth/me': 'جارٍ تجهيز مساحة العمل',
        '/api/auth/login': 'جارٍ تسجيل الدخول',
        '/api/auth/logout': 'جارٍ تسجيل الخروج'
    };
    const active = new Map();
    const title = loader.querySelector('strong');
    let closing;
    function updateLoader() {
        cancelAnimationFrame(closing);
        if (active.size) {
            const messages = [...active.values()];
            title.textContent = messages.reverse().find(m => m !== labels['/api/auth/me']) || messages[0];
            if (!loader.open) loader.showModal();
            return;
        }
        // Let JSON callbacks and synchronous rendering finish before unlocking.
        closing = requestAnimationFrame(() => {
            if (!active.size) loader.close();
        });
    }

    async function loading(message, action) {
        const key = Symbol();
        active.set(key, message);
        updateLoader();
        try {
            return await action();
        } finally {
            active.delete(key);
            updateLoader();
        }
    }

    const origFetch = window.fetch.bind(window);
    window.fetch = (input, options = {}) => {
        const url = new URL(input.url || input, location.href);
        const path = url.pathname;
        if (url.origin !== location.origin || !path.startsWith('/api/')) return origFetch(input, options);
        const method = (options.method || input.method || 'GET').toUpperCase();
        const message = path.includes('/export') || path === '/api/pdf' ? 'جارٍ تجهيز التقرير'
            : method !== 'GET' && !path.startsWith('/api/auth/') ? 'جارٍ تنفيذ العملية'
            : labels[path] || 'جارٍ تحميل البيانات';
        return loading(message, async () => {
            const signal = options.signal || input.signal || AbortSignal.timeout(90000);
            const response = await origFetch(input, {...options, signal});
            if (response.status === 503 && authState.authenticated) {
                const failure = await response.clone().json().catch(() => ({}));
                if (failure.maintenance) blockForMaintenance(failure.error);
            }
            if (response.status === 403 && authState.authenticated) void checkSession();
            if (response.status === 401 && authState.require_auth) {
                document.body.classList.add('auth-pending');
                location.replace('/login' + location.hash);
            }
            // Headers can arrive well before the body. Track consumption without copying it.
            for (const name of ['json', 'text', 'blob', 'arrayBuffer']) {
                const read = response[name].bind(response);
                response[name] = () => loading(message, read);
            }
            return response;
        });
    };

    function canMaintain() {
        return authState.user?.can_manage_maintenance === true;
    }

    function hasPerm(perm) {
        if (perm === 'maintenance:manage') return canMaintain();
        const u = authState.user;
        if (!u) return !authState.require_auth;
        const p = u.permissions || [];
        return p.includes('*') || p.includes(perm);
    }

    function renderBanners() {
        const main = document.querySelector('main');
        if (!main) return;
        let banner = document.getElementById('kayanSystemBanner');
        const ss = authState.system_settings || {};
        const isAdmin = authState.user?.role_id === 'admin';
        const parts = [];
        if (canMaintain() && ss.maintenance_mode) {
            parts.push('<div class="system-banner warning"><strong>وضع الصيانة مفعّل</strong> الدخول متاح فقط لمن لديهم صلاحية إدارة الصيانة.</div>');
        }
        if (isAdmin && ss.read_only_mode) {
            parts.push('<div class="system-banner info"><strong>وضع القراءة فقط مفعّل:</strong> التعديلات متوقفة لغير المديرين.</div>');
        }
        if (ss.system_notice) {
            parts.push(`<div class="system-banner notice-banner">${esc(ss.system_notice)}</div>`);
        }
        if (!parts.length) {
            if (banner) banner.remove();
            return;
        }
        if (!banner) {
            banner = document.createElement('div');
            banner.id = 'kayanSystemBanner';
            main.prepend(banner);
        }
        banner.innerHTML = parts.join('');
    }

    function applyPermissionsToUI() {
        const navUsers = document.getElementById('navUsers');
        if (navUsers) navUsers.hidden = !hasPerm('users:manage');

        const ss = authState.system_settings || {};
        const hiddenPages = new Set(ss.hidden_pages || []);
        const isAdmin = authState.user?.role_id === 'admin';

        if (!authState.require_auth && !authState.user) {
            renderBanners();
            return;
        }

        const toggle = (id, allowed) => {
            const el = document.getElementById(id);
            if (el) el.hidden = !allowed;
        };

        toggle('navWork', hasPerm('sites:read') && !hiddenPages.has('sites'));
        toggle('navWorks', hasPerm('works:read') && !hiddenPages.has('works'));
        toggle('navFleet', hasPerm('fleet:read') && !hiddenPages.has('fleet'));
        toggle('navSiteReports', hasPerm('reports:create') && !hiddenPages.has('site_reports'));
        toggle('navHistory', hasPerm('history:read') && !hiddenPages.has('history'));
        toggle('navManage', hasPerm('sites:manage') && !hiddenPages.has('sites'));
        toggle('navImport', hasPerm('sites:manage') && !hiddenPages.has('sites'));
        toggle('backup', hasPerm('backup:manage'));
        toggle('restore', hasPerm('backup:manage'));
        toggle('addRow', hasPerm('sites:manage'));

        const canExport = (ss.allow_exports !== false || isAdmin) && hasPerm('sites:export');
        toggle('siteExport', canExport);
        toggle('rangeExport', canExport);
        toggle('contractorExport', canExport);
        toggle('excel', canExport);
        toggle('pdf', canExport);
        const editWorks = hasPerm('works:write') && (!ss.read_only_mode || isAdmin);
        for (const id of ['workAdd','workImport','workOptions','workColumns','workSaveView','workDeleteView','workKeepOrder']) {
            toggle(id, editWorks);
        }
        document.getElementById('worksPanel').classList.toggle('view-only', !editWorks);
        toggle('workPrint', hasPerm('works:export') && (ss.allow_exports !== false || isAdmin));

        renderBanners();
    }

    function blockForMaintenance(message) {
        document.body.classList.add('auth-pending');
        document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close());
        document.getElementById('mobileBar').hidden = true;
        document.getElementById('accessNotice')?.setAttribute('hidden', '');
        showMaintenanceOverlay(message);
    }

    function maintenanceFields(settings) {
        if (!canMaintain()) return '';
        return `<div class="field full">
            <label class="checkline"><input type="checkbox" name="maintenance_mode" ${settings.maintenance_mode ? 'checked' : ''}> <b>إيقاف النظام مؤقتًا للصيانة</b></label>
            <p class="hint">أثناء الصيانة لن يتمكن من الدخول إلا من لديه صلاحية إدارة الصيانة، حتى لو كان مديرًا.</p>
        </div>
        <div class="field full"><label>رسالة الصيانة للمستخدمين</label>
            <textarea name="maintenance_message" maxlength="500" rows="2">${esc(settings.maintenance_message)}</textarea>
        </div>`;
    }

    function openMaintenance() {
        if (!canMaintain()) return;
        window.modal('إدارة وضع الصيانة', `<form id="maintenanceForm">
            ${maintenanceFields(authState.system_settings)}
            <div class="form-error" role="alert"></div>
            <button class="button primary" type="submit">حفظ</button></form>`);
        const form = document.getElementById('maintenanceForm');
        form.onsubmit = async event => {
            event.preventDefault();
            const mode = form.elements.maintenance_mode.checked;
            if (mode && !authState.system_settings.maintenance_mode && !confirm('إيقاف النظام لكل من لا يملك صلاحية إدارة الصيانة؟')) return;
            try {
                const response = await fetch('/api/auth/maintenance', {
                    method:'POST', headers:{'Content-Type':'application/json','X-Kayan-Token':authState.user.csrf_token},
                    body:JSON.stringify({maintenance_mode:mode,maintenance_message:form.elements.maintenance_message.value})
                });
                const result = await response.json();
                if (!response.ok) throw Error(result.error);
                location.reload();
            } catch (error) { form.querySelector('.form-error').textContent = error.message; }
        };
    }

    function showMaintenanceOverlay(message) {
        if (document.getElementById('authOverlay')) return;
        const overlay = document.createElement('div');
        overlay.id = 'authOverlay';
        overlay.className = 'auth-overlay';
        overlay.innerHTML = `
            <div class="auth-card">
                <div class="auth-card-brand">
                    <img src="/assets/logo_white.svg" alt="كيان" class="auth-card-logo">
                    <p>نظام إدارة قوة المواقع والمعدات</p>
                </div>
                <div class="auth-card-body" style="text-align:center">
                    <h2>النظام متوقف حاليًا</h2>
                    <p style="line-height:1.8;color:var(--text-secondary)">${esc(message)}</p>
                    <button type="button" class="button secondary" id="maintLogoutBtn">تسجيل الخروج / الدخول بحساب مصرح له</button>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);
        document.getElementById('maintLogoutBtn').onclick = async () => {
            await fetch('/api/auth/logout', { method: 'POST' });
            sessionStorage.removeItem('previewReportData');
            location.replace('/login');
        };
    }

    function renderUserBar() {
        const bottom = document.querySelector('.sidebar-bottom');
        if (!bottom) return;
        let box = document.getElementById('authUserBox');
        if (!authState.user) {
            if (box) box.remove();
            return;
        }
        if (!box) {
            box = document.createElement('div');
            box.id = 'authUserBox';
            box.className = 'auth-user-box';
            bottom.prepend(box);
        }
        box.innerHTML = `
            <div class="auth-user-meta">
                <strong>${esc(authState.user.display_name)}</strong>
                <small>${esc(authState.user.role_label)}</small>
            </div>
            <button type="button" class="button secondary auth-logout-btn" id="authLogoutBtn">خروج</button>
        `;
        document.getElementById('authLogoutBtn').onclick = async () => {
            await fetch('/api/auth/logout', { method: 'POST' });
            sessionStorage.removeItem('previewReportData');
            location.replace('/login');
        };
    }

    async function loadUsersModal() {
        const res = await fetch('/api/auth/users');
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'تعذر تحميل المستخدمين');
        usersCache = data;
        const usersHtml = data.users.map((u) => `
            <div class="history-item auth-list-row">
                <div>
                    <strong>${esc(u.display_name)}</strong>
                    <span class="muted">(${esc(u.username)})</span>
                    <span class="fleet-badge ${u.active ? '' : 'expired'}">${u.active ? 'نشط' : 'معطل'}</span>
                    <span class="archived">${esc(u.role_label)} · مستوى ${u.role_level}</span>
                </div>
                <button type="button" class="button secondary" data-edit-user="${esc(u.id)}" ${u.protected_account ? 'disabled title="حساب محمي"' : ''}>تعديل</button>
            </div>
        `).join('');
        const rolesHtml = data.roles.map((r) => `
            <div class="history-item auth-list-row">
                <div>
                    <strong>${esc(r.label)}</strong>
                    <span class="muted">(${esc(r.id)} · مستوى ${r.level})</span>
                </div>
                <button type="button" class="button secondary" data-edit-role="${esc(r.id)}">تعديل الصلاحيات</button>
            </div>
        `).join('');

        window.modal('إدارة المستخدمين وإعدادات النظام', `
            <div class="manage-buttons">
                <button type="button" class="button primary" id="authNewUserBtn">＋ مستخدم جديد</button>
                <button type="button" class="button secondary" id="authNewRoleBtn">＋ مستوى صلاحية جديد</button>
                <button type="button" class="button secondary-dark" id="authSettingsBtn">⚙ إعدادات والتحكم في النظام</button>
            </div>
            <h3>المستخدمون (${data.users.length})</h3>
            <div>${usersHtml}</div>
            <h3>مستويات الصلاحيات (${data.roles.length})</h3>
            <div>${rolesHtml}</div>
        `);

        const body = document.getElementById('modalBody');
        document.getElementById('authNewUserBtn').onclick = () => openUserForm();
        document.getElementById('authNewRoleBtn').onclick = () => openRoleForm();
        document.getElementById('authSettingsBtn').onclick = () => openSettingsForm();
        body.querySelectorAll('[data-edit-user]').forEach((btn) => {
            btn.onclick = () => openUserForm(usersCache.users.find((x) => x.id === btn.dataset.editUser));
        });
        body.querySelectorAll('[data-edit-role]').forEach((btn) => {
            btn.onclick = () => openRoleForm(usersCache.roles.find((x) => x.id === btn.dataset.editRole));
        });
    }

    async function openSettingsForm() {
        const res = await fetch('/api/auth/settings');
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'تعذر تحميل الإعدادات');
        const s = data.settings;
        const pages = Object.entries(data.pages_catalog);
        const nonAdminRoles = data.roles.filter((r) => r.id !== 'admin');
        const nonAdminUsers = data.users.filter((u) => u.role_id !== 'admin');

        const roleRows = nonAdminRoles.map((r) => {
            const hiddenSet = new Set(s.hidden_pages_by_role?.[r.id] || []);
            return `
                <div class="auth-perm-row" style="flex-direction:column;align-items:stretch;gap:6px">
                    <strong>${esc(r.label)} (${esc(r.id)})</strong>
                    <div style="display:flex;flex-wrap:wrap;gap:12px">
                        ${pages.map(([pk, pl]) => `<label class="checkline"><input type="checkbox" name="hide_role_${esc(r.id)}_${esc(pk)}" ${hiddenSet.has(pk) ? 'checked' : ''}> إخفاء ${esc(pl)}</label>`).join('')}
                    </div>
                </div>
            `;
        }).join('');

        const userRows = nonAdminUsers.length ? nonAdminUsers.map((u) => {
            const hiddenSet = new Set(s.hidden_pages_by_user?.[u.id] || []);
            return `
                <div class="auth-perm-row" style="flex-direction:column;align-items:stretch;gap:6px">
                    <strong>${esc(u.display_name)} (${esc(u.username)})</strong>
                    <div style="display:flex;flex-wrap:wrap;gap:12px">
                        ${pages.map(([pk, pl]) => `<label class="checkline"><input type="checkbox" name="hide_user_${esc(u.id)}_${esc(pk)}" ${hiddenSet.has(pk) ? 'checked' : ''}> إخفاء ${esc(pl)}</label>`).join('')}
                    </div>
                </div>
            `;
        }).join('') : '<p class="hint">لا يوجد مستخدمون غير المديرين بعد.</p>';

        window.modal('إعدادات والتحكم في النظام', `
            <form id="authSettingsForm">
                <div class="form-grid">
                    ${maintenanceFields(s)}
                    <div class="field full">
                        <label class="checkline"><input type="checkbox" name="read_only_mode" ${s.read_only_mode ? 'checked' : ''}> تفعيل وضع القراءة فقط لغير المديرين (منع الحفظ والتعديل)</label>
                    </div>
                    <div class="field">
                        <label class="checkline"><input type="checkbox" name="allow_exports" ${s.allow_exports ? 'checked' : ''}> السماح بالتصدير (Excel / PDF)</label>
                    </div>
                    <div class="field">
                        <label class="checkline"><input type="checkbox" name="allow_site_reports" ${s.allow_site_reports ? 'checked' : ''}> تفعيل شاشة تقرير أعمال موقع</label>
                    </div>
                    <div class="field full">
                        <label>إشعار / تنبيه عام أعلى النظام (اختياري)</label>
                        <input name="system_notice" value="${esc(s.system_notice || '')}" placeholder="مثال: يرجى مراجعة أعداد اليوم قبل الساعة 5 مساءً">
                    </div>
                    <div class="field full">
                        <label>الرسالة التي تظهر عند إخفاء صفحة</label>
                        <input name="hidden_page_message" value="${esc(s.hidden_page_message)}">
                    </div>
                </div>
                <details class="auth-perm-details" open>
                    <summary>إخفاء صفحات لمجموعة / مستوى مستخدمين</summary>
                    <div class="auth-perm-grid">${roleRows}</div>
                </details>
                <details class="auth-perm-details">
                    <summary>إخفاء صفحات لمستخدم محدد</summary>
                    <div class="auth-perm-grid">${userRows}</div>
                </details>
                <div class="form-error" id="authSettingsError" role="alert"></div>
                <div class="form-actions">
                    <button type="button" class="button secondary" id="authSettingsBack">رجوع</button>
                    <button type="submit" class="button primary">حفظ الإعدادات</button>
                </div>
            </form>
        `);

        const form = document.getElementById('authSettingsForm');
        document.getElementById('authSettingsBack').onclick = () => loadUsersModal();
        form.onsubmit = async (e) => {
            e.preventDefault();
            const fd = new FormData(form);
            const hiddenByRole = {};
            for (const r of nonAdminRoles) {
                const list = pages.filter(([pk]) => fd.get(`hide_role_${r.id}_${pk}`)).map(([pk]) => pk);
                if (list.length) hiddenByRole[r.id] = list;
            }
            const hiddenByUser = {};
            for (const u of nonAdminUsers) {
                const list = pages.filter(([pk]) => fd.get(`hide_user_${u.id}_${pk}`)).map(([pk]) => pk);
                if (list.length) hiddenByUser[u.id] = list;
            }
            if (fd.has('maintenance_mode') && !s.maintenance_mode && !confirm('إيقاف النظام لكل من لا يملك صلاحية إدارة الصيانة؟')) return;
            try {
                const r = await fetch('/api/auth/settings', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-Kayan-Token': data.token || authState.user?.csrf_token || '',
                    },
                    body: JSON.stringify({
                        ...(canMaintain() && {
                            maintenance_mode: fd.has('maintenance_mode'),
                            maintenance_message: fd.get('maintenance_message'),
                        }),
                        read_only_mode: !!fd.get('read_only_mode'),
                        allow_exports: !!fd.get('allow_exports'),
                        allow_site_reports: !!fd.get('allow_site_reports'),
                        system_notice: fd.get('system_notice'),
                        hidden_page_message: fd.get('hidden_page_message'),
                        hidden_pages_by_role: hiddenByRole,
                        hidden_pages_by_user: hiddenByUser,
                    }),
                });
                const out = await r.json();
                if (!r.ok) throw new Error(out.error || 'تعذر حفظ الإعدادات');
                authState.system_settings = { ...authState.system_settings, ...out.settings };
                renderBanners();
                window.closeModal?.();
                if (window.toast) window.toast('تم حفظ إعدادات النظام وتطبيقها فورًا');
            } catch (ex) {
                document.getElementById('authSettingsError').textContent = ex.message;
            }
        };
    }

    function openUserForm(u = null) {
        const roles = usersCache.roles.map((r) => `<option value="${esc(r.id)}">${esc(r.label)} (مستوى ${r.level})</option>`).join('');
        const catalog = Object.entries(usersCache.permissions_catalog);
        const extraSet = new Set(u?.extra_permissions || []);
        const deniedSet = new Set(u?.denied_permissions || []);
        const onlySelected = deniedSet.has('*');
        const permRows = catalog.map(([key, label]) => `
            <label class="auth-perm-row">
                <input type="checkbox" name="grant_${esc(key)}">
                <span>${esc(label)}</span>
                <small class="hint"></small>
            </label>
        `).join('');

        window.modal(u ? 'تعديل مستخدم' : 'إضافة مستخدم جديد', `
            <form id="authUserForm">
                <div class="form-grid">
                    <div class="field"><label>اسم المستخدم</label><input name="username" required maxlength="80" value="${esc(u?.username || '')}"></div>
                    <div class="field"><label>الاسم المعروض</label><input name="display_name" required maxlength="120" value="${esc(u?.display_name || '')}"></div>
                    <div class="field"><label>كلمة المرور ${u ? '(اتركها فارغة للإبقاء عليها)' : ''}</label><input name="password" type="password" ${u ? '' : 'required'} minlength="4"></div>
                    <div class="field"><label>مستوى الصلاحية</label><select name="role_id" required>${roles}</select></div>
                    <div class="field full"><label class="checkline"><input type="checkbox" name="active" ${u ? (u.active ? 'checked' : '') : 'checked'}> الحساب نشط</label></div>
                </div>
                ${canMaintain() ? `<div class="notice">
                    <label class="checkline"><input type="checkbox" name="can_manage_maintenance"
                        ${u?.can_manage_maintenance ? 'checked' : ''} ${u?.id === authState.user.id ? 'disabled' : ''}>
                        <b>إدارة وضع الصيانة والدخول أثناء الإيقاف</b></label>
                    <p>صلاحية مستقلة عن الدور. تمنح صاحبها حق إيقاف النظام وإعادة تشغيله.</p>
                </div>` : ''}
                <details class="auth-perm-details">
                    <summary>الصلاحيات الفعلية للمستخدم</summary>
                    <div class="permission-mode">
                        <label class="checkline"><input type="checkbox" name="only_selected" ${onlySelected ? 'checked' : ''}> السماح بالمحدد فقط</label>
                        <p class="hint" id="permissionHelp"></p>
                        <button type="button" class="button secondary" id="onlyWorks">عرض جدول الأعمال فقط</button>
                    </div>
                    <div class="auth-perm-grid">${permRows}</div>
                </details>
                <p id="pageAccess" role="status"></p>
                <div class="form-error" id="authUserError" role="alert"></div>
                <div class="form-actions">
                    <button type="button" class="button secondary" id="authUserBack">رجوع</button>
                    <button type="submit" class="button primary">حفظ المستخدم</button>
                </div>
            </form>
        `);
        const form = document.getElementById('authUserForm');
        if (u) form.elements.role_id.value = u.role_id;
        else if (usersCache.roles.some(r => r.id === 'viewer')) form.elements.role_id.value = 'viewer';
        const only = form.elements.only_selected;
        const field = key => form.elements['grant_' + key];
        const sections = ['sites', 'works', 'fleet'];
        const pages = {'sites:read':'قوة المواقع', 'works:read':'جدول الأعمال والمتابعة',
            'fleet:read':'السيارات', 'reports:create':'تقارير المواقع',
            'history:read':'السجل', 'users:manage':'إدارة المستخدمين'};
        const inherited = key => {
            const role = usersCache.roles.find(r => r.id === form.elements.role_id.value);
            return role?.permissions.some(p => p === '*' || p === key) || false;
        };
        const linked = key => (inherited(key) || extraSet.has(key)) && !deniedSet.has(key);
        function preview(){
            const visible = Object.keys(pages).filter(key => field(key).checked).map(key => pages[key]);
            form.querySelector('#pageAccess').textContent = 'الصفحات المسموح بها قبل قيود النظام: ' + (visible.join('، ') || 'لا توجد');
            form.querySelector('#permissionHelp').textContent = only.checked
                ? 'لن يرث المستخدم أي صلاحيات من الدور. اختر ما تريد السماح به فقط.'
                : 'العلامات تشمل صلاحيات الدور. أزل العلامة لمنع الصلاحية أو فعّل السماح بالمحدد فقط لتجاهل الدور.';
            for (const [key] of catalog) {
                const box = field(key);
                box.closest('label').querySelector('small').textContent = only.checked ? '' :
                    inherited(key) ? (box.checked ? 'من الدور' : 'ممنوع') : (box.checked ? 'منح إضافي' : '');
            }
        }
        function resetGrants(){
            for (const [key] of catalog) field(key).checked = only.checked ? extraSet.has(key) : linked(key);
            for (const section of sections) {
                if (!field(section+':read').checked) {
                    for (const [key] of catalog) if (key.startsWith(section+':')) field(key).checked=false;
                }
            }
            preview();
        }
        form.querySelector('.auth-perm-grid').onchange = event => {
            const key = event.target.name.slice(6);
            const section = key.split(':')[0];
            if (sections.includes(section)) {
                if (event.target.checked) field(section+':read').checked=true;
                else if (key.endsWith(':read')) {
                    for (const [k] of catalog) if (k.startsWith(section+':')) field(k).checked=false;
                }
            }
            preview();
        };
        only.onchange = resetGrants;
        form.elements.role_id.onchange = () => { if (!only.checked) resetGrants(); };
        document.getElementById('onlyWorks').onclick = () => {
            only.checked = true;
            const maintenance = form.elements.can_manage_maintenance;
            if (maintenance && !maintenance.disabled) maintenance.checked = false;
            for (const [key] of catalog) field(key).checked = key === 'works:read';
            preview();
        };
        resetGrants();
        document.getElementById('authUserBack').onclick = () => loadUsersModal();
        form.onsubmit = async (e) => {
            e.preventDefault();
            const fd = new FormData(form);
            const extra = [];
            const denied = [];
            for (const [k] of catalog) {
                const selected = field(k).checked;
                if (only.checked) {
                    if (selected) extra.push(k);
                } else if (selected === linked(k)) {
                    if (extraSet.has(k)) extra.push(k);
                    if (deniedSet.has(k)) denied.push(k);
                } else if (selected && !inherited(k)) extra.push(k);
                else if (!selected && inherited(k)) denied.push(k);
            }
            try {
                const r = await fetch('/api/auth/users', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-Kayan-Token': usersCache.token || authState.user?.csrf_token || '',
                    },
                    body: JSON.stringify({
                        id: u?.id || '',
                        username: fd.get('username'),
                        display_name: fd.get('display_name'),
                        password: fd.get('password'),
                        role_id: fd.get('role_id'),
                        active: !!fd.get('active'),
                        ...(canMaintain() && {can_manage_maintenance:form.elements.can_manage_maintenance.checked}),
                        only_selected: only.checked,
                        extra_permissions: extra,
                        denied_permissions: denied,
                    }),
                });
                const res = await r.json();
                if (!r.ok) throw new Error(res.error);
                await checkSession();
                await loadUsersModal();
                if (window.toast) window.toast('تم حفظ بيانات المستخدم');
            } catch (ex) {
                document.getElementById('authUserError').textContent = ex.message;
            }
        };
    }

    function openRoleForm(role = null) {
        const catalog = Object.entries(usersCache.permissions_catalog);
        const permSet = new Set(role?.permissions || []);
        const isWildcard = permSet.has('*');
        const permChecks = catalog.map(([k, label]) => `
            <label class="checkline"><input type="checkbox" name="perm_${esc(k)}" ${(isWildcard || permSet.has(k)) ? 'checked' : ''}> ${esc(label)}</label>
        `).join('');

        window.modal(role ? 'تعديل مستوى الصلاحية' : 'إضافة مستوى صلاحية جديد', `
            <form id="authRoleForm">
                <div class="form-grid">
                    <div class="field"><label>المعرّف بالإنجليزية</label><input name="id" required value="${esc(role?.id || '')}" ${role ? 'readonly' : ''} placeholder="supervisor"></div>
                    <div class="field"><label>اسم المستوى</label><input name="label" required value="${esc(role?.label || '')}" placeholder="مشرف موقع"></div>
                    <div class="field"><label>الترتيب / المستوى الرقمي</label><input name="level" type="number" required value="${esc(role?.level ?? 50)}"></div>
                    <div class="field full"><label class="checkline"><input type="checkbox" name="perm_all" ${isWildcard ? 'checked' : ''}> صلاحية كاملة (*)</label></div>
                    <div class="field full auth-perm-grid">${permChecks}</div>
                </div>
                <div class="form-error" id="authRoleError" role="alert"></div>
                <div class="form-actions">
                    <button type="button" class="button secondary" id="authRoleBack">رجوع</button>
                    <button type="submit" class="button primary">حفظ المستوى</button>
                </div>
            </form>
        `);
        const form = document.getElementById('authRoleForm');
        document.getElementById('authRoleBack').onclick = () => loadUsersModal();
        form.onsubmit = async (e) => {
            e.preventDefault();
            const fd = new FormData(form);
            const perms = fd.get('perm_all')
                ? ['*']
                : catalog.map(([k]) => k).filter((k) => fd.get('perm_' + k));
            try {
                const r = await fetch('/api/auth/roles', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-Kayan-Token': usersCache.token || authState.user?.csrf_token || '',
                    },
                    body: JSON.stringify({
                        id: fd.get('id'),
                        label: fd.get('label'),
                        level: Number(fd.get('level')),
                        permissions: perms,
                    }),
                });
                const res = await r.json();
                if (!r.ok) throw new Error(res.error);
                await checkSession();
                await loadUsersModal();
                if (window.toast) window.toast('تم حفظ مستوى الصلاحية');
            } catch (ex) {
                document.getElementById('authRoleError').textContent = ex.message;
            }
        };
    }

    // Refresh the navigation only when the server's effective permissions change.
    let checking = false;
    function accessKey(session) {
        const user = session.user;
        const settings = session.system_settings || {};
        return JSON.stringify([user?.can_manage_maintenance, user?.id, user?.role_id, user?.csrf_token,
            [...(user?.permissions || [])].sort(), [...(settings.hidden_pages || [])].sort(),
            settings.maintenance_mode, settings.read_only_mode, settings.allow_exports]);
    }
    async function checkSession() {
        if (checking || !authState.require_auth || !authState.authenticated || document.hidden) return;
        checking = true;
        try {
            const response = await origFetch('/api/auth/me', {cache:'no-store', signal:AbortSignal.timeout(12000)});
            if (response.status === 503) {
                const failure = await response.json();
                if (failure.maintenance) blockForMaintenance(failure.error);
                return;
            }
            if (!response.ok) return;
            const latest = await response.json();
            if (document.getElementById('authOverlay')) return location.reload();
            if (!latest.authenticated) {
                location.replace('/login' + location.hash);
            } else if (accessKey(latest) !== accessKey(authState)) {
                location.reload();
            }
        } catch {
            // A network outage must not log the user out or discard local edits.
        } finally {
            checking = false;
        }
    }

    function setupMobileMenu() {
        const sidebar = document.querySelector('.sidebar');
        const menu = document.getElementById('mobileMenu');
        const bar = document.getElementById('mobileBar');
        const open = document.getElementById('openMenu');
        const compact = matchMedia('(max-width: 960px)');
        function syncLayout() {
            if (menu.open) menu.close();
            bar.hidden = !compact.matches;
            if (compact.matches) menu.append(sidebar);
            else menu.after(sidebar);
        }
        open.onclick = () => {
            menu.showModal();
            open.setAttribute('aria-expanded', 'true');
        };
        menu.onclose = () => open.setAttribute('aria-expanded', 'false');
        menu.onclick = event => { if (event.target === menu) menu.close(); };
        sidebar.addEventListener('click', event => {
            if (menu.open && event.target.closest('button')) menu.close();
        }, true);
        compact.addEventListener('change', syncLayout);
        syncLayout();
    }

    async function initAuth() {
        try {
            const session = document.getElementById('kayanSession');
            if (session) {
                authState = JSON.parse(session.textContent);
                session.remove();
            } else {
                const r = await fetch('/api/auth/me');
                if (!r.ok) throw new Error();
                authState = await r.json();
            }
            if (typeof authState.require_auth !== 'boolean') throw new Error();
        } catch (_) {
            const error = document.createElement('section');
            error.id = 'accessNotice';
            error.innerHTML = '<h2>تعذر التحقق من الجلسة</h2><button class="button primary">إعادة المحاولة</button>';
            error.querySelector('button').onclick = () => location.reload();
            document.body.append(error);
            return;
        }

        const navHistory = document.getElementById('navHistory');
        if (navHistory && !document.getElementById('navUsers')) {
            const btn = document.createElement('button');
            btn.className = 'nav';
            btn.id = 'navUsers';
            btn.hidden = true;
            btn.innerHTML = '<span class="nav-ico" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg></span><span>المستخدمون والإعدادات</span>';
            navHistory.after(btn);
            btn.onclick = () => loadUsersModal().catch((e) => window.toast && window.toast(e.message, true));
        }

        renderUserBar();
        const ss = authState.system_settings || {};
        if (authState.require_auth && !authState.authenticated) {
            location.replace('/login' + location.hash);
            return;
        }
        if (ss.maintenance_mode && !canMaintain()) {
            showMaintenanceOverlay(ss.maintenance_message);
            return;
        }
        if (canMaintain() && (!hasPerm('users:manage') || (ss.read_only_mode && authState.user.role_id !== 'admin'))) {
            const maintenance = document.createElement('button');
            maintenance.className = 'nav';
            maintenance.textContent = 'إدارة وضع الصيانة';
            maintenance.onclick = openMaintenance;
            navHistory.after(maintenance);
        }
        applyPermissionsToUI();
        setupMobileMenu();
        startNavigation();
        if (authState.require_auth) {
            window.addEventListener('focus', checkSession);
            document.addEventListener('visibilitychange', checkSession);
            setInterval(checkSession, 60000);
        }
        document.body.classList.remove('auth-pending');
    }

    window.addEventListener('pageshow', event => {
        if (event.persisted && authState.require_auth) location.reload();
    });
    window.KayanAuth = { hasPerm, getState: () => authState };
    document.addEventListener('DOMContentLoaded', initAuth);
})();
