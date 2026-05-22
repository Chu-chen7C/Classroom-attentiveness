from flask import Blueprint, request, jsonify, make_response, g
from app.database import execute_query, execute_one, execute_insert, execute_update
from app.utils.auth import hash_password, verify_password, generate_token, token_required, issue_csrf_token
import hashlib
import json
import time
import uuid
from app.config import Config

auth_bp = Blueprint('auth', __name__)
DEBUG_LOG_PATH = 'D:/专注度/debug-729d2b.log'


def _agent_log(hypothesis_id: str, location: str, message: str, data: dict):
    try:
        payload = {
            'sessionId': '729d2b',
            'runId': 'login-debug-1',
            'hypothesisId': hypothesis_id,
            'id': f"log_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}",
            'location': location,
            'message': message,
            'data': data,
            'timestamp': int(time.time() * 1000),
        }
        with open(DEBUG_LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(json.dumps(payload, ensure_ascii=False) + '\n')
    except Exception:
        pass


def _check_password(password: str, stored_hash: str) -> bool:
    if stored_hash.startswith('$2b$') or stored_hash.startswith('$2a$'):
        return verify_password(password, stored_hash)
    sha256_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()
    return sha256_hash == stored_hash


@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json(force=True)
    # #region agent log
    _agent_log('H3', 'auth.py:login:start', 'login endpoint called', {
        'contentType': request.content_type,
        'hasDataDict': isinstance(data, dict),
        'hasUsername': bool((data or {}).get('username')) if isinstance(data, dict) else False,
        'passwordLength': len((data or {}).get('password', '')) if isinstance(data, dict) and isinstance((data or {}).get('password', ''), str) else 0,
    })
    # #endregion

    if not isinstance(data, dict):
        return jsonify({'error': '无效的请求数据', 'code': 400}), 400

    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username or not password:
        return jsonify({'error': '用户名和密码不能为空', 'code': 400}), 400

    user = execute_one(
        "SELECT id, username, real_name, role, password_hash FROM Users WHERE username = ?",
        (username,)
    )
    # #region agent log
    _agent_log('H4', 'auth.py:login:userQuery', 'user query completed', {
        'usernameLength': len(username),
        'userFound': bool(user),
    })
    # #endregion

    if not user:
        return jsonify({'error': '用户名或密码错误', 'code': 401}), 401

    # 测试密码验证
    password_check_result = _check_password(password, user['password_hash'])
    # #region agent log
    _agent_log('H4', 'auth.py:login:passwordCheck', 'password check completed', {
        'userFound': True,
        'passwordMatch': bool(password_check_result),
        'userRole': user.get('role'),
    })
    # #endregion

    if not password_check_result:
        return jsonify({'error': '用户名或密码错误', 'code': 401}), 401

    token = generate_token(user['id'], user['username'], user['role'])
    csrf_token = issue_csrf_token()

    execute_update(
        "UPDATE Users SET last_login = GETDATE() WHERE id = ?",
        (user['id'],)
    )

    resp = make_response(jsonify({
        'message': '登录成功',
        'user': {
            'id': str(user['id']),
            'username': user['username'],
            'realName': user['real_name'],
            'role': user['role']
        }
    }))

    cookie_domain = getattr(Config, 'COOKIE_DOMAIN', None) or None
    cookie_path = getattr(Config, 'COOKIE_PATH', '/') or '/'
    same_site = getattr(Config, 'COOKIE_SAMESITE', 'Lax') or 'Lax'
    secure = bool(getattr(Config, 'COOKIE_SECURE', False))
    max_age = int(getattr(Config, 'JWT_EXPIRATION_HOURS', 24)) * 3600

    resp.set_cookie(
        getattr(Config, 'AUTH_COOKIE_NAME', 'access_token'),
        token,
        httponly=True,
        secure=secure,
        samesite=same_site,
        domain=cookie_domain,
        path=cookie_path,
        max_age=max_age,
    )
    resp.set_cookie(
        getattr(Config, 'CSRF_COOKIE_NAME', 'csrf_token'),
        csrf_token,
        httponly=False,
        secure=secure,
        samesite=same_site,
        domain=cookie_domain,
        path=cookie_path,
        max_age=max_age,
    )
    # #region agent log
    _agent_log('H5', 'auth.py:login:success', 'login response ready', {
        'userId': str(user['id']),
        'role': user['role'],
        'cookieSecure': secure,
        'cookieSameSite': same_site,
    })
    # #endregion
    return resp


@auth_bp.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    required_fields = ['username', 'password', 'realName', 'role']

    for field in required_fields:
        if not data.get(field):
            return jsonify({'error': f'{field} 不能为空', 'code': 400}), 400

    if data['role'] not in ['teacher', 'student']:
        return jsonify({'error': '角色必须是 teacher 或 student', 'code': 400}), 400

    existing = execute_one(
        "SELECT id FROM Users WHERE username = ?",
        (data['username'].strip(),)
    )
    if existing:
        return jsonify({'error': '用户名已存在', 'code': 409}), 409

    user_id = execute_insert(
        """INSERT INTO Users (username, password_hash, real_name, role, email, phone, student_id)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            data['username'].strip(),
            hash_password(data['password']),
            data['realName'].strip(),
            data['role'],
            data.get('email', ''),
            data.get('phone', ''),
            data.get('studentId', '')
        )
    )

    token = generate_token(user_id, data['username'], data['role'])
    csrf_token = issue_csrf_token()

    resp = make_response(jsonify({
        'message': '注册成功',
        'user': {
            'id': str(user_id),
            'username': data['username'],
            'realName': data['realName'],
            'role': data['role']
        }
    }), 201)

    cookie_domain = getattr(Config, 'COOKIE_DOMAIN', None) or None
    cookie_path = getattr(Config, 'COOKIE_PATH', '/') or '/'
    same_site = getattr(Config, 'COOKIE_SAMESITE', 'Lax') or 'Lax'
    secure = bool(getattr(Config, 'COOKIE_SECURE', False))
    max_age = int(getattr(Config, 'JWT_EXPIRATION_HOURS', 24)) * 3600
    resp.set_cookie(
        getattr(Config, 'AUTH_COOKIE_NAME', 'access_token'),
        token,
        httponly=True,
        secure=secure,
        samesite=same_site,
        domain=cookie_domain,
        path=cookie_path,
        max_age=max_age,
    )
    resp.set_cookie(
        getattr(Config, 'CSRF_COOKIE_NAME', 'csrf_token'),
        csrf_token,
        httponly=False,
        secure=secure,
        samesite=same_site,
        domain=cookie_domain,
        path=cookie_path,
        max_age=max_age,
    )
    return resp


@auth_bp.route('/logout', methods=['POST'])
def logout():
    resp = make_response(jsonify({'message': '已退出登录'}))
    cookie_domain = getattr(Config, 'COOKIE_DOMAIN', None) or None
    cookie_path = getattr(Config, 'COOKIE_PATH', '/') or '/'
    resp.delete_cookie(getattr(Config, 'AUTH_COOKIE_NAME', 'access_token'), domain=cookie_domain, path=cookie_path)
    resp.delete_cookie(getattr(Config, 'CSRF_COOKIE_NAME', 'csrf_token'), domain=cookie_domain, path=cookie_path)
    return resp


@auth_bp.route('/csrf', methods=['GET'])
def csrf():
    csrf_token = issue_csrf_token()
    resp = make_response(jsonify({'csrfToken': csrf_token}))
    cookie_domain = getattr(Config, 'COOKIE_DOMAIN', None) or None
    cookie_path = getattr(Config, 'COOKIE_PATH', '/') or '/'
    same_site = getattr(Config, 'COOKIE_SAMESITE', 'Lax') or 'Lax'
    secure = bool(getattr(Config, 'COOKIE_SECURE', False))
    max_age = int(getattr(Config, 'JWT_EXPIRATION_HOURS', 24)) * 3600
    resp.set_cookie(
        getattr(Config, 'CSRF_COOKIE_NAME', 'csrf_token'),
        csrf_token,
        httponly=False,
        secure=secure,
        samesite=same_site,
        domain=cookie_domain,
        path=cookie_path,
        max_age=max_age,
    )
    return resp


@auth_bp.route('/me', methods=['GET'])
@token_required
def get_current_user():
    decoded = g.current_user

    user = execute_one(
        "SELECT id, username, real_name, role, email, phone, avatar_url FROM Users WHERE id = ?",
        (decoded['user_id'],)
    )

    if not user:
        return jsonify({'error': '用户不存在', 'code': 404}), 404

    return jsonify({
        'id': str(user['id']),
        'username': user['username'],
        'realName': user['real_name'],
        'role': user['role'],
        'email': user['email'],
        'phone': user['phone'],
        'avatarUrl': user['avatar_url']
    })
