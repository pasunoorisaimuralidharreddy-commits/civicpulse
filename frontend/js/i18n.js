/**
 * CivicPulse Internationalization (i18n) Engine
 * Supports 15 languages with instant live switching, localStorage persistence,
 * Unicode fonts, and automatic Right-to-Left (RTL) layout for Arabic.
 */
(function () {
    'use strict';

    window.CIVICPULSE_LOCALES = window.CIVICPULSE_LOCALES || {};

    const STORAGE_KEY = 'civicpulse_lang';
    const DEFAULT_LANG = 'en';

    const SUPPORTED_LANGUAGES = [
        { code: 'en', name: 'English', nativeName: 'English', flag: '🇬🇧', dir: 'ltr', intl: 'en-US' },
        { code: 'te', name: 'Telugu', nativeName: 'తెలుగు', flag: '🇮🇳', dir: 'ltr', intl: 'te-IN' },
        { code: 'hi', name: 'Hindi', nativeName: 'हिन्दी', flag: '🇮🇳', dir: 'ltr', intl: 'hi-IN' },
        { code: 'ta', name: 'Tamil', nativeName: 'தமிழ்', flag: '🇮🇳', dir: 'ltr', intl: 'ta-IN' },
        { code: 'kn', name: 'Kannada', nativeName: 'ಕನ್ನಡ', flag: '🇮🇳', dir: 'ltr', intl: 'kn-IN' },
        { code: 'ml', name: 'Malayalam', nativeName: 'മലയാളം', flag: '🇮🇳', dir: 'ltr', intl: 'ml-IN' },
        { code: 'bn', name: 'Bengali', nativeName: 'বাংলা', flag: '🇮🇳', dir: 'ltr', intl: 'bn-IN' },
        { code: 'mr', name: 'Marathi', nativeName: 'मराठी', flag: '🇮🇳', dir: 'ltr', intl: 'mr-IN' },
        { code: 'es', name: 'Spanish', nativeName: 'Español', flag: '🇪🇸', dir: 'ltr', intl: 'es-ES' },
        { code: 'fr', name: 'French', nativeName: 'Français', flag: '🇫🇷', dir: 'ltr', intl: 'fr-FR' },
        { code: 'de', name: 'German', nativeName: 'Deutsch', flag: '🇩🇪', dir: 'ltr', intl: 'de-DE' },
        { code: 'zh', name: 'Chinese', nativeName: '中文', flag: '🇨🇳', dir: 'ltr', intl: 'zh-CN' },
        { code: 'ja', name: 'Japanese', nativeName: '日本語', flag: '🇯🇵', dir: 'ltr', intl: 'ja-JP' },
        { code: 'ko', name: 'Korean', nativeName: '한국어', flag: '🇰🇷', dir: 'ltr', intl: 'ko-KR' },
        { code: 'ar', name: 'Arabic', nativeName: 'العربية', flag: '🇸🇦', dir: 'rtl', intl: 'ar-SA' }
    ];

    const CATEGORY_KEYS = {
        'Water Leakage': 'cat.water_leakage',
        'Garbage Dumping': 'cat.garbage_dumping',
        'Broken Streetlight': 'cat.broken_streetlight',
        'Pothole': 'cat.pothole',
        'Damaged Traffic Sign': 'cat.damaged_traffic_sign',
        'Drainage/Waterlogging': 'cat.drainage_waterlogging',
        'Damaged Public Property': 'cat.damaged_public_property',
        'Other': 'cat.other'
    };

    const STATUS_KEYS = {
        'Pending': 'status.pending',
        'In Progress': 'status.in_progress',
        'Resolved': 'status.resolved'
    };

    const BACKEND_ERROR_MAP = {
        'Username and password are required': 'err.username_password_required',
        'Password must be at least 6 characters': 'err.password_too_short',
        'Username already exists': 'err.username_exists',
        'Invalid username or password': 'err.invalid_credentials',
        'Invalid admin credentials': 'err.invalid_admin_credentials',
        'Please use the Admin Login portal': 'err.use_admin_portal',
        'Admin privileges required': 'err.admin_required',
        'Missing required fields': 'err.missing_fields',
        'Unauthorized': 'err.unauthorized',
        'Complaint not found': 'err.complaint_not_found',
        'API request failed': 'err.api_failed',
        'Not found': 'err.not_found'
    };

    function getLanguageMeta(code) {
        return SUPPORTED_LANGUAGES.find(l => l.code === code) || SUPPORTED_LANGUAGES[0];
    }

    function getLanguage() {
        try {
            const saved = localStorage.getItem(STORAGE_KEY);
            if (saved && SUPPORTED_LANGUAGES.some(l => l.code === saved)) {
                return saved;
            }
        } catch (e) {
            // ignore storage errors
        }
        return DEFAULT_LANG;
    }

    function getDict(lang) {
        return window.CIVICPULSE_LOCALES[lang] || window.CIVICPULSE_LOCALES[DEFAULT_LANG] || {};
    }

    function interpolate(str, vars) {
        if (!vars || typeof str !== 'string') return str;
        return str.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : `{${k}}`));
    }

    function t(key, vars) {
        const lang = currentLang;
        const dict = getDict(lang);
        const fallback = getDict(DEFAULT_LANG);
        const value = dict[key] !== undefined ? dict[key] : (fallback[key] !== undefined ? fallback[key] : key);
        return interpolate(value, vars);
    }

    function translateStatus(status) {
        const key = STATUS_KEYS[status];
        return key ? t(key) : status;
    }

    function translateCategory(category) {
        const key = CATEGORY_KEYS[category];
        return key ? t(key) : category;
    }

    function translateBackendMessage(msg) {
        if (!msg) return t('err.api_failed');
        const key = BACKEND_ERROR_MAP[msg];
        if (key) return t(key);
        if (msg.includes('Could not connect to backend server')) {
            return t('err.backend_offline');
        }
        return msg;
    }

    function getIntlLocale() {
        return getLanguageMeta(currentLang).intl || 'en-US';
    }

    let currentLang = getLanguage();

    function applyDocumentMeta(meta) {
        document.documentElement.setAttribute('lang', meta.code);
        document.documentElement.setAttribute('dir', meta.dir);
        if (document.body) {
            document.body.classList.toggle('rtl', meta.dir === 'rtl');
            document.body.dataset.lang = meta.code;
        }
        const titleKey = document.documentElement.dataset.i18nTitle || (document.body && document.body.dataset.pageTitle);
        if (titleKey) {
            document.title = t(titleKey);
        }
    }

    function applyTranslations(root = document) {
        if (!root || !root.querySelectorAll) return;

        root.querySelectorAll('[data-i18n]').forEach(el => {
            el.textContent = t(el.dataset.i18n);
        });

        root.querySelectorAll('[data-i18n-html]').forEach(el => {
            el.innerHTML = t(el.dataset.i18nHtml);
        });

        root.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
            el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder));
        });

        root.querySelectorAll('[data-i18n-title]').forEach(el => {
            if (el === document.documentElement) return;
            el.setAttribute('title', t(el.dataset.i18nTitle));
        });

        root.querySelectorAll('[data-i18n-aria-label]').forEach(el => {
            el.setAttribute('aria-label', t(el.dataset.i18nAriaLabel));
        });

        root.querySelectorAll('[data-i18n-alt]').forEach(el => {
            el.setAttribute('alt', t(el.dataset.i18nAlt));
        });

        updateLanguageSelectors();
    }

    function renderLanguageSelectorHTML(idSuffix) {
        const meta = getLanguageMeta(currentLang);
        const options = SUPPORTED_LANGUAGES.map(lang => {
            const isActive = lang.code === currentLang;
            return `
                <button type="button"
                        class="lang-option${isActive ? ' active' : ''}"
                        role="option"
                        aria-selected="${isActive}"
                        data-lang-option="${lang.code}"
                        onclick="window.CivicI18n.setLanguage('${lang.code}')">
                    <span class="lang-flag" aria-hidden="true">${lang.flag}</span>
                    <span class="lang-option-text">
                        <span class="lang-native">${lang.nativeName}</span>
                        <span class="lang-english">${lang.name}</span>
                    </span>
                    <span class="lang-check" aria-hidden="true">${isActive ? '✓' : ''}</span>
                </button>
            `;
        }).join('');

        return `
            <div class="lang-selector" id="lang-selector-${idSuffix}">
                <button type="button"
                        class="lang-trigger"
                        aria-haspopup="listbox"
                        aria-expanded="false"
                        aria-label="${t('lang.selector_label')}"
                        onclick="window.CivicI18n.toggleDropdown(this, event)">
                    <span class="lang-globe" aria-hidden="true">🌐</span>
                    <span class="lang-trigger-label">${t('lang.label')}:</span>
                    <span class="lang-flag" aria-hidden="true">${meta.flag}</span>
                    <span class="lang-current-name">${meta.nativeName}</span>
                    <span class="lang-caret" aria-hidden="true">▾</span>
                </button>
                <div class="lang-dropdown" role="listbox" aria-label="${t('lang.choose')}">
                    <div class="lang-dropdown-header">${t('lang.choose')}</div>
                    <div class="lang-dropdown-list">
                        ${options}
                    </div>
                </div>
            </div>
        `;
    }

    function mountLanguageSelector() {
        const navbar = document.querySelector('.navbar');
        if (navbar) {
            let mount = document.getElementById('lang-selector-mount');
            if (!mount) {
                mount = document.createElement('div');
                mount.id = 'lang-selector-mount';
                mount.className = 'lang-selector-mount';
                const navLinks = document.getElementById('nav-links');
                if (navLinks) {
                    navbar.insertBefore(mount, navLinks);
                } else {
                    navbar.appendChild(mount);
                }
            }
            mount.innerHTML = renderLanguageSelectorHTML('nav');
        }

        const introMount = document.getElementById('intro-lang-mount');
        if (introMount) {
            introMount.innerHTML = renderLanguageSelectorHTML('intro');
        }
    }

    function updateLanguageSelectors() {
        const meta = getLanguageMeta(currentLang);
        document.querySelectorAll('.lang-selector').forEach(selector => {
            const trigger = selector.querySelector('.lang-trigger');
            if (trigger) {
                trigger.setAttribute('aria-label', t('lang.selector_label'));
                const lbl = trigger.querySelector('.lang-trigger-label');
                const flag = trigger.querySelector('.lang-flag');
                const name = trigger.querySelector('.lang-current-name');
                if (lbl) lbl.textContent = `${t('lang.label')}:`;
                if (flag) flag.textContent = meta.flag;
                if (name) name.textContent = meta.nativeName;
            }
            const header = selector.querySelector('.lang-dropdown-header');
            if (header) header.textContent = t('lang.choose');
            const list = selector.querySelector('.lang-dropdown');
            if (list) list.setAttribute('aria-label', t('lang.choose'));

            selector.querySelectorAll('.lang-option').forEach(opt => {
                const active = opt.dataset.langOption === currentLang;
                opt.classList.toggle('active', active);
                opt.setAttribute('aria-selected', String(active));
                const check = opt.querySelector('.lang-check');
                if (check) check.textContent = active ? '✓' : '';
            });
        });
    }

    function closeAllDropdowns() {
        document.querySelectorAll('.lang-selector.open').forEach(el => {
            el.classList.remove('open');
            const trigger = el.querySelector('.lang-trigger');
            if (trigger) trigger.setAttribute('aria-expanded', 'false');
        });
    }

    function toggleDropdown(triggerBtn, event) {
        if (event) event.stopPropagation();
        const selector = triggerBtn.closest('.lang-selector');
        if (!selector) return;
        const willOpen = !selector.classList.contains('open');
        closeAllDropdowns();
        if (willOpen) {
            selector.classList.add('open');
            triggerBtn.setAttribute('aria-expanded', 'true');
            const activeOpt = selector.querySelector('.lang-option.active');
            if (activeOpt) {
                activeOpt.scrollIntoView({ block: 'nearest' });
            }
        }
    }

    function setLanguage(code, options = { persist: true }) {
        const meta = getLanguageMeta(code);
        currentLang = meta.code;
        if (options.persist !== false) {
            try {
                localStorage.setItem(STORAGE_KEY, meta.code);
            } catch (e) {
                // ignore storage errors
            }
        }
        closeAllDropdowns();
        applyDocumentMeta(meta);
        applyTranslations(document);
        window.dispatchEvent(new CustomEvent('civicpulse:langchange', {
            detail: { lang: meta.code, dir: meta.dir, meta }
        }));
    }

    function init() {
        const meta = getLanguageMeta(currentLang);
        applyDocumentMeta(meta);
        mountLanguageSelector();
        applyTranslations(document);
    }

    // Apply dir & lang immediately on script parse to minimize flash
    applyDocumentMeta(getLanguageMeta(currentLang));

    document.addEventListener('click', (e) => {
        if (!e.target.closest('.lang-selector')) {
            closeAllDropdowns();
        }
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeAllDropdowns();
        }
    });

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    window.CivicI18n = {
        SUPPORTED_LANGUAGES,
        getLanguage,
        getLanguageMeta,
        setLanguage,
        t,
        translateStatus,
        translateCategory,
        translateBackendMessage,
        getIntlLocale,
        applyTranslations,
        mountSelector: mountLanguageSelector,
        toggleDropdown,
        closeAllDropdowns
    };

    window.t = t;
})();
