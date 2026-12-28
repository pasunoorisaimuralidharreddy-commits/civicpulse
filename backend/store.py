"""
Database-free, thread-safe in-memory data store for CivicPulse.

IMPORTANT: Data stored in memory (newly registered citizens, submitted
complaints, contact messages, and revoked JWT IDs) is NOT persisted across
server restarts or redeploys. Fixed admin (and optional fixed citizen)
credentials are loaded from environment variables on startup and stored only
as Werkzeug password hashes.
"""
from datetime import datetime, timezone
from threading import Lock
from werkzeug.security import generate_password_hash


def utc_now_iso() -> str:
    """Return a timezone-aware UTC ISO-8601 timestamp ending in 'Z'."""
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


class InMemoryStore:
    def __init__(self):
        self._lock = Lock()
        self._users_by_id = {}
        self._users_by_name = {}
        self._users_by_lower = {}
        self._complaints_by_id = {}
        self._contacts = []
        self._revoked_jtis = {}  # jti -> expiry unix timestamp
        self._next_user_id = 1
        self._next_complaint_id = 1
        self._next_contact_id = 1

    # ---------------- Users ----------------
    def upsert_fixed_user(self, username: str, password: str, role: str):
        uname = (username or '').strip()
        if not uname or not password:
            return None
        lower = uname.lower()
        with self._lock:
            existing = self._users_by_name.get(uname)
            if not existing:
                old = self._users_by_lower.get(lower)
                if old:
                    existing = old
                    self._users_by_name.pop(old['username'], None)
                    old['username'] = uname
                    self._users_by_name[uname] = old

            pw_hash = generate_password_hash(password)
            if existing:
                existing['password_hash'] = pw_hash
                existing['role'] = role
                return dict(existing)

            user_id = self._next_user_id
            self._next_user_id += 1
            user = {
                'id': user_id,
                'username': uname,
                'password_hash': pw_hash,
                'role': role,
                'created_at': utc_now_iso(),
            }
            self._users_by_id[user_id] = user
            self._users_by_name[uname] = user
            self._users_by_lower[lower] = user
            return dict(user)

    def create_user(self, username: str, password: str, role: str = 'user'):
        uname = (username or '').strip()
        lower = uname.lower()
        with self._lock:
            if not uname or not password:
                return None
            if uname in self._users_by_name or lower in self._users_by_lower:
                return None
            user_id = self._next_user_id
            self._next_user_id += 1
            user = {
                'id': user_id,
                'username': uname,
                'password_hash': generate_password_hash(password),
                'role': role,
                'created_at': utc_now_iso(),
            }
            self._users_by_id[user_id] = user
            self._users_by_name[uname] = user
            self._users_by_lower[lower] = user
            return dict(user)

    def get_user_by_username(self, username: str):
        if not isinstance(username, str):
            return None
        with self._lock:
            user = self._users_by_name.get(username.strip())
            return dict(user) if user else None

    def username_exists(self, username: str) -> bool:
        if not isinstance(username, str):
            return False
        with self._lock:
            return username.strip().lower() in self._users_by_lower

    def get_user_by_id(self, user_id):
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return None
        with self._lock:
            user = self._users_by_id.get(uid)
            return dict(user) if user else None

    @staticmethod
    def user_to_dict(user: dict):
        return {
            'id': user['id'],
            'username': user['username'],
            'role': user.get('role', 'user'),
        }

    # ---------------- Token Revocation ----------------
    def revoke_token(self, jti: str, exp_ts: float = None):
        if not jti:
            return
        now = datetime.now(timezone.utc).timestamp()
        with self._lock:
            # Prune already-expired entries to keep memory bounded
            expired = [k for k, v in self._revoked_jtis.items() if v is not None and v <= now]
            for k in expired:
                self._revoked_jtis.pop(k, None)
            self._revoked_jtis[jti] = exp_ts

    def is_token_revoked(self, jti: str) -> bool:
        if not jti:
            return False
        with self._lock:
            return jti in self._revoked_jtis

    # ---------------- Complaints ----------------
    def create_complaint(self, user_id: int, username: str, category: str, description: str, location: str, photo_filename=None, attachment=None):
        with self._lock:
            cid = self._next_complaint_id
            self._next_complaint_id += 1
            doc = {
                'id': cid,
                'category': category,
                'description': description,
                'location': location,
                'photo_filename': photo_filename,
                'attachment': dict(attachment) if attachment else None,
                'status': 'Pending',
                'admin_remark': None,
                'timestamp': utc_now_iso(),
                'user_id': int(user_id),
                'username': username,
            }
            self._complaints_by_id[cid] = doc
            return dict(doc)

    def attach_metadata(self, complaint_id: int, attachment: dict):
        with self._lock:
            item = self._complaints_by_id.get(int(complaint_id))
            if not item:
                return None
            item['attachment'] = dict(attachment)
            return dict(item)

    def get_user_complaints(self, user_id):
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return []
        with self._lock:
            items = [dict(c) for c in self._complaints_by_id.values() if c['user_id'] == uid]
        items.sort(key=lambda c: c['timestamp'], reverse=True)
        return items

    def get_all_complaints(self):
        with self._lock:
            items = [dict(c) for c in self._complaints_by_id.values()]
        items.sort(key=lambda c: c['timestamp'], reverse=True)
        return items

    def update_complaint(self, complaint_id, status=None, admin_remark=None):
        try:
            cid = int(complaint_id)
        except (TypeError, ValueError):
            return None
        with self._lock:
            item = self._complaints_by_id.get(cid)
            if not item:
                return None
            if status is not None:
                item['status'] = status
            if admin_remark is not None:
                item['admin_remark'] = admin_remark
            return dict(item)

    # ---------------- Contact Messages ----------------
    def create_contact(self, name: str, email: str, message: str):
        with self._lock:
            cid = self._next_contact_id
            self._next_contact_id += 1
            doc = {
                'id': cid,
                'name': name,
                'email': email,
                'message': message,
                'timestamp': utc_now_iso(),
            }
            self._contacts.append(doc)
            return dict(doc)

    def get_all_contacts(self):
        with self._lock:
            items = [dict(c) for c in self._contacts]
        items.sort(key=lambda c: c['timestamp'], reverse=True)
        return items
