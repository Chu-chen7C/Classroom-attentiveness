from flask import Flask, request, jsonify, g
from flask_cors import CORS
from flask_socketio import SocketIO
from werkzeug.middleware.proxy_fix import ProxyFix
import os
import traceback
import logging

from app.config import Config
from app.database import execute_one
from app.utils.logging_config import setup_logging, set_request_id, clear_request_id

setup_logging('classroom-attention')
logger = logging.getLogger(__name__)


def create_app(config_name: str = 'development') -> Flask:
    app = Flask(__name__)
    config_class = __import__('app.config', fromlist=['config_map']).config_map.get(config_name, Config)

    # 真正执行配置校验（生产环境密钥、CORS、SQL 认证、Secure Cookie 等）
    validator = getattr(config_class, 'validate_config', None)
    if callable(validator):
        validator()

    app.config.from_object(config_class)

    # 反向代理（Nginx/frp）场景：信任 X-Forwarded-For/Proto/Host，
    # 否则登录限流与审计日志会把所有用户都记录成本机 127.0.0.1
    if app.config.get('TRUST_PROXY_HEADERS', True):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    cors_origins = app.config.get('CORS_ORIGINS', ['http://localhost:3000'])
    if isinstance(cors_origins, str):
        cors_origins = [cors_origins]

    CORS(app, resources={r"/api/*": {"origins": cors_origins}}, supports_credentials=True)

    @app.before_request
    def _assign_request_id():
        if request.path.startswith('/api/'):
            set_request_id(request.headers.get('X-Request-Id'))

    @app.after_request
    def after_request(response):
        if request.path.startswith('/api/'):
            clear_request_id()
        origin = request.headers.get('Origin', '')
        if origin in cors_origins:
            response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = (
            'Content-Type, Authorization, X-Requested-With, X-CSRF-Token, X-CSRFToken'
        )
        response.headers['Access-Control-Allow-Credentials'] = 'true'
        if request.method == 'OPTIONS':
            response.status_code = 200
        if (request.path.startswith('/api/')
                and response.status_code >= 400
                and 'text/html' in response.content_type):
            error_map = {
                400: '请求参数错误',
                401: '未授权访问',
                403: '权限不足',
                404: '接口不存在',
                405: '请求方法不允许',
                500: '服务器内部错误',
            }
            msg = error_map.get(response.status_code, '请求失败')
            body = response.get_data(as_text=True)
            detail = body[:200] if body else ''
            json_resp = jsonify({
                'error': msg,
                'code': response.status_code,
                'detail': detail,
            })
            json_resp.status_code = response.status_code
            return json_resp
        return response

    socketio = SocketIO(app, cors_allowed_origins=cors_origins, async_mode='threading')

    from app.routes.auth import auth_bp
    from app.routes.classroom import classroom_bp
    from app.routes.student import student_bp
    from app.routes.attention import attention_bp
    from app.routes.face import face_bp
    from app.routes.suggestion import suggestion_bp
    from app.routes.agent import agent_bp
    from app.routes.schedule import schedule_bp
    from app.routes.interaction import interaction_bp
    from app.routes.student_portal import student_portal_bp
    from app.routes.audit import audit_bp
    from app.routes.system import system_bp
    from app.routes.public import public_bp
    from app.routes.admin import admin_bp

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(classroom_bp, url_prefix='/api/classrooms')
    app.register_blueprint(student_bp, url_prefix='/api/students')
    app.register_blueprint(attention_bp, url_prefix='/api/attention')
    app.register_blueprint(face_bp, url_prefix='/api/face')
    app.register_blueprint(suggestion_bp, url_prefix='/api/suggestions')
    app.register_blueprint(agent_bp, url_prefix='/api/agent')
    app.register_blueprint(schedule_bp, url_prefix='/api/schedules')
    app.register_blueprint(interaction_bp, url_prefix='/api/interactions')
    app.register_blueprint(student_portal_bp, url_prefix='/api/student-portal')
    app.register_blueprint(audit_bp, url_prefix='/api/audit')
    app.register_blueprint(system_bp, url_prefix='/api/system')
    app.register_blueprint(public_bp, url_prefix='/api/public')
    app.register_blueprint(admin_bp, url_prefix='/api/admin')

    @app.route('/api/health')
    def health_check():
        from app.services.runtime_metrics import snapshot as runtime_snapshot

        db_ok = True
        db_error = None
        try:
            execute_one('SELECT 1 AS ok')
        except Exception as exc:
            db_ok = False
            db_error = str(exc)[:160]
        return jsonify({
            'status': 'ok' if db_ok else 'degraded',
            'message': '课堂专注度分析系统后端运行中',
            'database': {'ok': db_ok, 'error': db_error},
            'runtime': runtime_snapshot(),
        }), (200 if db_ok else 503)

    @app.route('/api/health/db')
    def health_db():
        """
        DB connectivity + identity diagnostics.
        Useful for verifying the app is connected to the expected database and login context.
        """
        try:
            row = execute_one("SELECT DB_NAME() AS db_name, SUSER_SNAME() AS login_name")
            return jsonify({
                'status': 'ok',
                'config': {
                    'server': Config.DB_SERVER,
                    'database': Config.DB_DATABASE,
                    'driver': Config.DB_DRIVER,
                    'trustedConnection': Config.DB_TRUSTED_CONNECTION,
                },
                'runtime': {
                    'dbName': row.get('db_name') if row else None,
                    'loginName': row.get('login_name') if row else None,
                }
            })
        except Exception as e:
            return jsonify({
                'status': 'error',
                'error': str(e),
                'config': {
                    'server': Config.DB_SERVER,
                    'database': Config.DB_DATABASE,
                    'driver': Config.DB_DRIVER,
                    'trustedConnection': Config.DB_TRUSTED_CONNECTION,
                },
            }), 500

    @app.errorhandler(Exception)
    def handle_all_exceptions(e):
        logger.exception('未捕获异常 path=%s', request.path)
        detail = str(e) if app.debug else None
        return jsonify({
            'error': '服务器内部错误',
            'code': 500,
            'detail': detail,
        }), 500

    @app.errorhandler(404)
    def handle_404(e):
        if request.path.startswith('/api/'):
            return jsonify({'error': '接口不存在', 'code': 404}), 404
        return e

    @app.errorhandler(405)
    def handle_405(e):
        if request.path.startswith('/api/'):
            return jsonify({'error': '请求方法不允许', 'code': 405}), 405
        return e

    @app.errorhandler(500)
    def handle_500(e):
        if request.path.startswith('/api/'):
            logger.error(f"500错误: {traceback.format_exc()}")
            return jsonify({
                'error': '服务器内部错误',
                'code': 500,
                'detail': str(e)
            }), 500
        return e

    return app, socketio
