/**
 * CivicPulse - Community Problem Reporter API & UX Core Utilities
 */

const API_URL = (typeof window.CIVICPULSE_API_URL === 'string' && window.CIVICPULSE_API_URL.trim())
    ? window.CIVICPULSE_API_URL.replace(/\/+$/, '')
    : ((window.location.protocol === 'http:' || window.location.protocol === 'https:')
        ? `${window.location.origin}/api`
        : 'http://127.0.0.1:5000/api');

const UPLOADS_URL = API_URL.replace(/\/api$/, '') + '/uploads/';

// Safe i18n helper fallback
function _t(key, vars) {
    return (window.CivicI18n && window.CivicI18n.t) ? window.CivicI18n.t(key, vars) : key;
}

function _translateErr(msg) {
    return (window.CivicI18n && window.CivicI18n.translateBackendMessage)
        ? window.CivicI18n.translateBackendMessage(msg)
        : msg;
}

function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

// Auth helpers
function getToken() {
    return localStorage.getItem('token');
}

function getUser() {
    try {
        return JSON.parse(localStorage.getItem('user') || 'null');
    } catch {
        return null;
    }
}

// Safe JSON response parser — prevents cryptic `Unexpected token '<'` crashes
async function parseJsonSafe(response, url) {
    const rawText = await response.text();
    const contentType = (response.headers.get('content-type') || '').toLowerCase();

    if (!rawText) {
        return {};
    }

    if (contentType.includes('application/json') || /^[\s]*[\[{]/.test(rawText)) {
        try {
            return JSON.parse(rawText);
        } catch {
            throw new Error(`Invalid JSON received from server (${response.status}) at ${url}`);
        }
    }

    // Server returned HTML/text instead of JSON (e.g., 404/500/502 error page or wrong API origin)
    const snippet = rawText.replace(/\s+/g, ' ').trim().slice(0, 80);
    throw new Error(
        `Server returned non-JSON response (HTTP ${response.status}) from ${url}. ` +
        `Verify the backend API is running and deployed with the latest code. (${snippet})`
    );
}

// API Call Wrapper
async function apiCall(endpoint, options = {}) {
    const token = getToken();
    const headers = { ...(options.headers || {}) };
    const isAuthAttempt = endpoint === '/auth/login' || endpoint === '/auth/admin/login' || endpoint === '/auth/register';

    if (token && !isAuthAttempt) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    const fetchOptions = { ...options, headers };

    // Automatically set Content-Type to JSON if not FormData
    if (!(fetchOptions.body instanceof FormData)) {
        if (fetchOptions.body !== undefined) {
            headers['Content-Type'] = 'application/json';
            if (typeof fetchOptions.body !== 'string') {
                fetchOptions.body = JSON.stringify(fetchOptions.body);
            }
        }
    }

    const targetUrl = `${API_URL}${endpoint}`;

    try {
        const response = await fetch(targetUrl, fetchOptions);

        // Handle 401 Unauthorized on protected endpoints (session expired or invalid token)
        if (response.status === 401 && !isAuthAttempt) {
            const data = await parseJsonSafe(response, targetUrl).catch(() => ({}));
            logout();
            throw new Error(_translateErr(data.error || 'Session expired. Please sign in again.'));
        }

        const data = await parseJsonSafe(response, targetUrl);
        if (!response.ok) {
            const rawMsg = data.error || data.msg || `API request failed (HTTP ${response.status})`;
            throw new Error(_translateErr(rawMsg));
        }

        return data;
    } catch (err) {
        if (err.name === 'TypeError' && err.message.includes('fetch')) {
            throw new Error(_t('err.backend_offline'));
        }
        throw err;
    }
}

// Human-readable file size formatter
function formatFileSize(bytes) {
    const size = Number(bytes || 0);
    if (!Number.isFinite(size) || size <= 0) return '0 B';
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    if (size < 1024 * 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(2)} MB`;
    return `${(size / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

// Resolve backend-relative signed attachment URL safely
function resolveAttachmentUrl(relOrAbsUrl) {
    if (!relOrAbsUrl) return '';
    if (/^https?:\/\//i.test(relOrAbsUrl)) return relOrAbsUrl;
    const origin = API_URL.replace(/\/api$/, '');
    return `${origin}${relOrAbsUrl.startsWith('/') ? '' : '/'}${relOrAbsUrl}`;
}

// Multipart upload wrapper with real-time progress bar support (100 MB+)
function apiUpload(endpoint, formData, onProgress = null) {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        const targetUrl = `${API_URL}${endpoint}`;
        xhr.open('POST', targetUrl, true);
        xhr.timeout = 300000; // 5 minutes for large 100 MB uploads

        const token = getToken();
        if (token) {
            xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        }

        if (typeof onProgress === 'function' && xhr.upload) {
            xhr.upload.onprogress = (evt) => {
                if (evt.lengthComputable) {
                    const pct = Math.min(100, Math.round((evt.loaded / evt.total) * 100));
                    onProgress(pct, evt.loaded, evt.total);
                }
            };
        }

        xhr.onload = () => {
            const rawText = xhr.responseText || '';
            let data = {};
            try {
                data = rawText ? JSON.parse(rawText) : {};
            } catch {
                reject(new Error(`Server returned non-JSON response (HTTP ${xhr.status}).`));
                return;
            }

            if (xhr.status === 401) {
                logout();
                reject(new Error(_translateErr(data.error || data.message || 'Session expired. Please sign in again.')));
                return;
            }

            if (xhr.status < 200 || xhr.status >= 300) {
                reject(new Error(_translateErr(data.error || data.message || `Upload failed (HTTP ${xhr.status})`)));
                return;
            }

            resolve(data);
        };

        xhr.onerror = () => reject(new Error(_t('err.backend_offline')));
        xhr.ontimeout = () => reject(new Error('Upload timed out. Please check your connection and try again.'));
        xhr.send(formData);
    });
}

// Modern Toast Notification
function showAlert(message, type = 'success') {
    let container = document.getElementById('alert-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'alert-container';
        document.body.appendChild(container);
    }

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;

    let icon = '✓';
    if (type === 'error') icon = '✕';
    if (type === 'info') icon = 'ℹ';

    toast.innerHTML = `
        <span class="toast-icon">${icon}</span>
        <div class="toast-content">${escapeHtml(message)}</div>
    `;

    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        const isRtl = document.documentElement.getAttribute('dir') === 'rtl';
        toast.style.transform = isRtl ? 'translateX(-40px)' : 'translateX(40px)';
        setTimeout(() => toast.remove(), 300);
    }, 4500);
}

// Localized Date Formatter
function formatRelativeTime(dateString) {
    if (!dateString) return _t('time.unknown');
    const date = new Date(dateString);
    const now = new Date();
    const diffInSeconds = Math.floor((now - date) / 1000);

    if (diffInSeconds < 60) return _t('time.just_now');
    if (diffInSeconds < 3600) return _t('time.min_ago', { n: Math.floor(diffInSeconds / 60) });
    if (diffInSeconds < 86400) return _t('time.hr_ago', { n: Math.floor(diffInSeconds / 3600) });
    if (diffInSeconds < 604800) return _t('time.days_ago', { n: Math.floor(diffInSeconds / 86400) });

    const intlLocale = (window.CivicI18n && window.CivicI18n.getIntlLocale)
        ? window.CivicI18n.getIntlLocale()
        : undefined;
    return date.toLocaleDateString(intlLocale, { month: 'short', day: 'numeric', year: 'numeric' });
}

// Check auth status on protected pages
function requireAuth(role = null) {
    const token = getToken();
    const userRole = localStorage.getItem('role');

    if (!token) {
        window.location.href = role === 'admin' ? 'admin_login.html' : 'index.html';
        return;
    }

    if (role && userRole !== role) {
        window.location.href = userRole === 'admin' ? 'admin_dashboard.html' : 'user_dashboard.html';
    }
}

// Logout (preserves user's chosen language preference!)
function logout() {
    const wasAdmin = localStorage.getItem('role') === 'admin';
    const token = getToken();
    const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
    fetch(`${API_URL}/auth/logout`, { method: 'POST', headers }).catch(() => {});
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    localStorage.removeItem('role');
    window.location.href = wasAdmin ? 'admin_login.html' : 'index.html';
}

// Global Lightbox for Image Zoom
function openLightbox(src) {
    let modal = document.getElementById('global-lightbox');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'global-lightbox';
        modal.className = 'lightbox-modal';
        modal.innerHTML = `
            <button class="lightbox-close" onclick="closeLightbox()" aria-label="${escapeHtml(_t('lightbox.close'))}">&times;</button>
            <img class="lightbox-img" id="lightbox-img" src="" alt="${escapeHtml(_t('lightbox.alt'))}" onclick="event.stopPropagation()">
        `;
        modal.addEventListener('click', closeLightbox);
        document.body.appendChild(modal);
    } else {
        const closeBtn = modal.querySelector('.lightbox-close');
        const img = modal.querySelector('#lightbox-img');
        if (closeBtn) closeBtn.setAttribute('aria-label', _t('lightbox.close'));
        if (img) img.setAttribute('alt', _t('lightbox.alt'));
    }
    document.getElementById('lightbox-img').src = src;
    modal.classList.add('active');
}

function closeLightbox() {
    const modal = document.getElementById('global-lightbox');
    if (modal) modal.classList.remove('active');
}

// Render localized navbar links (delegates to unified CivicUI navbar when loaded)
function renderNavbarLinks() {
    if (window.CivicUI && window.CivicUI.renderUnifiedNavbar) {
        window.CivicUI.renderUnifiedNavbar();
        return;
    }
    const user = getUser();
    const navLinks = document.getElementById('nav-links');

    if (navLinks && user) {
        const initial = escapeHtml((user.username || 'U').charAt(0).toUpperCase());
        const roleLabel = user.role === 'admin' ? _t('role.admin') : _t('role.user');

        let linksHtml = `
            <div class="user-badge">
                <div class="avatar-circle">${initial}</div>
                <span>${escapeHtml(user.username)}</span>
                <span class="role-pill ${escapeHtml(user.role)}">${escapeHtml(roleLabel)}</span>
            </div>
        `;

        if (user.role === 'user') {
            const isSubmit = window.location.pathname.endsWith('submit_complaint.html');
            if (isSubmit) {
                linksHtml += `<a href="user_dashboard.html" class="btn btn-sm btn-secondary">${escapeHtml(_t('nav.my_reports'))}</a>`;
            } else {
                linksHtml += `<a href="submit_complaint.html" class="btn btn-sm btn-primary">${escapeHtml(_t('nav.report_issue'))}</a>`;
            }
        }

        linksHtml += `<button onclick="logout()" class="btn btn-sm btn-secondary">${escapeHtml(_t('nav.logout'))}</button>`;
        navLinks.innerHTML = linksHtml;
    }
}

document.addEventListener('DOMContentLoaded', renderNavbarLinks);
window.addEventListener('civicpulse:langchange', () => {
    renderNavbarLinks();
    const modal = document.getElementById('global-lightbox');
    if (modal) {
        const closeBtn = modal.querySelector('.lightbox-close');
        const img = modal.querySelector('#lightbox-img');
        if (closeBtn) closeBtn.setAttribute('aria-label', _t('lightbox.close'));
        if (img) img.setAttribute('alt', _t('lightbox.alt'));
    }
});
