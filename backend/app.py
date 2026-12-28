import mimetypes
import os
import re
import secrets
from datetime import timedelta
from flask import Flask, Response, redirect, request, jsonify, send_from_directory
from flask_cors import CORS
from werkzeug.exceptions import HTTPException, MethodNotAllowed
from werkzeug.routing import Map
from werkzeug.security import check_password_hash
from flask_jwt_extended import (
    JWTManager,
    create_access_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
    verify_jwt_in_request,
)
from dotenv import load_dotenv

from store import InMemoryStore
from storage import (
    ALLOWED_EXTENSIONS,
    AttachmentStorage,
    INLINE_SAFE_EXTENSIONS,
    MAX_FILE_SIZE_BYTES,
    MAX_FILE_SIZE_ERROR,
    MIME_MAP,
    sign_attachment_url,
    verify_attachment_signature,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, '.env'))

app = Flask(__name__)
CORS(app, resources={r'/api/*': {'origins': '*'}})

_secret_key = (os.getenv('SECRET_KEY') or '').strip()
_jwt_secret_key = (os.getenv('JWT_SECRET_KEY') or '').strip()

if not _secret_key:
    _secret_key = secrets.token_hex(32)
    print('[security] INFO: SECRET_KEY not set; generated ephemeral random key for this process.')
if not _jwt_secret_key or len(_jwt_secret_key) < 32:
    if _jwt_secret_key:
        print('[security] WARNING: JWT_SECRET_KEY is shorter than 32 bytes; consider using a longer random secret.')
    else:
        _jwt_secret_key = secrets.token_hex(32)
        print('[security] INFO: JWT_SECRET_KEY not set; generated ephemeral random key for this process.')

app.config['SECRET_KEY'] = _secret_key
app.config['JWT_SECRET_KEY'] = _jwt_secret_key
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=12)
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
# Allow 100 MB file + 5 MB multipart/form-data envelope overhead; exact file size
# is enforced against MAX_FILE_SIZE_BYTES (100 MB) in AttachmentStorage.save_upload().
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE_BYTES + (5 * 1024 * 1024)

jwt = JWTManager(app)
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
attachment_storage = AttachmentStorage(app.config['UPLOAD_FOLDER'])

FRONTEND_FOLDER = os.path.abspath(os.path.join(BASE_DIR, '..', 'frontend'))

# ----------------- Validation & Upload Security Constants -----------------
ALLOWED_STATUSES = {'Pending', 'In Progress', 'Resolved'}
ALLOWED_CATEGORIES = {
    'Water Leakage',
    'Garbage Dumping',
    'Broken Streetlight',
    'Pothole',
    'Damaged Traffic Sign',
    'Drainage/Waterlogging',
    'Damaged Public Property',
    'Other',
}
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
CONTROL_CHAR_RE = re.compile(r'[\x00-\x1f\x7f]')


def _get_json_dict() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _clean_str(value, strip: bool = True):
    if not isinstance(value, str):
        return None
    if CONTROL_CHAR_RE.search(value.replace('\n', '').replace('\r', '').replace('\t', '')):
        return None
    return value.strip() if strip else value


def _serialize_complaint(complaint: dict) -> dict:
    """Attach expiring HMAC-signed view/download URLs for authorized viewers."""
    item = dict(complaint)
    att = item.get('attachment')
    if att and att.get('stored_filename'):
        att = dict(att)
        fname = att['stored_filename']
        orig = att.get('original_filename') or fname
        if att.get('storage_backend') == 's3':
            view_url = attachment_storage.presign_s3_url(fname, orig, download=False)
            dl_url = attachment_storage.presign_s3_url(fname, orig, download=True)
        else:
            view_url = sign_attachment_url(fname, app.config['SECRET_KEY'], download=False)
            dl_url = sign_attachment_url(fname, app.config['SECRET_KEY'], download=True)
        att['url'] = view_url
        att['download_url'] = dl_url
        item['attachment'] = att
    return item


# ----------------- Fixed Credentials & In-Memory Store (NO DATABASE) -----------------
store = InMemoryStore()

ADMIN_USERNAME = (os.getenv('ADMIN_USERNAME') or 'admin').strip()
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD') or ''

