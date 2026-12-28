"""
CivicPulse Pluggable Attachment Storage & File Validation Module.

NO MongoDB and NO Base64 database storage.
Supports:
  - Default 'local' filesystem storage (backend/uploads/) with streaming writes
    and JSON metadata persistence (backend/uploads/metadata.json).
  - Optional 's3' compatible persistent object storage (AWS S3, Cloudflare R2,
    Backblaze B2, MinIO) when STORAGE_BACKEND=s3 and credentials are set via
    environment variables (never exposed to frontend code).
"""
import hashlib
import hmac
import json
import os
import re
import time
import uuid
import zipfile
from datetime import datetime, timezone
from threading import Lock

MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB (104,857,600 bytes)
MAX_FILE_SIZE_ERROR = (
    'File size exceeds the maximum allowed limit of 100 MB. Please select a smaller file.'
)

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.heic'}
DOCUMENT_EXTENSIONS = {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.txt'}
VIDEO_EXTENSIONS = {'.mp4', '.mov', '.webm'}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | DOCUMENT_EXTENSIONS | VIDEO_EXTENSIONS

# Extensions allowed to display inline; others always download as attachment
INLINE_SAFE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.mp4', '.mov', '.webm', '.pdf'}

MIME_MAP = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.heic': 'image/heic',
    '.pdf': 'application/pdf',
    '.doc': 'application/msword',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.xls': 'application/vnd.ms-excel',
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.txt': 'text/plain; charset=utf-8',
    '.mp4': 'video/mp4',
    '.mov': 'video/quicktime',
    '.webm': 'video/webm',
}

CONTROL_CHARS = re.compile(r'[\x00-\x1f\x7f]')
_STREAM_CHUNK = 1024 * 1024  # 1 MB streaming buffer

HEIC_BRANDS = {
    b'heic', b'heix', b'hevc', b'hevx', b'heim', b'heis', b'hevm', b'hevs',
    b'mif1', b'msf1', b'heif',
}
MP4_BRANDS = {
    b'isom', b'iso2', b'iso3', b'iso4', b'iso5', b'iso6',
    b'mp41', b'mp42', b'avc1', b'M4V ', b'M4A ', b'dash', b'f4v ', b'3gp4', b'3gp5', b'qt  ',
}
MOV_ATOMS = {b'ftyp', b'moov', b'mdat', b'wide', b'free', b'skip', b'pnot'}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def sanitize_original_name(name: str) -> str:
    """Keep a readable display name without path traversal or control chars."""
    base = os.path.basename((name or '').replace('\\', '/'))
    base = CONTROL_CHARS.sub('', base).strip()
    if not base:
        return 'attachment'
    if len(base) > 180:
        stem, ext = os.path.splitext(base)
        base = stem[:180 - len(ext)] + ext
    return base


def get_file_kind(ext: str) -> str:
    if ext in IMAGE_EXTENSIONS:
        return 'image'
    if ext in VIDEO_EXTENSIONS:
        return 'video'
    return 'document'


