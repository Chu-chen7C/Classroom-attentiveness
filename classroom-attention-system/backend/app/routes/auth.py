from flask import Blueprint, request, jsonify, make_response, g
from app.database import execute_query, execute_one, execute_insert, execute_update
from app.utils.auth import hash_password, verify_password, generate_token, token_required, issue_csrf_token
from app.utils.login_guard import check_login_allowed, clear_login_failures, record_login_failure
from app.services.audit import log_action
import hashlib
from app.config import Config

auth_bp = Blueprint('auth', __name__)


def _check_password(password: str, stored_hash: str):
    """校验密码，返回 (是否匹配, 是否为旧式弱哈希)。

    新密码使用 bcrypt 存储；检测到非 bcrypt 的旧式哈希（如 SHA-256）时，
    即使匹配成功也需强制用户修改密码。
    """
    if stored_hash.startswith('$2b$') or stored_hash.startswith('$2a$'):
        return verify_password(password, stored_hash), False
    sha256_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()
    return sha256_hash == stored_hash, True


@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json(force=True)

    if not isinstance(data, dict):
        return jsonify({'error': '无效的请求数据', 'code': 400}), 400

    username = data.get('username', '').strip()
    password = data.get('password', '')
    remember = bool(data.get('remember'))

    if not username or not password:
        return jsonify({'error': '用户名和密码不能为空', 'code': 400}), 400

    guard_key = f"{(request.remote_addr or '-')}|{username.lower()}"
    allowed, retry_after = check_login_allowed(guard_key)
    if not allowed:
        minutes = max(1, retry_after // 60)
        return jsonify({
            'error': f'尝试次数过多，请 {minutes} 分钟后再试',
            'code': 429,
            'retryAfter': retry_after,
        }), 429

    user = execute_one(
        "SELECT id, username, real_name, role, password_hash, is_active, must_change_password FROM Users WHERE username = ?",
        (username,)
    )

    if not user:
        record_login_failure(guard_key)
        return jsonify({'error': '用户名或密码错误', 'code': 401}), 401

    if user['is_active'] is not None and not bool(user['is_active']):
        return jsonify({'error': '账号已停用，请联系管理员', 'code': 403}), 403

    password_matched, is_legacy_hash = _check_password(password, user['password_hash'])

    if not password_matched:
        record_login_failure(guard_key)
        return jsonify({'error': '用户名或密码错误', 'code': 401}), 401

    clear_login_failures(guard_key)

    if is_legacy_hash:
        # 旧式弱哈希：登录成功后透明升级为 bcrypt，消除弱哈希存储
        execute_update(
            "UPDATE Users SET password_hash = ? WHERE id = ?",
            (hash_password(password), user['id'])
        )

    token = generate_token(
        user['id'], user['username'], user['role'],
        expires_hours=(7 * 24) if remember else None,
    )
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
            'role': user['role'],
            'mustChangePassword': bool(user.get('must_change_password')),
        }
    }))

    cookie_domain = getattr(Config, 'COOKIE_DOMAIN', None) or None
    cookie_path = getattr(Config, 'COOKIE_PATH', '/') or '/'
    same_site = getattr(Config, 'COOKIE_SAMESITE', 'Lax') or 'Lax'
    secure = bool(getattr(Config, 'COOKIE_SECURE', False))
    max_age = (7 * 24 * 3600) if remember else int(getattr(Config, 'JWT_EXPIRATION_HOURS', 24)) * 3600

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
    # 管理员额外保存一份管理员令牌，用于从「教师视图」返回管理后台
    if user['role'] == 'admin':
        resp.set_cookie(
            'admin_access_token',
            token,
            httponly=True,
            secure=secure,
            samesite=same_site,
            domain=cookie_domain,
            path=cookie_path,
            max_age=max_age,
        )
    return resp


@auth_bp.route('/change-password', methods=['POST'])
def change_password():
    """修改密码（用于强制改密与主动修改）。

    不依赖登录态：旧密码本身即是凭证，校验通过后以 bcrypt 更新密码哈希。
    """
    data = request.get_json(force=True)
    if not isinstance(data, dict):
        return jsonify({'error': '无效的请求数据', 'code': 400}), 400

    username = (data.get('username') or '').strip()
    old_password = data.get('old_password') or ''
    new_password = data.get('new_password') or ''

    if not username or not old_password or not new_password:
        return jsonify({'error': '用户名、旧密码和新密码不能为空', 'code': 400}), 400

    if len(new_password) < 6:
        return jsonify({'error': '新密码长度不能少于 6 位', 'code': 400}), 400

    user = execute_one(
        "SELECT id, password_hash FROM Users WHERE username = ?",
        (username,)
    )
    if not user:
        return jsonify({'error': '用户名或密码错误', 'code': 401}), 401

    old_matched, _ = _check_password(old_password, user['password_hash'])
    if not old_matched:
        return jsonify({'error': '旧密码不正确', 'code': 401}), 401

    execute_update(
        "UPDATE Users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
        (hash_password(new_password), user['id'])
    )
    log_action('password.change', actor_role='user', target_type='user', target_id=username)
    return jsonify({'message': '密码修改成功，请重新登录'})


@auth_bp.route('/register', methods=['POST'])
def register():
    if not bool(getattr(Config, 'ALLOW_PUBLIC_REGISTER', False)):
        return jsonify({
            'error': '公开注册已关闭，请联系管理员或任课教师创建账号',
            'code': 403,
        }), 403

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