CITIZEN_USERNAME = (os.getenv('CITIZEN_USERNAME') or '').strip()
CITIZEN_PASSWORD = os.getenv('CITIZEN_PASSWORD') or ''

if ADMIN_PASSWORD:
    store.upsert_fixed_user(ADMIN_USERNAME, ADMIN_PASSWORD, role='admin')
    print(f"[auth] Fixed admin account '{ADMIN_USERNAME}' loaded from environment.")
else:
    print(
        "[auth] WARNING: ADMIN_PASSWORD is not set in environment variables. "
        "Admin login will be rejected until ADMIN_USERNAME and ADMIN_PASSWORD are configured."
    )

if CITIZEN_USERNAME and CITIZEN_PASSWORD:
    store.upsert_fixed_user(CITIZEN_USERNAME, CITIZEN_PASSWORD, role='user')
    print(f"[auth] Fixed citizen account '{CITIZEN_USERNAME}' loaded from environment.")

print('[store] Running in database-free in-memory mode (data resets on server restart).')


def _issue_token(user: dict) -> str:
    return create_access_token(
        identity=str(user['id']),
        additional_claims={'role': user['role'], 'username': user['username']},
    )


def _current_user_id():
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


def _require_admin_user():
    claims = get_jwt()
    if claims.get('role') != 'admin':
        return None
    user_id = _current_user_id()
    if user_id is None:
        return None
    user = store.get_user_by_id(user_id)
    if not user or user.get('role') != 'admin':
        return None
    return user


def _json_error(message: str, status: int):
    return jsonify({'success': False, 'message': message, 'error': message}), status


def _is_api_request() -> bool:
    return request.path.startswith('/api/')


# ----------------- Guaranteed JSON Error Handlers (Never HTML on /api/*) -----------------
@jwt.expired_token_loader
def handle_expired_token(_jwt_header, _jwt_payload):
    return _json_error('Session expired. Please sign in again.', 401)


@jwt.invalid_token_loader
def handle_invalid_token(_err):
    return _json_error('Invalid authentication token. Please sign in again.', 401)


@jwt.unauthorized_loader
def handle_missing_token(_err):
    return _json_error('Authentication required. Please sign in.', 401)


@jwt.revoked_token_loader
def handle_revoked_token(_jwt_header, _jwt_payload):
    return _json_error('Session has been logged out. Please sign in again.', 401)


@jwt.token_in_blocklist_loader
def check_token_revoked(_jwt_header, jwt_payload):
    return store.is_token_revoked(jwt_payload.get('jti', ''))


@app.errorhandler(404)
def handle_404(err):
    if _is_api_request():
        return _json_error(f'API endpoint not found: {request.path}', 404)
    return send_from_directory(FRONTEND_FOLDER, 'index.html'), 404


@app.errorhandler(405)
def handle_405(err):
    if _is_api_request():
        return _json_error(f'Method {request.method} not allowed on {request.path}', 405)
    return _json_error('Method not allowed', 405)


@app.errorhandler(413)
def handle_413(err):
    return _json_error(MAX_FILE_SIZE_ERROR, 413)


@app.errorhandler(HTTPException)
def handle_http_exception(err):
    if _is_api_request():
        return _json_error(err.description or err.name, err.code or 500)
    return err


@app.errorhandler(Exception)
def handle_unexpected_exception(err):
    app.logger.exception('Unhandled server error: %s', err)
    return _json_error('Internal server error', 500)


# ----------------- Health & Status Endpoints -----------------
@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({
        'status': 'ok',
        'storage': 'in-memory',
        'database': None,
        'adminConfigured': bool(ADMIN_PASSWORD),
        'persistent': False,
        'attachmentStorage': attachment_storage.backend,
        'maxUploadMB': 100,
    }), 200


@app.route('/api/db/status', methods=['GET'])
def db_status():
    return jsonify({
        'engine': 'none (in-memory)',
        'status': 'ready',
        'persistent': False,
    }), 200


# Ensure accurate static asset MIME types on Windows even if registry entries vary
mimetypes.add_type('text/css', '.css')
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('image/svg+xml', '.svg')
mimetypes.add_type('font/woff2', '.woff2')

