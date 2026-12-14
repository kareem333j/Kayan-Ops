'use strict';
(() => {
    let authState = { authenticated: false, require_auth: false, user: null, system_settings: null };
    let usersCache = null;

    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));

    // --- Global Loading Indicator ---
    let activeRequests = 0;
    let pillTimer = null;
    const origFetch = window.fetch.bind(window);

    function ensureLoader() {
        let bar = document.getElementById('kayanLoadBar');
        let pill = document.getElementById('kayanLoadPill');
        if (!bar && document.body) {
            bar = document.createElement('div');
            bar.id = 'kayanLoadBar';
            bar.className = 'kayan-load-bar';
            bar.hidden = true;
            document.body.appendChild(bar);
        }
        if (!pill && document.body) {
            pill = document.createElement('div');
            pill.id = 'kayanLoadPill';
            pill.className = 'kayan-load-pill';
            pill.hidden = true;
            pill.innerHTML = '<span class="kayan-spinner" aria-hidden="true"></span><span>جارٍ تحميل البيانات…</span>';
            document.body.appendChild(pill);
        }
        return { bar, pill };
    }

    function updateLoader(delta) {
        activeRequests = Math.max(0, activeRequests + delta);
        const { bar, pill } = ensureLoader();
        if (!bar || !pill) return;
        if (activeRequests > 0) {
            bar.hidden = false;
            if (!pillTimer) {
                pillTimer = setTimeout(() => {
                    if (activeRequests > 0) pill.hidden = false;
                }, 150);
            }
        } else {
            bar.hidden = true;
            pill.hidden = true;
            clearTimeout(pillTimer);
            pillTimer = null;
        }
    }

    window.fetch = async function (...args) {
        const url = typeof args[0] === 'string' ? args[0] : (args[0]?.url || '');
        const track = url.includes('/api/');
        if (track) updateLoader(1);
        try {
            return await origFetch(...args);
        } finally {
            if (track) updateLoader(-1);
        }
    };

    function hasPerm(perm) {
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
        if (isAdmin && ss.maintenance_mode) {
            parts.push('<div class="system-banner warning"><strong>وضع إيقاف النظام مفعّل:</strong> النظام متوقف حاليًا عن باقي المستخدمين، وأنت تتصفحه بصفتك مدير النظام فقط.</div>');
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
        toggle('excel', canExport);
        toggle('pdf', canExport);

        // If default page ('sites') is hidden for this user, show hidden-page message or switch to first visible tab.
        if (hiddenPages.has('sites')) {
            const firstVisible = ['navWorks', 'navFleet', 'navSiteReports'].find((id) => {
                const btn = document.getElementById(id);
                return btn && !btn.hidden;
            });
            if (firstVisible) {
                setTimeout(() => document.getElementById(firstVisible)?.click(), 50);
            } else {
                showHiddenPageNotice(ss.hidden_page_message || 'هذه الصفحة غير متاحة لحسابك حاليًا.');
            }
        }
        renderBanners();
    }

    function showHiddenPageNotice(message) {
        const main = document.querySelector('main');
        if (!main) return;
        main.innerHTML = `<div class="workspace" style="margin:40px auto;max-width:560px;padding:32px;text-align:center"><h2>صفحة غير متاحة</h2><p class="hint" style="font-size:1rem">${esc(message)}</p></div>`;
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
                    <button type="button" class="button secondary" id="maintLogoutBtn">تسجيل الخروج / الدخول بحساب المدير</button>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);
        document.getElementById('maintLogoutBtn').onclick = async () => {
            await fetch('/api/auth/logout', { method: 'POST' });
            location.reload();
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
            location.reload();
        };
    }

    function showLoginOverlay() {
        if (document.getElementById('authOverlay')) return;
        const overlay = document.createElement('div');
        overlay.id = 'authOverlay';
        overlay.className = 'auth-overlay';
        overlay.innerHTML = `
            <form class="auth-card" id="authLoginForm">
                <div class="auth-card-brand">
                    <img src="/assets/logo_white.svg" alt="كيان" class="auth-card-logo">
                    <p>نظام إدارة قوة المواقع والمعدات</p>
                </div>
                <div class="auth-card-body">
                    <h2>تسجيل الدخول</h2>
                    <div class="field">
                        <label for="authUser">اسم المستخدم</label>
                        <input id="authUser" name="username" autocomplete="username" required autofocus>
                    </div>
                    <div class="field">
                        <label for="authPass">كلمة المرور</label>
                        <input id="authPass" name="password" type="password" autocomplete="current-password" required>
                    </div>
                    <div class="form-error" id="authLoginError" role="alert"></div>
                    <button type="submit" class="button primary auth-submit-btn" id="authLoginBtn">دخول إلى النظام</button>
                </div>
            </form>
        `;
        document.body.appendChild(overlay);
        document.getElementById('authLoginForm').onsubmit = async (e) => {
            e.preventDefault();
            const btn = document.getElementById('authLoginBtn');
            const err = document.getElementById('authLoginError');
            btn.disabled = true;
            err.textContent = '';
            try {
                const fd = new FormData(e.target);
                const r = await fetch('/api/auth/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        username: fd.get('username'),
                        password: fd.get('password'),
                    }),
                });
                const res = await r.json();
                if (!r.ok) throw new Error(res.error || 'تعذر تسجيل الدخول');
                location.reload();
            } catch (ex) {
                err.textContent = ex.message;
                btn.disabled = false;
            }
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
                <button type="button" class="button secondary" data-edit-user="${esc(u.id)}">تعديل</button>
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
                <div class="notice" style="margin-top:0">
                    <strong>حالة التشغيل العامة:</strong> أي قيود هنا لا تنطبق على حساب <b>مدير النظام (admin)</b> بحيث يمكنك دائمًا الدخول وإدارة النظام.
                </div>
                <div class="form-grid">
                    <div class="field full">
                        <label class="checkline"><input type="checkbox" name="maintenance_mode" ${s.maintenance_mode ? 'checked' : ''}> <b>إيقاف النظام عن جميع المستخدمين (وضع الصيانة)</b> — يسمح بدخول المدير فقط</label>
                    </div>
                    <div class="field full">
                        <label>رسالة إيقاف النظام للمستخدمين</label>
                        <textarea name="maintenance_message" rows="2">${esc(s.maintenance_message)}</textarea>
                    </div>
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
            try {
                const r = await fetch('/api/auth/settings', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-Kayan-Token': data.token || authState.user?.csrf_token || '',
                    },
                    body: JSON.stringify({
                        maintenance_mode: !!fd.get('maintenance_mode'),
                        maintenance_message: fd.get('maintenance_message'),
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
        const permRows = catalog.map(([k, label]) => `
            <div class="auth-perm-row">
                <span>${esc(label)}</span>
                <label class="checkline"><input type="checkbox" name="extra_${esc(k)}" ${extraSet.has(k) ? 'checked' : ''}> منح إضافي</label>
                <label class="checkline"><input type="checkbox" name="denied_${esc(k)}" ${deniedSet.has(k) ? 'checked' : ''}> منع</label>
            </div>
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
                <details class="auth-perm-details">
                    <summary>تخصيص صلاحيات إضافية أو مستثناة لهذا المستخدم</summary>
                    <div class="auth-perm-grid">${permRows}</div>
                </details>
                <div class="form-error" id="authUserError" role="alert"></div>
                <div class="form-actions">
                    <button type="button" class="button secondary" id="authUserBack">رجوع</button>
                    <button type="submit" class="button primary">حفظ المستخدم</button>
                </div>
            </form>
        `);
        const form = document.getElementById('authUserForm');
        if (u) form.elements.role_id.value = u.role_id;
        document.getElementById('authUserBack').onclick = () => loadUsersModal();
        form.onsubmit = async (e) => {
            e.preventDefault();
            const fd = new FormData(form);
            const extra = [];
            const denied = [];
            for (const [k] of catalog) {
                if (fd.get('extra_' + k)) extra.push(k);
                if (fd.get('denied_' + k)) denied.push(k);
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
                        extra_permissions: extra,
                        denied_permissions: denied,
                    }),
                });
                const res = await r.json();
                if (!r.ok) throw new Error(res.error);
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
                await loadUsersModal();
                if (window.toast) window.toast('تم حفظ مستوى الصلاحية');
            } catch (ex) {
                document.getElementById('authRoleError').textContent = ex.message;
            }
        };
    }

    async function initAuth() {
        ensureLoader();
        try {
            const r = await fetch('/api/auth/me');
            if (r.ok) authState = await r.json();
        } catch (_) {}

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
            showLoginOverlay();
            return;
        }
        if (ss.maintenance_mode && authState.user && authState.user.role_id !== 'admin') {
            showMaintenanceOverlay(ss.maintenance_message);
            return;
        }
        applyPermissionsToUI();
    }

    window.KayanAuth = { hasPerm, getState: () => authState };
    document.addEventListener('DOMContentLoaded', initAuth);
})();
