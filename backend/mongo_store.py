"""
MongoDB Atlas storage adapter for CivicPulse.
Uses a counters collection so user and complaint IDs stay sequential integers,
preserving 100% compatibility with the existing frontend and JWT payloads.
"""
from datetime import datetime
from pymongo import MongoClient, ReturnDocument, ASCENDING, DESCENDING


class MongoStore:
    def __init__(self, uri: str, db_name: str = 'civicpulse'):
        self.client = MongoClient(uri, serverSelectionTimeoutMS=6000)
        # Verify real connectivity & credentials immediately
        self.client.admin.command('ping')

        default_db = None
        try:
            default_db = self.client.get_default_database()
        except Exception:
            default_db = None

        self.db = default_db if default_db is not None else self.client[db_name]
        self.users = self.db['users']
        self.complaints = self.db['complaints']
        self.counters = self.db['counters']

        self.users.create_index([('username', ASCENDING)], unique=True)
        self.users.create_index([('id', ASCENDING)], unique=True)
        self.complaints.create_index([('id', ASCENDING)], unique=True)
        self.complaints.create_index([('user_id', ASCENDING), ('timestamp', DESCENDING)])

    def _next_id(self, name: str) -> int:
        doc = self.counters.find_one_and_update(
            {'_id': name},
            {'$inc': {'seq': 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return int(doc['seq'])

    # ---------------- Users ----------------
    def get_user_by_username(self, username: str):
        return self.users.find_one({'username': username}, {'_id': 0})

    def get_user_by_id(self, user_id: int):
        return self.users.find_one({'id': int(user_id)}, {'_id': 0})

    def create_user(self, username: str, password_hash: str, role: str = 'user'):
        user_id = self._next_id('users')
        doc = {
            'id': user_id,
            'username': username,
            'password_hash': password_hash,
            'role': role,
            'created_at': datetime.utcnow().isoformat(),
        }
        self.users.insert_one(dict(doc))
        return doc

    def upsert_admin_user(self, username: str, password_hash: str):
        existing = self.get_user_by_username(username)
        if existing:
            self.users.update_one(
                {'username': username},
                {'$set': {'password_hash': password_hash, 'role': 'admin'}},
            )
            return self.get_user_by_username(username)
        return self.create_user(username=username, password_hash=password_hash, role='admin')

    def delete_user_by_username(self, username: str):
        self.users.delete_one({'username': username})

    @staticmethod
    def user_to_dict(doc: dict):
        return {
            'id': doc['id'],
            'username': doc['username'],
            'role': doc.get('role', 'user'),
        }

    # ---------------- Complaints ----------------
    def create_complaint(self, user_id: int, username: str, category: str, description: str, location: str, photo_filename=None):
        complaint_id = self._next_id('complaints')
        doc = {
            'id': complaint_id,
            'category': category,
            'description': description,
            'location': location,
            'photo_filename': photo_filename,
            'status': 'Pending',
            'admin_remark': None,
            'timestamp': datetime.utcnow().isoformat(),
            'user_id': int(user_id),
            'username': username,
        }
        self.complaints.insert_one(dict(doc))
        return doc

    def get_user_complaints(self, user_id: int):
        return list(
            self.complaints.find({'user_id': int(user_id)}, {'_id': 0}).sort('timestamp', DESCENDING)
        )

    def get_all_complaints(self):
        return list(self.complaints.find({}, {'_id': 0}).sort('timestamp', DESCENDING))

    def update_complaint(self, complaint_id: int, updates: dict):
        if not updates:
            return self.complaints.find_one({'id': int(complaint_id)}, {'_id': 0})
        return self.complaints.find_one_and_update(
            {'id': int(complaint_id)},
            {'$set': updates},
            projection={'_id': 0},
            return_document=ReturnDocument.AFTER,
        )
