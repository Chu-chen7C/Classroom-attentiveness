from flask import Flask, request
from flask_cors import CORS
from flask_socketio import SocketIO
import os

from app.config import Config


def create_app(config_name: str = 'development') -> Flask:
    app = Flask(__name__)
    app.config.from_object(
        __import__('app.config', fromlist=['config_map']).config_map.get(config_name, Config)
    )

    # Secure CORS configuration using environment variable
    cors_origins = app.config.get('CORS_ORIGINS', ['http://localhost:3000'])
    if isinstance(cors_origins, str):
        cors_origins = [cors_origins]

    CORS(app, resources={r"/api/*": {"origins": cors_origins}}, supports_credentials=True)

    @app.after_request
    def after_request(response):
        origin = request.headers.get('Origin', '')
        # Only allow specific origins, not wildcard when credentials are supported
        if origin in cors_origins:
            response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With'
        response.headers['Access-Control-Allow-Credentials'] = 'true'
        if request.method == 'OPTIONS':
            response.status_code = 200
        return response

    # Secure SocketIO CORS configuration
    socketio = SocketIO(app, cors_allowed_origins=cors_origins, async_mode='threading')

    from app.routes.auth import auth_bp
    from app.routes.classroom import classroom_bp
    from app.routes.student import student_bp
    from app.routes.attention import attention_bp
    from app.routes.face import face_bp
    from app.routes.suggestion import suggestion_bp
    from app.routes.quiz import quiz_bp

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(classroom_bp, url_prefix='/api/classrooms')
    app.register_blueprint(student_bp, url_prefix='/api/students')
    app.register_blueprint(attention_bp, url_prefix='/api/attention')
    app.register_blueprint(face_bp, url_prefix='/api/face')
    app.register_blueprint(suggestion_bp, url_prefix='/api/suggestions')
    app.register_blueprint(quiz_bp, url_prefix='/api/quizzes')

    @app.route('/api/health')
    def health_check():
        return {'status': 'ok', 'message': '课堂专注度分析系统后端运行中'}

    @app.errorhandler(404)
    def not_found(e):
        return {'error': '资源不存在', 'code': 404}, 404

    @app.errorhandler(500)
    def server_error(e):
        return {'error': '服务器内部错误', 'code': 500}, 500

    return app, socketio
