'use strict';
(() => {
    const navWork = document.getElementById('navWork');
    const navSiteReports = document.getElementById('navSiteReports');
    const mainSection = document.querySelector('main');
    const siteReportsPanel = document.getElementById('siteReportsPanel');
    const siteSelect = document.getElementById('reportSiteName');
    
    let reportToken;
    // Switch to Site Reports Tab
    navSiteReports.onclick = async () => {
        document.querySelectorAll('.sidebar .nav').forEach(n => n.classList.remove('active'));
        navSiteReports.classList.add('active');
        document.body.classList.remove('fleet-mode');
        document.body.classList.add('site-reports-mode');
        
        siteReportsPanel.hidden = false;
        
        // Setup default date
        if (!document.getElementById('reportDate').value) {
            const today = new Date();
            const dateStr = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
            document.getElementById('reportDate').value = dateStr;
        }

        try {
            const source = state || (window.KayanAuth.getState().require_auth
                ? await api('/api/report-sites') : (await openSites(), state));
            reportToken = source.token;
            siteSelect.replaceChildren(new Option('اختر الموقع...', ''));
            for (const site of source.sites) siteSelect.add(new Option(site.name, site.name));
        } catch (error) {
            toast(error.message, true);
        }
    };

    // Override navWork to go back to main screen
    const originalNavWorkClick = navWork.onclick;
    navWork.onclick = (e) => {
        document.querySelectorAll('.sidebar .nav').forEach(n => n.classList.remove('active'));
        navWork.classList.add('active');
        document.body.classList.remove('fleet-mode');
        document.body.classList.remove('site-reports-mode');
        
        siteReportsPanel.hidden = true;
        if (originalNavWorkClick) originalNavWorkClick(e);
    };

    // Global cleanup when clicking any other nav button
    document.querySelectorAll('.sidebar .nav').forEach(btn => {
        btn.addEventListener('click', () => {
            if (btn.id !== 'navSiteReports') {
                document.body.classList.remove('site-reports-mode');
                siteReportsPanel.hidden = true;
            }
        });
    });

    // Add image slots as needed, up to six; keep the upload order intact.
    const uploadGrid = document.getElementById('imageUploadGrid');
    const makeImageSlot = () => {
        const slot = document.createElement('label');
        slot.className = 'image-upload-slot';
        slot.innerHTML = '<input type="file" accept="image/*" class="report-img" hidden><div class="slot-content"><span>＋ أضف صورة</span></div>';
        return slot;
    };
    const wireImageSlot = (slot) => {
        const input = slot.querySelector('.report-img');
        input.onchange = (e) => {
            const file = e.target.files[0];
            const currentSlot = e.target.parentElement;
            
            if (file) {
                if (!file.type.startsWith('image/')) {
                    e.target.value = '';
                    window.toast ? window.toast('يرجى اختيار ملف صورة صالح', true) : alert('يرجى اختيار ملف صورة صالح');
                    return;
                }
                const reader = new FileReader();
                reader.onerror = () => {
                    e.target.value = '';
                    window.toast ? window.toast('تعذر قراءة الصورة المحددة', true) : alert('تعذر قراءة الصورة المحددة');
                };
                reader.onload = (event) => {
                    const img = new Image();
                    img.onload = () => {
                        // Resize image logic
                        const canvas = document.createElement('canvas');
                        const MAX_WIDTH = 1000;
                        const MAX_HEIGHT = 1000;
                        let width = img.width;
                        let height = img.height;

                        if (width > height) {
                            if (width > MAX_WIDTH) {
                                height *= MAX_WIDTH / width;
                                width = MAX_WIDTH;
                            }
                        } else {
                            if (height > MAX_HEIGHT) {
                                width *= MAX_HEIGHT / height;
                                height = MAX_HEIGHT;
                            }
                        }
                        
                        canvas.width = width;
                        canvas.height = height;
                        const ctx = canvas.getContext('2d');
                        ctx.drawImage(img, 0, 0, width, height);
                        
                        const base64Str = canvas.toDataURL('image/jpeg', 0.8);
                        
                        // Set preview background
                        currentSlot.style.backgroundImage = `url(${base64Str})`;
                        currentSlot.style.backgroundSize = 'cover';
                        currentSlot.style.backgroundPosition = 'center';
                        currentSlot.style.borderStyle = 'solid';
                        currentSlot.dataset.base64 = base64Str;
                        currentSlot.querySelector('.slot-content').style.opacity = '0';
                        const slots = [...uploadGrid.querySelectorAll('.image-upload-slot')];
                        if (slots.at(-1) === currentSlot && slots.length < 6) {
                            const next = makeImageSlot();
                            uploadGrid.appendChild(next);
                            wireImageSlot(next);
                        }
                    };
                    img.onerror = () => {
                        e.target.value = '';
                        window.toast ? window.toast('الصورة تالفة أو غير مدعومة', true) : alert('الصورة تالفة أو غير مدعومة');
                    };
                    img.src = event.target.result;
                };
                reader.readAsDataURL(file);
            } else {
                currentSlot.style.backgroundImage = '';
                currentSlot.dataset.base64 = '';
                currentSlot.style.borderStyle = 'dashed';
                currentSlot.querySelector('.slot-content').style.opacity = '1';
            }
        };
    };
    uploadGrid.querySelectorAll('.image-upload-slot').forEach(wireImageSlot);
    function getFormData() {
        const date = document.getElementById('reportDate').value;
        const site_name = document.getElementById('reportSiteName').value;
        const details = document.getElementById('reportDetails').value;
        const images = [];
        document.querySelectorAll('#imageUploadGrid .image-upload-slot').forEach(slot => {
            if (slot.dataset.base64) {
                images.push(slot.dataset.base64);
            }
        });
        return { date, site_name, details, images };
    }

    // Form submission for PDF
    const form = document.getElementById('siteReportForm');
    form.onsubmit = async (e) => {
        e.preventDefault();
        const btn = document.getElementById('generateReportBtn');
        btn.disabled = true;
        btn.textContent = 'جارٍ إنشاء التقرير...';
        
        try {
            const data = getFormData();
            
            const response = await fetch('/api/export/site-report', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Kayan-Token': reportToken || state?.token || ''
                },
                body: JSON.stringify(data)
            });

            if (!response.ok) {
                const result = await response.json().catch(() => ({error: 'فشل التصدير'}));
                throw new Error(result.error || 'تعذر الاتصال بالخادم');
            }

            if (response.headers.get('X-Kayan-Print-Fallback') === '1') {
                const html = await response.text();
                const win = window.open('', '_blank');
                if (win) {
                    win.document.open();
                    win.document.write(html);
                    win.document.close();
                    win.onload = () => win.print();
                } else {
                    const previewIframe = document.getElementById('previewIframe');
                    previewIframe.srcdoc = html;
                    document.getElementById('previewModal').showModal();
                }
                return;
            }

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.style.display = 'none';
            a.href = url;
            a.download = `تقرير-موقع-${data.site_name}-${data.date}.pdf`;
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(url);
            
            if (typeof window.toast === 'function') {
                window.toast('تم إصدار التقرير بنجاح');
            }
        } catch (error) {
            if (typeof window.toast === 'function') {
                window.toast(error.message, true);
            } else {
                alert(error.message);
            }
        } finally {
            btn.disabled = false;
            btn.textContent = 'إنشاء وطباعة PDF ↓';
        }
    };

    // Preview button
    const previewBtn = document.getElementById('previewReportBtn');
    if (previewBtn) {
        previewBtn.onclick = () => {
            if (!form.checkValidity()) {
                form.reportValidity();
                return;
            }
            const data = getFormData();
            sessionStorage.setItem('previewReportData', JSON.stringify(data));
            const iframe = document.getElementById('previewIframe');
            iframe.src = '/report-template.html?t=' + Date.now();
            document.getElementById('previewModal').showModal();
        };
    }
})();
