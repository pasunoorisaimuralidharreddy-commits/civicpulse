/**
 * CivicPulse - Community Problem Reporter API & UX Core Utilities
 */

const API_URL = (window.location.protocol === 'http:' || window.location.protocol === 'https:')
    ? `${window.location.origin}/api`
    : 'http://127.0.0.1:5000/api';

const UPLOADS_URL = (window.location.protocol === 'http:' || window.location.protocol === 'https:')
    ? `${window.location.origin}/uploads/`
    : 'http://127.0.0.1:5000/uploads/';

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

// API Call Wrapper
async function apiCall(endpoint, options = {}) {
    const token = getToken();
    const headers = options.headers || {};

    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    // Automatically set Content-Type to JSON if not FormData
    if (!(options.body instanceof FormData)) {
        headers['Content-Type'] = 'application/json';
        if (options.body && typeof options.body !== 'string') {
            options.body = JSON.stringify(options.body);
        }
    }

    try {
        const response = await fetch(`${API_URL}${endpoint}`, {
            ...options,
            headers
        });

        // Handle 401 Unauthorized (session expired)
        if (response.status === 401 && !endpoint.includes('/auth/login')) {
            logout();
            return;
        }

        const data = await response.json();
        if (!response.ok) {
            const rawMsg = data.error || data.msg || 'API request failed';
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
