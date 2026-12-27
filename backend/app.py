import os
import time
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from dotenv import load_dotenv

from models import db, User, Complaint

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, '.env'))

app = Flask(__name__)
CORS(app)  # Enable CORS for all routes

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'supersecretkey-cprw-secure-token-2026')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///cpr.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB max

# JWT config (ensure 32+ bytes key for RFC 7518 compliance)
app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY', 'jwt-super-secret-key-cprw-32bytes-long!')
jwt = JWTManager(app)

db.init_app(app)
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

FRONTEND_FOLDER = os.path.abspath(os.path.join(BASE_DIR, '..', 'frontend'))

# ----------------- Database Selection (MongoDB Atlas with SQLite Fallback) -----------------
mongo_store = None
mongo_error = None
MONGODB_URI = (os.getenv('MONGODB_URI') or '').strip()


ADMIN_USERNAME = (os.getenv('ADMIN_USERNAME') or 'admin').strip()
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD') or 'admin123'


def _is_real_mongo_uri(uri: str) -> bool:
    if not uri:
        return False
    placeholders = ('<db_password>', '<password>', '<username>', '<cluster>')
    return not any(p in uri for p in placeholders)


def init_db():
    global mongo_store, mongo_error
    if _is_real_mongo_uri(MONGODB_URI):
        try:
            from mongo_store import MongoStore
            mongo_store = MongoStore(MONGODB_URI)
            mongo_error = None
            mongo_store.upsert_admin_user(
                username=ADMIN_USERNAME,
                password_hash=generate_password_hash(ADMIN_PASSWORD),
            )
            # Remove legacy default admin account when replaced by a custom ADMIN_USERNAME
            if ADMIN_USERNAME != 'admin':
                mongo_store.delete_user_by_username('admin')
            print(f"[database] Admin account '{ADMIN_USERNAME}' synced in MongoDB Atlas.")
            print(f"[database] Connected to MongoDB Atlas database '{mongo_store.db.name}'.")
            return
        except Exception as exc:
            mongo_store = None
            mongo_error = str(exc)
            print(f'[database] MongoDB Atlas connection failed ({exc}). Falling back to local SQLite.')
    else:
        if MONGODB_URI:
            mongo_error = 'MONGODB_URI still contains <db_password> placeholder in backend/.env'
            print('[database] MONGODB_URI still has placeholder <db_password>. Using local SQLite until replaced.')

    with app.app_context():
        os.makedirs(app.instance_path, exist_ok=True)
        db.create_all()
        existing_admin = User.query.filter_by(username=ADMIN_USERNAME).first()
        if existing_admin:
            existing_admin.password_hash = generate_password_hash(ADMIN_PASSWORD)
            existing_admin.role = 'admin'
        else:
            db.session.add(User(
                username=ADMIN_USERNAME,
                password_hash=generate_password_hash(ADMIN_PASSWORD),
                role='admin',
            ))
        if ADMIN_USERNAME != 'admin':
            old_admin = User.query.filter_by(username='admin').first()
            if old_admin:
                db.session.delete(old_admin)
        db.session.commit()
        print(f"[database] Admin account '{ADMIN_USERNAME}' synced in SQLite.")


init_db()


# ----------------- Database Status Endpoint -----------------
@app.route('/api/db/status', methods=['GET'])
def db_status():
    return jsonify({
        'engine': 'mongodb' if mongo_store is not None else 'sqlite',
        'mongoConfigured': _is_real_mongo_uri(MONGODB_URI),
        'mongoConnected': mongo_store is not None,
        'mongoError': None if mongo_store is not None else mongo_error,
    }), 200


