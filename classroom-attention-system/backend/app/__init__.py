from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from flask_socketio import SocketIO
import os
import traceback
import logging

from app.config import Config
from app.paths import resolve_under_backend
from app.database import execute_one

logger = logging.getLogger(__name__)


def create_app(config_name: str = 'development') -> Flask:
    app = Flask(__name__)
    app.config.from_object(
        __import__('app.config', fromlist=['config_map']).config_map.get(config_name, Config)
    )

    cors_origins = app.config.get('CORS_ORIGINS', ['http://localhost:3000'])
    if isinstance(cors_origins, str):
        cors_origins = [cors_origins]

    CORS(app, resources={r"/api/*": {"origins": cors_origins}}, supports_credentials=True)

    @app.after_request
    def after_request(response):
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

    # Serve persisted uploads (e.g. enrolled face images) for debugging/admin UI.
    @app.route('/uploads/<path:filename>')
    def uploads(filename: str):
        uploads_dir = resolve_under_backend('uploads')
        return send_from_directory(uploads_dir, filename)

    from app.routes.auth import auth_bp
    from app.routes.classroom import classroom_bp
    from app.routes.student import student_bp
    from app.routes.attention import attention_bp
    from app.routes.face import face_bp
    from app.routes.suggestion import suggestion_bp

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(classroom_bp, url_prefix='/api/classrooms')
    app.register_blueprint(student_bp, url_prefix='/api/students')
    app.register_blueprint(attention_bp, url_prefix='/api/attention')
    app.register_blueprint(face_bp, url_prefix='/api/face')
    app.register_blueprint(suggestion_bp, url_prefix='/api/suggestions')

    @app.route('/api/debug/client-log', methods=['POST'])
    def client_debug_log():
        """Agent debug: append NDJSON lines to workspace debug-e231b1.log"""
        import json
        import time
        from app.paths import project_root

        payload = request.get_json(silent=True) or {}
        if 'timestamp' not in payload:
            payload['timestamp'] = int(time.time() * 1000)
        log_path = os.path.normpath(os.path.join(project_root(), '..', 'debug-e231b1.log'))
        try:
            with open(log_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(payload, ensure_ascii=False) + '\n')
        except Exception:
            pass
        return jsonify({'ok': True})

    @app.route('/api/health')
    def health_check():
        return jsonify({'status': 'ok', 'message': '课堂专注度分析系统后端运行中'})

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
        logger.error(f"未捕获异常: {traceback.format_exc()}")
        return jsonify({
            'error': '服务器内部错误',
            'code': 500,
            'detail': str(e)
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
