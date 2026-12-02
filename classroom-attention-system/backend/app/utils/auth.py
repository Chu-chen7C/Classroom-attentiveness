import jwt
import bcrypt
import secrets
from datetime import datetime, timedelta
from functools import wraps
from typing import Optional
from flask import request, jsonify, g
from app.config import Config


def hash_password(password: str) -> str:
    """
    使用 bcrypt 哈希密码
    bcrypt 包含自动加盐功能，比 SHA256 更安全
    """
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(password: str, hashed: str) -> bool:
    """
    验证密码是否匹配
    """
    try:
        return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))
    except Exception:
        return False


def generate_token(user_id: int, username: str, role: str, expires_hours: Optional[int] = None) -> str:
    hours = int(expires_hours) if expires_hours else int(Config.JWT_EXPIRATION_HOURS)
    payload = {
        'user_id': user_id,
        'username': username,
        'role': role,
        'exp': datetime.utcnow() + timedelta(hours=hours),
        'iat': datetime.utcnow()
    }
    return jwt.encode(payload, Config.JWT_SECRET_KEY, algorithm='HS256')


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, Config.JWT_SECRET_KEY, algorithms=['HS256'])
    except jwt.ExpiredSignatureError:
        return {'error': 'Token已过期'}
    except jwt.InvalidTokenError:
        return {'error': '无效的Token'}


def issue_csrf_token() -> str:
    # Double-submit cookie pattern: cookie + matching header.
    return secrets.token_urlsafe(32)


def _get_bearer_token_from_header():
    auth_header = request.headers.get('Authorization')
    if auth_header and auth_header.startswith('Bearer '):
        return auth_header.split(' ')[1]
    return None


def get_access_token_from_request():
    cookie_name = getattr(Config, 'AUTH_COOKIE_NAME', 'access_token')
    token = request.cookies.get(cookie_name)
    if token:
        return token
    # Backward compatibility during frontend migration
    return _get_bearer_token_from_header()


def csrf_check() -> bool:
    unsafe = request.method in ('POST', 'PUT', 'PATCH', 'DELETE')
    if not unsafe:
        return True

    path = request.path or ''
    exempt_prefixes = (
        '/api/auth/login',
        '/api/auth/register',
        '/api/auth/logout',
        '/api/auth/csrf',
    )
    exempt_exact = (
        '/api/health',
        '/api/face/health',
    )
    if path in exempt_exact or any(path.startswith(p) for p in exempt_prefixes):
        return True

    csrf_cookie_name = getattr(Config, 'CSRF_COOKIE_NAME', 'csrf_token')
    csrf_cookie = request.cookies.get(csrf_cookie_name)
    csrf_header = request.headers.get('X-CSRF-Token') or request.headers.get('X-CSRFToken')
    if not csrf_cookie or not csrf_header:
        return False
    return secrets.compare_digest(str(csrf_cookie), str(csrf_header))


def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = get_access_token_from_request()
        if not token:
            return jsonify({'error': '缺少认证Token', 'code': 401}), 401
        decoded = decode_token(token)
        if 'error' in decoded:
            return jsonify(decoded), 401
        if not csrf_check():
            return jsonify({'error': 'CSRF token missing or invalid', 'code': 403}), 403
        g.current_user = decoded
        return f(*args, **kwargs)
    return decorated


def teacher_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = get_access_token_from_request()
        if not token:
            return jsonify({'error': '缺少认证Token', 'code': 401}), 401
        decoded = decode_token(token)
        if 'error' in decoded:
            return jsonify(decoded), 401
        if decoded.get('role') != 'teacher':
            return jsonify({'error': '需要教师权限', 'code': 403}), 403
        if not csrf_check():
            return jsonify({'error': 'CSRF token missing or invalid', 'code': 403}), 403
        g.current_user = decoded
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = get_access_token_from_request()
        if not token:
            return jsonify({'error': '缺少认证Token', 'code': 401}), 401
        decoded = decode_token(token)
        if 'error' in decoded:
            return jsonify(decoded), 401
        if decoded.get('role') != 'admin':
            return jsonify({'error': '需要系统管理员权限', 'code': 403}), 403
        if not csrf_check():
            return jsonify({'error': 'CSRF token missing or invalid', 'code': 403}), 403
        g.current_user = decoded
        return f(*args, **kwargs)
    return decorated