# ----------------- Serve Frontend & Uploads -----------------
FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="14" fill="#080808"/>'
    '<rect x="3" y="3" width="58" height="58" rx="12" fill="none" stroke="#FF0000" stroke-width="3"/>'
    '<text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" '
    'fill="#FFFFFF" font-family="Arial, sans-serif" font-weight="800" font-size="26">CP</text>'
    '</svg>'
)


@app.after_request
def apply_asset_headers(response):
    path = request.path
    # Baseline security headers
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')

    if path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    elif path.endswith(('.css', '.js', '.svg', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.woff2', '.ico')):
        response.headers['Cache-Control'] = 'public, max-age=3600'
    elif path == '/' or path.endswith('.html'):
        response.headers['Cache-Control'] = 'no-cache'
    return response


@app.route('/favicon.ico')
def favicon():
    return Response(FAVICON_SVG, mimetype='image/svg+xml')


@app.route('/')
def serve_index():
    return send_from_directory(FRONTEND_FOLDER, 'index.html')


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    """Block direct unsigned access to private complaint attachments."""
    return _json_error('Authentication or valid signed URL required', 401)


@app.route('/api/attachments/<filename>', methods=['GET'])
def serve_attachment(filename):
    """Serve protected complaint attachments via expiring HMAC-signed URLs."""
    safe_name = os.path.basename(filename)
    if safe_name != filename or safe_name.startswith('.'):
        return _json_error('Not found', 404)
    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return _json_error('Not found', 404)

    expires = request.args.get('expires', '')
    sig = request.args.get('sig', '')
    ok, err_msg = verify_attachment_signature(safe_name, expires, sig, app.config['SECRET_KEY'])
    if not ok:
        return _json_error(err_msg, 403)

    meta = attachment_storage.get_metadata(safe_name) or {}
    download = request.args.get('download') == '1' or ext not in INLINE_SAFE_EXTENSIONS
    original_name = meta.get('original_filename') or safe_name

    if meta.get('storage_backend') == 's3':
        presigned = attachment_storage.presign_s3_url(safe_name, original_name, download=download)
        if not presigned:
            return _json_error('Storage unavailable', 503)
        return redirect(presigned, code=302)

    local_path = attachment_storage.get_local_path(safe_name)
    if not local_path:
        return _json_error('Attachment not found', 404)

    response = send_from_directory(
        app.config['UPLOAD_FOLDER'],
        safe_name,
        mimetype=meta.get('mime_type') or MIME_MAP.get(ext, 'application/octet-stream'),
        as_attachment=download,
        download_name=original_name,
        conditional=True,
    )
    response.headers['Cache-Control'] = 'private, max-age=300'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


# ----------------- Public Contact Endpoint (In-Memory) -----------------
@app.route('/api/contact', methods=['POST'])
def submit_contact():
    data = _get_json_dict()
    name = _clean_str(data.get('name'))
    email = _clean_str(data.get('email'))
    message = _clean_str(data.get('message'))

    if not name or not email or not message:
        return _json_error('All contact fields are required', 400)
    if len(name) > 100 or len(email) > 160 or len(message) > 2000:
        return _json_error('Contact input exceeds maximum allowed length', 400)
    if not EMAIL_RE.match(email):
        return _json_error('Please enter a valid email address', 400)

    saved = store.create_contact(name=name, email=email, message=message)
    return jsonify({
        'success': True,
        'message': 'Message received successfully',
        'contact': saved,
        'persistent': False,
    }), 201


# ----------------- Auth Endpoints -----------------
@app.route('/api/auth/register', methods=['POST'])
def register():
    """Registers a citizen account in memory (resets on server restart)."""
    data = _get_json_dict()
    username = _clean_str(data.get('username'))
    password = _clean_str(data.get('password'), strip=False)

    if not username or not password:
        return _json_error('Username and password are required', 400)
    if len(username) > 64:
        return _json_error('Username must be 64 characters or fewer', 400)
    if len(password) < 6:
        return _json_error('Password must be at least 6 characters', 400)
    if len(password) > 128:
        return _json_error('Password must be 128 characters or fewer', 400)

    if store.username_exists(username):
        return _json_error('Username already exists', 400)

    created = store.create_user(username, password, role='user')
    if not created:
        return _json_error('Username already exists', 400)

    return jsonify({
        'success': True,
        'message': 'Registration successful',
        'user': store.user_to_dict(created),
        'persistent': False,
    }), 201


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Citizen login endpoint — admin accounts must use /api/auth/admin/login."""
    data = _get_json_dict()
    username = _clean_str(data.get('username'))
    password = _clean_str(data.get('password'), strip=False)

    if not username or not password:
        return _json_error('Username and password are required', 400)

    user = store.get_user_by_username(username)
    if user and check_password_hash(user['password_hash'], password):
        if user.get('role') == 'admin':
            return _json_error('Please use the Admin Login portal', 403)
        return jsonify({
            'success': True,
            'message': 'Login successful',
            'token': _issue_token(user),
            'user': store.user_to_dict(user),
        }), 200

    return _json_error('Invalid username or password', 401)


@app.route('/api/auth/admin/login', methods=['POST'])
def admin_login():
    """Dedicated Admin-only login endpoint backed by ADMIN_USERNAME / ADMIN_PASSWORD env vars."""
    if not ADMIN_PASSWORD:
        return _json_error(
            'Admin credentials are not configured on the server. Set ADMIN_USERNAME and ADMIN_PASSWORD environment variables.',
            503,
        )

    data = _get_json_dict()
    username = _clean_str(data.get('username'))
    password = _clean_str(data.get('password'), strip=False)

    if not username or not password:
        return _json_error('Invalid admin credentials', 401)

    user = store.get_user_by_username(username)
    if not user or not check_password_hash(user['password_hash'], password):
        return _json_error('Invalid admin credentials', 401)
    if user.get('role') != 'admin':
        return _json_error('Admin privileges required', 403)

    return jsonify({
        'success': True,
        'message': 'Login successful',
        'token': _issue_token(user),
        'user': store.user_to_dict(user),
    }), 200


@app.route('/api/auth/me', methods=['GET'])
@jwt_required()
def auth_me():
    user_id = _current_user_id()
    user = store.get_user_by_id(user_id) if user_id is not None else None
    if not user:
        return _json_error('Session user not found. Please sign in again.', 401)
    return jsonify({
        'success': True,
        'user': store.user_to_dict(user),
    }), 200


@app.route('/api/auth/logout', methods=['POST'])
def logout():
    """Revokes the supplied Bearer token (if any) immediately on the server."""
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt()
        if claims and claims.get('jti'):
            store.revoke_token(claims['jti'], claims.get('exp'))
    except Exception:
        # Even if a token is missing/expired/invalid, logout completes cleanly
        pass
    return jsonify({'success': True, 'message': 'Logged out successfully'}), 200


# ----------------- User Endpoints -----------------
@app.route('/api/user/complaints', methods=['GET'])
@jwt_required()
def get_user_complaints():
    user_id = _current_user_id()
    user = store.get_user_by_id(user_id) if user_id is not None else None
    if not user:
        return _json_error('Unauthorized', 401)
    return jsonify([_serialize_complaint(c) for c in store.get_user_complaints(user_id)]), 200


@app.route('/api/user/complaints', methods=['POST'])
@jwt_required()
def submit_complaint():
    user_id = _current_user_id()
    user = store.get_user_by_id(user_id) if user_id is not None else None
    if not user:
        return _json_error('Unauthorized', 401)

    category = (request.form.get('category') or '').strip()
    description = (request.form.get('description') or '').strip()
    location = (request.form.get('location') or '').strip()

    if not category or not description or not location:
        return _json_error('Missing required fields', 400)
    if category not in ALLOWED_CATEGORIES:
        return _json_error('Invalid issue category', 400)
    if len(description) > 1000:
        return _json_error('Description must be 1000 characters or fewer', 400)
    if len(location) > 300:
        return _json_error('Location must be 300 characters or fewer', 400)

    # Accept either 'attachment' or legacy 'photo' form field
    file = request.files.get('attachment') or request.files.get('photo')
    attachment_meta = None
    photo_filename = None

    if file and file.filename:
        attachment_meta, err_msg, status_code = attachment_storage.save_upload(file)
        if err_msg:
            return _json_error(err_msg, status_code)
        if attachment_meta['kind'] == 'image':
            photo_filename = attachment_meta['stored_filename']

    created = store.create_complaint(
        user_id=user_id,
        username=user['username'],
        category=category,
        description=description,
        location=location,
        photo_filename=photo_filename,
        attachment=attachment_meta,
    )

    if attachment_meta:
        attachment_meta['complaint_id'] = created['id']
        attachment_storage.attach_complaint_id(attachment_meta['stored_filename'], created['id'])
        created = store.attach_metadata(created['id'], attachment_meta) or created

    return jsonify({
        'success': True,
        'message': 'Complaint submitted successfully',
        'complaint': _serialize_complaint(created),
    }), 201


# ----------------- Admin Endpoints -----------------
@app.route('/api/admin/complaints', methods=['GET'])
@jwt_required()
def get_all_complaints():
    if not _require_admin_user():
        return _json_error('Admin privileges required', 403)
    return jsonify([_serialize_complaint(c) for c in store.get_all_complaints()]), 200


@app.route('/api/admin/complaints/<int:complaint_id>', methods=['PUT'])
@jwt_required()
def update_complaint(complaint_id):
    if not _require_admin_user():
        return _json_error('Admin privileges required', 403)

    data = _get_json_dict()
    status = data.get('status') if 'status' in data else None
    admin_remark = data.get('admin_remark') if 'admin_remark' in data else None

    if status is not None and status not in ALLOWED_STATUSES:
        return _json_error('Invalid status value. Allowed: Pending, In Progress, Resolved', 400)
    if admin_remark is not None:
        cleaned_remark = _clean_str(admin_remark)
        if cleaned_remark is None:
            return _json_error('Official remark must be valid text', 400)
        admin_remark = cleaned_remark
        if len(admin_remark) > 1000:
            return _json_error('Official remark must be 1000 characters or fewer', 400)

    updated = store.update_complaint(
        complaint_id,
        status=status,
        admin_remark=admin_remark,
    )
    if not updated:
        return _json_error('Complaint not found', 404)
    return jsonify({'success': True, 'message': 'Complaint updated successfully', 'complaint': _serialize_complaint(updated)}), 200


@app.route('/api/admin/contacts', methods=['GET'])
@jwt_required()
def get_all_contacts():
    if not _require_admin_user():
        return _json_error('Admin privileges required', 403)
    return jsonify(store.get_all_contacts()), 200


# ----------------- Catch-all Static Files -----------------
_API_ONLY_MAP = Map([
    rule.empty() for rule in app.url_map.iter_rules()
    if rule.rule.startswith('/api/')
])


@app.route('/<path:filename>')
def serve_static(filename):
    # Never serve HTML for unknown /api/* paths; return 405 JSON if another method matches
    if filename.startswith('api/') or filename == 'api':
        adapter = _API_ONLY_MAP.bind('')
        try:
            adapter.match('/' + filename, method=request.method)
        except MethodNotAllowed:
            return _json_error(f'Method {request.method} not allowed on /{filename}', 405)
        except Exception:
            pass
        return _json_error(f'API endpoint not found: /{filename}', 404)

    # Block dotfiles and path traversal attempts
    parts = [p for p in filename.replace('\\', '/').split('/') if p]
    if any(p.startswith('.') or p == '..' for p in parts):
        return _json_error('Not found', 404)

    file_path = os.path.realpath(os.path.join(FRONTEND_FOLDER, *parts))
    frontend_real = os.path.realpath(FRONTEND_FOLDER)
    if os.path.commonpath([frontend_real, file_path]) != frontend_real:
        return _json_error('Not found', 404)

    if os.path.isfile(file_path):
        rel_path = os.path.relpath(file_path, frontend_real).replace('\\', '/')
        return send_from_directory(FRONTEND_FOLDER, rel_path)
    return _json_error('Not found', 404)


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    host = os.getenv('HOST', '0.0.0.0' if os.getenv('PORT') else '127.0.0.1')
    debug = os.getenv('FLASK_DEBUG', 'false').lower() == 'true'
    if not debug:
        try:
            from waitress import serve
            print(f'[server] Serving CivicPulse with Waitress (HTTP/1.1 keep-alive, max 100 MB upload) at http://{host}:{port}')
            serve(
                app,
                host=host,
                port=port,
                threads=8,
                connection_limit=256,
                max_request_body_size=MAX_FILE_SIZE_BYTES + (5 * 1024 * 1024),
                channel_timeout=300,
            )
            raise SystemExit(0)
        except ImportError:
            pass
    app.run(debug=debug, host=host, port=port, threaded=True)
