# CivicPulse — Community Problem Reporter

A futuristic **Red & Black** civic infrastructure reporting platform with **15-language support (including Arabic RTL)**, **role-separated Citizen & Admin portals**, **fixed environment-variable authentication**, **no database required**, photo evidence uploads, GPS auto-detection, and UTF-8 CSV export.

> **Important (Database-Free Storage):** CivicPulse runs in **in-memory mode** with **no database** (no MongoDB, no SQLite). Newly registered citizen accounts and submitted complaints live in server memory and **reset whenever the server restarts or redeploys**. Fixed admin (and optional fixed citizen) credentials are loaded securely from environment variables on every startup.

## Key Features
- **Cinematic Intro Page** (`intro.html`) with animated red particles, neon pulsing logo ring, *Skip intro next time* preference, and language switcher.
- **Redesigned Red & Black UI** across all pages (`index.html`, `user_dashboard.html`, `submit_complaint.html`, `admin_login.html`, `admin_dashboard.html`, `profile.html`, `settings.html`).
- **Complete Multi-Language Support (15 Languages + RTL):** English, Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Marathi, Spanish, French, German, Chinese, Japanese, Korean, and Arabic (full RTL).
- **Fixed-Credential, Role-Separated Authentication:**
  - Admin login at `admin_login.html` (`POST /api/auth/admin/login`) validated against `ADMIN_USERNAME` and `ADMIN_PASSWORD`.
  - Citizen login/register at `index.html#auth` (`POST /api/auth/login`, `POST /api/auth/register`). Optional pre-seeded citizen account via `CITIZEN_USERNAME` / `CITIZEN_PASSWORD`.
  - All `/api/*` errors return valid JSON (never HTML error pages).
- **Admin Command Center:** Filter/search reports, inspect high-res photos, update status & official remarks with quick presets, and export UTF-8 CSV reports.

## Tech Stack
- **Frontend:** HTML5, CSS3, Vanilla JavaScript (ES6+), HTML5 Canvas particles, custom 15-language i18n engine (`locales-bundle.js`)
- **Backend:** Python, Flask, Flask-JWT-Extended, Flask-CORS, Werkzeug, `python-dotenv`, Gunicorn
- **Storage:** Database-free thread-safe in-memory store (`backend/store.py`) + local `backend/uploads/`

## Local Setup

```powershell
cd backend
python -m venv ..\venv
..\venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env`:
```env
ADMIN_USERNAME=your_admin_username
ADMIN_PASSWORD=your_strong_admin_password
SECRET_KEY=your_random_secret_key
JWT_SECRET_KEY=your_32_plus_char_jwt_secret
```

Start the server:
```powershell
..\venv\Scripts\python app.py
```

Open **http://127.0.0.1:5000/**.

## Render Deployment
- **Root Directory:** `backend`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`
  *(Use `--workers 1 --threads 4` so all requests share the same in-memory store.)*
- **Required Environment Variables:** `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `SECRET_KEY`, `JWT_SECRET_KEY`
- **Optional Environment Variables:** `CITIZEN_USERNAME`, `CITIZEN_PASSWORD`