# ----------------- Serve Frontend & Uploads -----------------
@app.route('/')
def serve_index():
    return send_from_directory(FRONTEND_FOLDER, 'index.html')


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# ----------------- Auth Endpoints -----------------
@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.json or {}
    username = (data.get('username') or '').strip()
    password = data.get('password')

    if not username or not password:
        return jsonify({'error': 'Username and password are required'}), 400
    if len(password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters'}), 400

    if mongo_store is not None:
        if mongo_store.get_user_by_username(username):
            return jsonify({'error': 'Username already exists'}), 400
        mongo_store.create_user(username, generate_password_hash(password), role='user')
        return jsonify({'message': 'Registration successful'}), 201

    if User.query.filter_by(username=username).first():
        return jsonify({'error': 'Username already exists'}), 400

    hashed_pw = generate_password_hash(password)
    new_user = User(username=username, password_hash=hashed_pw)
    db.session.add(new_user)
    db.session.commit()
    return jsonify({'message': 'Registration successful'}), 201


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Citizen login endpoint — admin accounts must use /api/auth/admin/login."""
    data = request.json or {}
    username = (data.get('username') or '').strip()
    password = data.get('password')

    if mongo_store is not None:
        user = mongo_store.get_user_by_username(username)
        if user and check_password_hash(user['password_hash'], password):
            if user.get('role') == 'admin':
                return jsonify({'error': 'Please use the Admin Login portal'}), 403
            access_token = create_access_token(identity=str(user['id']))
            return jsonify({
                'message': 'Login successful',
                'token': access_token,
                'user': mongo_store.user_to_dict(user),
            }), 200
        return jsonify({'error': 'Invalid username or password'}), 401

    user = User.query.filter_by(username=username).first()
    if user and check_password_hash(user.password_hash, password):
        if user.role == 'admin':
            return jsonify({'error': 'Please use the Admin Login portal'}), 403
        access_token = create_access_token(identity=str(user.id))
        return jsonify({
            'message': 'Login successful',
            'token': access_token,
            'user': user.to_dict(),
        }), 200
    return jsonify({'error': 'Invalid username or password'}), 401


@app.route('/api/auth/admin/login', methods=['POST'])
def admin_login():
    """Dedicated Admin-only login endpoint."""
    data = request.json or {}
    username = (data.get('username') or '').strip()
    password = data.get('password')

    if mongo_store is not None:
        user = mongo_store.get_user_by_username(username)
        if not user or not check_password_hash(user['password_hash'], password):
            return jsonify({'error': 'Invalid admin credentials'}), 401
        if user.get('role') != 'admin':
            return jsonify({'error': 'Admin privileges required'}), 403
        access_token = create_access_token(identity=str(user['id']))
        return jsonify({
            'message': 'Login successful',
            'token': access_token,
            'user': mongo_store.user_to_dict(user),
        }), 200

    user = User.query.filter_by(username=username).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({'error': 'Invalid admin credentials'}), 401
    if user.role != 'admin':
        return jsonify({'error': 'Admin privileges required'}), 403
    access_token = create_access_token(identity=str(user.id))
    return jsonify({
        'message': 'Login successful',
        'token': access_token,
        'user': user.to_dict(),
    }), 200


# ----------------- User Endpoints -----------------
@app.route('/api/user/complaints', methods=['GET'])
@jwt_required()
def get_user_complaints():
    user_id = int(get_jwt_identity())
    if mongo_store is not None:
        return jsonify(mongo_store.get_user_complaints(user_id)), 200

    complaints = Complaint.query.filter_by(user_id=user_id).order_by(Complaint.timestamp.desc()).all()
    return jsonify([c.to_dict() for c in complaints]), 200


@app.route('/api/user/complaints', methods=['POST'])
@jwt_required()
def submit_complaint():
    user_id = int(get_jwt_identity())

    category = request.form.get('category')
    description = request.form.get('description')
    location = request.form.get('location')

    if not category or not description or not location:
        return jsonify({'error': 'Missing required fields'}), 400

    photo_filename = None
    if 'photo' in request.files:
        file = request.files['photo']
        if file.filename != '':
            filename = secure_filename(file.filename)
            filename = f"{int(time.time())}_{filename}"
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            photo_filename = filename

    if mongo_store is not None:
        user = mongo_store.get_user_by_id(user_id)
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        created = mongo_store.create_complaint(
            user_id=user_id,
            username=user['username'],
            category=category,
            description=description,
            location=location,
            photo_filename=photo_filename,
        )
        return jsonify({'message': 'Complaint submitted successfully', 'complaint': created}), 201

    new_complaint = Complaint(
        category=category,
        description=description,
        location=location,
        photo_filename=photo_filename,
        user_id=user_id,
    )
    db.session.add(new_complaint)
    db.session.commit()
    return jsonify({'message': 'Complaint submitted successfully', 'complaint': new_complaint.to_dict()}), 201


# ----------------- Admin Endpoints -----------------
@app.route('/api/admin/complaints', methods=['GET'])
@jwt_required()
def get_all_complaints():
    user_id = int(get_jwt_identity())

    if mongo_store is not None:
        user = mongo_store.get_user_by_id(user_id)
        if not user or user.get('role') != 'admin':
            return jsonify({'error': 'Unauthorized'}), 403
        return jsonify(mongo_store.get_all_complaints()), 200

    user = db.session.get(User, user_id)
    if not user or user.role != 'admin':
        return jsonify({'error': 'Unauthorized'}), 403

    complaints = Complaint.query.order_by(Complaint.timestamp.desc()).all()
    return jsonify([c.to_dict() for c in complaints]), 200


@app.route('/api/admin/complaints/<int:complaint_id>', methods=['PUT'])
@jwt_required()
def update_complaint(complaint_id):
    user_id = int(get_jwt_identity())
    data = request.json or {}

    if mongo_store is not None:
        user = mongo_store.get_user_by_id(user_id)
        if not user or user.get('role') != 'admin':
            return jsonify({'error': 'Unauthorized'}), 403
        updates = {}
        if 'status' in data:
            updates['status'] = data['status']
        if 'admin_remark' in data:
            updates['admin_remark'] = data['admin_remark']
        updated = mongo_store.update_complaint(complaint_id, updates)
        if not updated:
            return jsonify({'error': 'Complaint not found'}), 404
        return jsonify({'message': 'Complaint updated successfully', 'complaint': updated}), 200

    user = db.session.get(User, user_id)
    if not user or user.role != 'admin':
        return jsonify({'error': 'Unauthorized'}), 403

    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        return jsonify({'error': 'Complaint not found'}), 404

    if 'status' in data:
        complaint.status = data['status']
    if 'admin_remark' in data:
        complaint.admin_remark = data['admin_remark']

    db.session.commit()
    return jsonify({'message': 'Complaint updated successfully', 'complaint': complaint.to_dict()}), 200


# ----------------- Catch-all Static Files -----------------
@app.route('/<path:filename>')
def serve_static(filename):
    file_path = os.path.join(FRONTEND_FOLDER, filename)
    if os.path.isfile(file_path):
        return send_from_directory(FRONTEND_FOLDER, filename)
    return jsonify({'error': 'Not found'}), 404


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    host = os.getenv('HOST', '0.0.0.0' if os.getenv('PORT') else '127.0.0.1')
    debug = os.getenv('FLASK_DEBUG', 'false').lower() == 'true'
    app.run(debug=debug, host=host, port=port)