def validate_magic_bytes(header: bytes, ext: str, file_path: str = None) -> bool:
    """Verify actual binary signature matches the declared extension."""
    if not header:
        return False

    if ext in ('.jpg', '.jpeg'):
        return header.startswith(b'\xff\xd8\xff')

    if ext == '.png':
        return header.startswith(b'\x89PNG\r\n\x1a\n')

    if ext == '.webp':
        return len(header) >= 12 and header[:4] == b'RIFF' and header[8:12] == b'WEBP'

    if ext == '.heic':
        return len(header) >= 12 and header[4:8] == b'ftyp' and header[8:12].lower() in HEIC_BRANDS

    if ext == '.pdf':
        return header.startswith(b'%PDF-')

    if ext in ('.doc', '.xls'):
        return header.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')

    if ext in ('.docx', '.xlsx'):
        if not header.startswith((b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08')):
            return False
        if file_path and os.path.isfile(file_path):
            try:
                with zipfile.ZipFile(file_path, 'r') as zf:
                    names = set(zf.namelist())
                    if ext == '.docx':
                        return '[Content_Types].xml' in names or any(n.startswith('word/') for n in names)
                    return '[Content_Types].xml' in names or any(n.startswith('xl/') for n in names)
            except Exception:
                return False
        return True

    if ext == '.txt':
        if b'\x00' in header:
            return False
        try:
            header.decode('utf-8')
        except UnicodeDecodeError:
            try:
                header.decode('latin-1')
            except Exception:
                return False
        return True

    if ext == '.mp4':
        return len(header) >= 12 and header[4:8] == b'ftyp' and header[8:12] in MP4_BRANDS

    if ext == '.mov':
        if len(header) >= 8 and header[4:8] in MOV_ATOMS:
            return True
        return False

    if ext == '.webm':
        return header.startswith(b'\x1a\x45\xdf\xa3')

    return False


def sign_attachment_url(stored_filename: str, secret_key: str, ttl_seconds: int = 7200, download: bool = False) -> str:
    """Create a tamper-proof, expiring HMAC-SHA256 URL for protected attachments."""
    expires = int(time.time()) + ttl_seconds
    payload = f'{stored_filename}:{expires}'.encode('utf-8')
    sig = hmac.new(secret_key.encode('utf-8'), payload, hashlib.sha256).hexdigest()
    suffix = '&download=1' if download else ''
    return f'/api/attachments/{stored_filename}?expires={expires}&sig={sig}{suffix}'


def verify_attachment_signature(stored_filename: str, expires_raw: str, sig: str, secret_key: str) -> tuple[bool, str]:
    if not expires_raw or not sig:
        return False, 'Authentication or valid signed URL required'
    try:
        expires = int(expires_raw)
    except (TypeError, ValueError):
        return False, 'Invalid attachment signature'
    if expires < int(time.time()):
        return False, 'Attachment link has expired. Please refresh your dashboard.'
    payload = f'{stored_filename}:{expires}'.encode('utf-8')
    expected = hmac.new(secret_key.encode('utf-8'), payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return False, 'Invalid attachment signature'
    return True, ''


class AttachmentStorage:
    """Streams uploads safely to local disk (default) or optional S3-compatible bucket."""

    def __init__(self, upload_folder: str):
        self.upload_folder = upload_folder
        os.makedirs(self.upload_folder, exist_ok=True)
        self.meta_path = os.path.join(self.upload_folder, 'metadata.json')
        self._meta_lock = Lock()
        self.backend = (os.getenv('STORAGE_BACKEND') or 'local').strip().lower()
        self._s3_bucket = (os.getenv('S3_BUCKET') or '').strip()
        self._s3_client = None

        if self.backend == 's3':
            if not self._s3_bucket:
                print('[storage] WARNING: STORAGE_BACKEND=s3 set without S3_BUCKET. Falling back to local storage.')
                self.backend = 'local'
            else:
                try:
                    import boto3
                    kwargs = {'region_name': os.getenv('S3_REGION') or 'auto'}
                    endpoint = (os.getenv('S3_ENDPOINT_URL') or '').strip()
                    if endpoint:
                        kwargs['endpoint_url'] = endpoint
                    ak = (os.getenv('S3_ACCESS_KEY_ID') or '').strip()
                    sk = (os.getenv('S3_SECRET_ACCESS_KEY') or '').strip()
                    if ak and sk:
                        kwargs['aws_access_key_id'] = ak
                        kwargs['aws_secret_access_key'] = sk
                    self._s3_client = boto3.client('s3', **kwargs)
                    print(f"[storage] Using S3-compatible persistent storage bucket '{self._s3_bucket}'.")
                except ImportError:
                    print('[storage] WARNING: boto3 not installed. Falling back to local storage.')
                    self.backend = 'local'

        if self.backend == 'local':
            print(f'[storage] Using local filesystem storage at {self.upload_folder} (max 100 MB/file).')

    def _load_meta_unlocked(self) -> dict:
        if not os.path.isfile(self.meta_path):
            return {}
        try:
            with open(self.meta_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_meta_record(self, record: dict):
        with self._meta_lock:
            all_meta = self._load_meta_unlocked()
            all_meta[record['stored_filename']] = record
            tmp_path = self.meta_path + '.tmp'
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(all_meta, f, indent=2)
            os.replace(tmp_path, self.meta_path)

    def get_metadata(self, stored_filename: str):
        with self._meta_lock:
            return self._load_meta_unlocked().get(stored_filename)

    def save_upload(self, file_storage, complaint_id: int = None) -> tuple[dict | None, str | None, int]:
        """
        Stream, enforce 100 MB limit, validate extension & magic bytes, and persist.
        Returns (metadata_dict, error_message, http_status).
        """
        original_name = sanitize_original_name(file_storage.filename)
        ext = os.path.splitext(original_name)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            return (
                None,
                'Unsupported file type. Allowed: JPG, JPEG, PNG, WEBP, HEIC, PDF, DOC, DOCX, XLS, XLSX, TXT, MP4, MOV, WEBM.',
                400,
            )

        stored_filename = f'{int(time.time())}_{uuid.uuid4().hex[:12]}{ext}'
        temp_path = os.path.join(self.upload_folder, stored_filename)
        total_bytes = 0
        header = b''

        try:
            with open(temp_path, 'wb') as out:
                while True:
                    chunk = file_storage.stream.read(_STREAM_CHUNK)
                    if not chunk:
                        break
                    if len(header) < 4096:
                        need = 4096 - len(header)
                        header += chunk[:need]
                    total_bytes += len(chunk)
                    if total_bytes > MAX_FILE_SIZE_BYTES:
                        raise OverflowError(MAX_FILE_SIZE_ERROR)
                    out.write(chunk)

            if total_bytes == 0:
                self._remove_quietly(temp_path)
                return None, 'Uploaded file is empty.', 400

            if not validate_magic_bytes(header, ext, file_path=temp_path):
                self._remove_quietly(temp_path)
                return None, 'File content does not match its extension or appears unsafe.', 400

            mime_type = MIME_MAP.get(ext, 'application/octet-stream')
            storage_used = 'local'
            if self.backend == 's3' and self._s3_client is not None:
                self._s3_client.upload_file(
                    temp_path,
                    self._s3_bucket,
                    f'complaints/{stored_filename}',
                    ExtraArgs={'ContentType': mime_type},
                )
                self._remove_quietly(temp_path)
                storage_used = 's3'

            record = {
                'id': uuid.uuid4().hex[:12],
                'stored_filename': stored_filename,
                'original_filename': original_name,
                'size': total_bytes,
                'mime_type': mime_type,
                'extension': ext,
                'kind': get_file_kind(ext),
                'uploaded_at': utc_now_iso(),
                'complaint_id': complaint_id,
                'storage_backend': storage_used,
            }
            self._save_meta_record(record)
            return record, None, 200

        except OverflowError:
            self._remove_quietly(temp_path)
            return None, MAX_FILE_SIZE_ERROR, 413
        except Exception as exc:
            self._remove_quietly(temp_path)
            return None, f'Failed to store uploaded file: {exc}', 500

    def attach_complaint_id(self, stored_filename: str, complaint_id: int):
        with self._meta_lock:
            all_meta = self._load_meta_unlocked()
            if stored_filename in all_meta:
                all_meta[stored_filename]['complaint_id'] = int(complaint_id)
                tmp_path = self.meta_path + '.tmp'
                with open(tmp_path, 'w', encoding='utf-8') as f:
                    json.dump(all_meta, f, indent=2)
                os.replace(tmp_path, self.meta_path)

    def get_local_path(self, stored_filename: str) -> str | None:
        safe = os.path.basename(stored_filename)
        if safe != stored_filename or safe.startswith('.'):
            return None
        path = os.path.realpath(os.path.join(self.upload_folder, safe))
        root = os.path.realpath(self.upload_folder)
        if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
            return None
        return path

    def delete_file(self, stored_filename: str):
        if not stored_filename:
            return
        local_path = self.get_local_path(stored_filename)
        if local_path:
            self._remove_quietly(local_path)
        if self.backend == 's3' and self._s3_client is not None:
            try:
                self._s3_client.delete_object(Bucket=self._s3_bucket, Key=f'complaints/{stored_filename}')
            except Exception:
                pass

    def presign_s3_url(self, stored_filename: str, original_name: str, download: bool = False, ttl_seconds: int = 7200) -> str | None:
        if self.backend != 's3' or self._s3_client is None:
            return None
        params = {'Bucket': self._s3_bucket, 'Key': f'complaints/{stored_filename}'}
        if download:
            params['ResponseContentDisposition'] = f'attachment; filename="{original_name}"'
        return self._s3_client.generate_presigned_url('get_object', Params=params, ExpiresIn=ttl_seconds)

    @staticmethod
    def _remove_quietly(path: str):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
