# CivicPulse — Community Problem Reporter

A futuristic **Red & Black** civic infrastructure reporting platform with **15-language support (including Arabic RTL)**, **role-separated Citizen & Admin portals**, **MongoDB Atlas integration** (with automatic SQLite fallback), photo evidence uploads, GPS auto-detection, and CSV export.

## Key Features
- **Cinematic Intro Page** (`intro.html`) with animated red particles, neon pulsing logo ring, *Skip intro next time* preference, and language switcher.
- **Redesigned Red & Black UI** across all pages (`index.html`, `user_dashboard.html`, `submit_complaint.html`, `admin_login.html`, `admin_dashboard.html`, `profile.html`, `settings.html`).
- **Complete Multi-Language Support (15 Languages + RTL):** English, Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Marathi, Spanish, French, German, Chinese, Japanese, Korean, and Arabic (full RTL). Instant live switching with `localStorage` persistence.
- **Role-Separated Authentication:**
  - Citizens register (min 6-char password) and sign in on `index.html#auth`.
  - Admins sign in separately at `admin_login.html` (`POST /api/auth/admin/login`).
- **MongoDB Atlas + Automatic SQLite Fallback:** Uses `pymongo` with sequential integer IDs (`counters` collection) and falls back cleanly to SQLite if `MONGODB_URI` is not configured.
- **Admin Command Center:** Filter/search reports, inspect high-res photos, update status & official remarks with quick presets, and export UTF-8 CSV reports.

## Tech Stack
- **Frontend:** HTML5, CSS3 (custom design system), Vanilla JavaScript (ES6+), HTML5 Canvas particles, custom i18n engine (`locales-bundle.js` + 15 locale modules)
- **Backend:** Python, Flask, Flask-JWT-Extended, Flask-CORS, Werkzeug, `python-dotenv`
- **Database:** MongoDB Atlas (`pymongo` + `dnspython`) with SQLite (`Flask-SQLAlchemy`) fallback

## Local Setup

```powershell
cd backend
python -m venv ..\venv
..\venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` with your real values:
```env
MONGODB_URI=mongodb+srv://<username>:<db_password>@<cluster>.mongodb.net/civicpulse?retryWrites=true&w=majority
ADMIN_USERNAME=your_admin_username
ADMIN_PASSWORD=your_strong_admin_password
```

Start the server:
```powershell
..\venv\Scripts\python app.py
```

Open **http://127.0.0.1:5000/** in your browser.
