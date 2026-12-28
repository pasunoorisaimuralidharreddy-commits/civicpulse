/**
 * CivicPulse Futuristic Red & Black UI Engine
 * Provides reusable Navbar, Mobile Drawer, Footer, Particle Canvas,
 * Scroll Reveals, Intro Overlay controls, and User Preferences.
 */
(function () {
    'use strict';

    const PREF_SKIP_INTRO = 'civicpulse_skip_intro';
    const PREF_REDUCE_MOTION = 'civicpulse_reduce_motion';
    const PREF_PARTICLES = 'civicpulse_particles';
    const activeParticleCleanups = new Map();

    function safeEscape(value) {
        return String(value ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function tr(key, fallback) {
        if (window.CivicI18n && window.CivicI18n.t) {
            const val = window.CivicI18n.t(key);
            if (val !== key) return val;
        }
        return fallback !== undefined ? fallback : key;
    }

    function getUserSafe() {
        try {
            return JSON.parse(localStorage.getItem('user') || 'null');
        } catch {
            return null;
        }
    }

    function hasToken() {
        return Boolean(localStorage.getItem('token'));
    }

    function getCurrentPage() {
        const p = window.location.pathname.split('/').pop() || 'index.html';
        return p === '' ? 'index.html' : p;
    }

    function getDashboardHref(user) {
        if (!user) return 'index.html#auth';
        return user.role === 'admin' ? 'admin_dashboard.html' : 'user_dashboard.html';
    }

    function applyMotionPreference() {
        const reduce = localStorage.getItem(PREF_REDUCE_MOTION) === 'true' ||
            (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches &&
             localStorage.getItem(PREF_REDUCE_MOTION) !== 'false');
        document.body.classList.toggle('reduce-motion', reduce);
        return reduce;
    }

    function renderUnifiedNavbar() {
        const navbar = document.getElementById('main-navbar') || document.querySelector('.navbar');
        if (!navbar) return;

        const user = getUserSafe();
        const isLoggedIn = Boolean(user && hasToken());
        const page = getCurrentPage();
        const isHome = page === 'index.html';
        const dashboardHref = getDashboardHref(user);

        const navItems = [
            { id: 'home', href: isHome ? '#home' : 'index.html#home', label: tr('nav.home', 'Home'), active: isHome },
            { id: 'about', href: isHome ? '#about' : 'index.html#about', label: tr('nav.about', 'About'), active: false },
            { id: 'features', href: isHome ? '#features' : 'index.html#features', label: tr('nav.features', 'Features'), active: false },
            { id: 'services', href: isHome ? '#services' : 'index.html#services', label: tr('nav.services', 'Services'), active: false },
            {
                id: 'dashboard',
                href: dashboardHref,
                label: tr('nav.dashboard', 'Dashboard'),
                active: page === 'user_dashboard.html' || page === 'admin_dashboard.html' || page === 'submit_complaint.html'
            },
            { id: 'contact', href: isHome ? '#contact' : 'index.html#contact', label: tr('nav.contact', 'Contact'), active: false },
            {
                id: 'profile',
                href: isLoggedIn ? 'profile.html' : 'index.html#auth',
                label: tr('nav.profile', 'Profile'),
                active: page === 'profile.html' || page === 'settings.html'
            }
        ];

        const linksMarkup = navItems.map(item =>
            `<a class="nav-menu-link${item.active ? ' active' : ''}" href="${item.href}" data-nav-id="${item.id}">${item.label}</a>`
        ).join('');

        const adminBadge = isLoggedIn && user.role === 'admin'
            ? `<span class="admin-chip">${tr('brand.admin_badge', 'Admin')}</span>`
            : '';

        let rightActions = '';
        if (isLoggedIn) {
            const initial = safeEscape(String(user.username || 'U').charAt(0).toUpperCase());
            const safeName = safeEscape(user.username || '');
            const roleLabel = user.role === 'admin' ? tr('role.admin', 'Admin') : tr('role.user', 'Citizen');
            rightActions = `
                <a href="profile.html" class="user-badge" title="${tr('nav.profile', 'Profile')}">
                    <span class="avatar-circle">${initial}</span>
                    <span>${safeName}</span>
                    <span class="role-pill ${user.role === 'admin' ? 'admin' : 'user'}">${roleLabel}</span>
                </a>
                <button type="button" onclick="logout()" class="btn btn-sm btn-secondary">${tr('nav.logout', 'Logout')}</button>
            `;
        } else {
            rightActions = `
                <a href="${isHome ? '#auth' : 'index.html#auth'}" class="btn btn-sm btn-primary">${tr('auth.tab_login', 'Sign In')}</a>
            `;
        }

        // Preserve existing language selector mount across re-renders
        navbar.innerHTML = `
            <div class="nav-brand">
                <div class="brand-icon">CP</div>
                <a href="index.html"><span>Civic</span><span class="accent">Pulse</span></a>
                ${adminBadge}
            </div>
            <div class="nav-menu" role="navigation" aria-label="${tr('nav.aria_main', 'Main navigation')}">
                ${linksMarkup}
            </div>
            <div class="nav-right">
                <div id="lang-selector-mount" class="lang-selector-mount"></div>
                <div class="nav-links" id="nav-links">${rightActions}</div>
                <button type="button" class="nav-hamburger" id="nav-hamburger" aria-label="${tr('nav.aria_menu', 'Toggle navigation menu')}" aria-expanded="false" onclick="window.CivicUI.toggleMobileDrawer()">☰</button>
            </div>
        `;

        // Ensure mobile drawer exists
        let drawer = document.getElementById('mobile-drawer');
        if (!drawer) {
            drawer = document.createElement('div');
            drawer.id = 'mobile-drawer';
            drawer.className = 'mobile-drawer';
            document.body.appendChild(drawer);
        }

        const mobileExtra = isLoggedIn
            ? `<a class="nav-menu-link${page === 'settings.html' ? ' active' : ''}" href="settings.html">⚙️ ${tr('nav.settings', 'Settings')}</a>
               <button type="button" class="btn btn-secondary btn-block" onclick="logout()">${tr('nav.logout', 'Logout')}</button>`
            : `<a class="btn btn-primary btn-block" href="${isHome ? '#auth' : 'index.html#auth'}">${tr('auth.tab_login', 'Sign In')}</a>`;

        drawer.innerHTML = `
            ${linksMarkup}
            <div class="mobile-drawer-divider"></div>
            ${mobileExtra}
        `;

        drawer.querySelectorAll('a').forEach(link => {
            link.addEventListener('click', closeMobileDrawer);
        });

        // Re-mount language selector cleanly inside the updated navbar
        if (window.CivicI18n && window.CivicI18n.mountSelector) {
            window.CivicI18n.mountSelector();
        }
    }

    function renderUnifiedFooter() {
        let footer = document.getElementById('site-footer');
        if (!footer) {
            footer = document.createElement('footer');
            footer.id = 'site-footer';
            footer.className = 'site-footer';
            document.body.appendChild(footer);
        }
        const user = getUserSafe();
        const isHome = getCurrentPage() === 'index.html';
        footer.innerHTML = `
            <div class="footer-inner">
                <div class="nav-brand">
                    <div class="brand-icon">CP</div>
                    <a href="index.html"><span>Civic</span><span class="accent">Pulse</span></a>
                </div>
                <div class="footer-links">
                    <a href="${isHome ? '#home' : 'index.html#home'}">${tr('nav.home', 'Home')}</a>
                    <a href="${isHome ? '#about' : 'index.html#about'}">${tr('nav.about', 'About')}</a>
                    <a href="${isHome ? '#features' : 'index.html#features'}">${tr('nav.features', 'Features')}</a>
                    <a href="${getDashboardHref(user)}">${tr('nav.dashboard', 'Dashboard')}</a>
                    <a href="admin_login.html">${tr('admin_login.link_btn', 'Admin Login')}</a>
                    <a href="settings.html">${tr('nav.settings', 'Settings')}</a>
                    <button type="button" onclick="window.CivicUI.replayIntro()">${tr('footer.replay_intro', 'Replay Intro')}</button>
                </div>
            </div>
            <div class="footer-bottom">
                <span>${tr('footer.copyright', '© 2026 CivicPulse Community Infrastructure Initiative.')}</span>
                <span>${tr('footer.tagline', 'Built for next-generation civic response')}</span>
            </div>
        `;
    }

    function toggleMobileDrawer() {
        const drawer = document.getElementById('mobile-drawer');
        const btn = document.getElementById('nav-hamburger');
        if (!drawer) return;
        const open = drawer.classList.toggle('open');
        if (btn) {
            btn.setAttribute('aria-expanded', String(open));
            btn.textContent = open ? '✕' : '☰';
        }
    }

    function closeMobileDrawer() {
        const drawer = document.getElementById('mobile-drawer');
        const btn = document.getElementById('nav-hamburger');
        if (drawer) drawer.classList.remove('open');
        if (btn) {
            btn.setAttribute('aria-expanded', 'false');
            btn.textContent = '☰';
        }
    }

    function initParticles(canvasId, count, speed) {
        const prevCleanup = activeParticleCleanups.get(canvasId);
        if (prevCleanup) {
            prevCleanup();
            activeParticleCleanups.delete(canvasId);
        }
        const canvas = document.getElementById(canvasId);
        if (!canvas || !canvas.getContext) return;
        if (localStorage.getItem(PREF_PARTICLES) === 'false') {
            canvas.style.display = 'none';
            return;
        }
        canvas.style.display = 'block';
        const ctx = canvas.getContext('2d');
        let w = 0;
        let h = 0;
        let rafId = null;
        let stopped = false;

        function resize() {
            w = canvas.width = canvas.offsetWidth || window.innerWidth;
            h = canvas.height = canvas.offsetHeight || window.innerHeight;
        }
        resize();
        window.addEventListener('resize', resize);

        const particles = Array.from({ length: count }, () => ({
            x: Math.random() * w,
            y: Math.random() * h,
            r: Math.random() * 2 + 0.7,
            vx: (Math.random() - 0.5) * speed,
            vy: (Math.random() - 0.5) * speed,
            alpha: Math.random() * 0.55 + 0.2
        }));

        function draw() {
            if (stopped) return;
            ctx.clearRect(0, 0, w, h);
            for (let i = 0; i < particles.length; i++) {
                const p = particles[i];
                p.x += p.vx;
                p.y += p.vy;
                if (p.x < 0) p.x = w;
                if (p.x > w) p.x = 0;
                if (p.y < 0) p.y = h;
                if (p.y > h) p.y = 0;

                ctx.beginPath();
                ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(255, ${Math.floor(Math.random() * 40)}, ${Math.floor(Math.random() * 40)}, ${p.alpha})`;
                ctx.fill();

                for (let j = i + 1; j < particles.length; j++) {
                    const q = particles[j];
                    const dx = p.x - q.x;
                    const dy = p.y - q.y;
                    const dist = Math.hypot(dx, dy);
                    if (dist < 115) {
                        ctx.beginPath();
                        ctx.moveTo(p.x, p.y);
                        ctx.lineTo(q.x, q.y);
                        ctx.strokeStyle = `rgba(255, 0, 0, ${(1 - dist / 115) * 0.14})`;
                        ctx.lineWidth = 0.7;
                        ctx.stroke();
                    }
                }
            }
            rafId = requestAnimationFrame(draw);
        }

        if (!document.body.classList.contains('reduce-motion')) {
            draw();
        }
        const cleanup = () => {
            stopped = true;
            if (rafId) cancelAnimationFrame(rafId);
            window.removeEventListener('resize', resize);
        };
        activeParticleCleanups.set(canvasId, cleanup);
        return cleanup;
    }

    function ensureBackgroundCanvas() {
        if (!document.getElementById('bg-particles-canvas')) {
            const canvas = document.createElement('canvas');
            canvas.id = 'bg-particles-canvas';
            canvas.setAttribute('aria-hidden', 'true');
            document.body.insertBefore(canvas, document.body.firstChild);
        }
        initParticles('bg-particles-canvas', 36, 0.35);
    }

    function initScrollReveal() {
        const els = document.querySelectorAll('.reveal');
        if (!els.length) return;
        if (!('IntersectionObserver' in window)) {
            els.forEach(el => el.classList.add('is-visible'));
            return;
        }
        const obs = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('is-visible');
                    obs.unobserve(entry.target);
                }
            });
        }, { threshold: 0.12 });
        els.forEach(el => obs.observe(el));
    }

    function initNavbarScroll() {
        const navbar = document.querySelector('.navbar');
        if (!navbar) return;
        const onScroll = () => navbar.classList.toggle('scrolled', window.scrollY > 18);
        onScroll();
        window.addEventListener('scroll', onScroll, { passive: true });
    }

    function replayIntro() {
        localStorage.removeItem(PREF_SKIP_INTRO);
        window.location.href = 'intro.html';
    }

    function dismissIntro(targetSelector) {
        const overlay = document.getElementById('intro-overlay');
        if (overlay) {
            overlay.classList.add('is-hidden');
            document.body.classList.remove('intro-active');
        }
        if (targetSelector) {
            setTimeout(() => {
                const target = document.querySelector(targetSelector);
                if (target) target.scrollIntoView({ behavior: 'smooth' });
            }, 220);
        }
    }

    function init() {
        applyMotionPreference();
        ensureBackgroundCanvas();
        renderUnifiedNavbar();
        renderUnifiedFooter();
        initNavbarScroll();
        initScrollReveal();
    }

    window.addEventListener('civicpulse:langchange', () => {
        renderUnifiedNavbar();
        renderUnifiedFooter();
    });

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    window.CivicUI = {
        PREF_SKIP_INTRO,
        PREF_REDUCE_MOTION,
        PREF_PARTICLES,
        renderUnifiedNavbar,
        renderUnifiedFooter,
        toggleMobileDrawer,
        closeMobileDrawer,
        initParticles,
        applyMotionPreference,
        replayIntro,
        dismissIntro,
        initScrollReveal
    };
})();
