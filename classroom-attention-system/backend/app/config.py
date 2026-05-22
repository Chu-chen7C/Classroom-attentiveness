import os
import re
from typing import Any, Dict, List, Optional, Union
from dotenv import load_dotenv

def load_env_config():
    """Load environment variables from .env file"""
    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env')
    if os.path.exists(env_path):
        load_dotenv(env_path)

# Load environment variables
load_env_config()


class ConfigValidationError(Exception):
    """Custom exception for configuration validation errors"""
    pass


class ConfigValidator:
    """Configuration validation utilities"""

    @staticmethod
    def validate_range(value: Union[int, float], min_val: Union[int, float], max_val: Union[int, float], name: str):
        """Validate numeric value is within range"""
        if not (min_val <= value <= max_val):
            raise ConfigValidationError(f"{name} must be between {min_val} and {max_val}, got {value}")

    @staticmethod
    def validate_positive(value: Union[int, float], name: str):
        """Validate numeric value is positive"""
        if value <= 0:
            raise ConfigValidationError(f"{name} must be positive, got {value}")

    @staticmethod
    def validate_cors_origins(origins: Union[str, List[str]], name: str):
        """Validate CORS origins format"""
        if isinstance(origins, str):
            origins = [origins]

        origin_pattern = re.compile(r'^https?://[a-zA-Z0-9.-]+(?::[0-9]+)?$|^\*$')
        for origin in origins:
            if not origin_pattern.match(origin):
                raise ConfigValidationError(f"Invalid CORS origin format: {origin}")

    @staticmethod
    def validate_database_config(server: str, database: str, driver: str):
        """Validate database configuration"""
        if not server:
            raise ConfigValidationError("Database server cannot be empty")
        if not database:
            raise ConfigValidationError("Database name cannot be empty")
        if not driver:
            raise ConfigValidationError("Database driver cannot be empty")


class Config:
    """Base configuration class with validation"""

    # Security settings
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', 'jwt-secret-key-change-in-production')
    JWT_EXPIRATION_HOURS = int(os.getenv('JWT_EXPIRATION_HOURS', '24'))

    # Auth cookie settings
    AUTH_COOKIE_NAME = os.getenv('AUTH_COOKIE_NAME', 'access_token')
    CSRF_COOKIE_NAME = os.getenv('CSRF_COOKIE_NAME', 'csrf_token')
    COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() in ('1', 'true', 'yes')
    COOKIE_SAMESITE = os.getenv('COOKIE_SAMESITE', 'Lax')  # Lax|Strict|None
    COOKIE_DOMAIN = os.getenv('COOKIE_DOMAIN')  # optional
    COOKIE_PATH = os.getenv('COOKIE_PATH', '/')

    # Database settings
    DB_SERVER = os.getenv('DB_SERVER', 'YANG')
    DB_DATABASE = os.getenv('DB_DATABASE', 'ClassroomAttention')
    DB_DRIVER = os.getenv('DB_DRIVER', 'ODBC Driver 17 for SQL Server')
    DB_TRUSTED_CONNECTION = os.getenv('DB_TRUSTED_CONNECTION', 'yes')

    # CORS settings - secure by default
    CORS_ORIGINS_DEFAULT = [
        'http://localhost:3000',
        'http://localhost:3001',
        'http://localhost:5173',
        'http://localhost:8080',
        'http://127.0.0.1:3000',
        'http://127.0.0.1:3001',
        'http://127.0.0.1:5173',
        'http://127.0.0.1:8080'
    ]
    CORS_ORIGINS = os.getenv('CORS_ORIGINS')
    if CORS_ORIGINS:
        CORS_ORIGINS = [origin.strip() for origin in CORS_ORIGINS.split(',') if origin.strip()]
    else:
        CORS_ORIGINS = CORS_ORIGINS_DEFAULT

    # Face recognition settings
    FACE_CASCADE_PATH = os.getenv('FACE_CASCADE_PATH', 'haarcascade_frontalface_default.xml')
    # SFace 余弦距离阈值：distance = 1 - cosine_sim，0.40 ≈ 相似度 ≥ 0.60
    FACE_RECOGNITION_THRESHOLD = float(os.getenv('FACE_RECOGNITION_THRESHOLD', '0.40'))
    FACE_EMBEDDING_DIMENSION = int(os.getenv('FACE_EMBEDDING_DIMENSION', '128'))
    FACE_USE_SFACE = os.getenv('FACE_USE_SFACE', 'true').lower() in ('1', 'true', 'yes')
    VISION_YUNET_FACE_CONF = float(os.getenv('VISION_YUNET_FACE_CONF', '0.45'))
    FACE_ENROLL_YUNET_SCORE_THRESHOLD = float(os.getenv('FACE_ENROLL_YUNET_SCORE_THRESHOLD', '0.45'))
    FACE_ENROLL_YUNET_CONF = float(os.getenv('FACE_ENROLL_YUNET_CONF', '0.35'))
    FACE_YUNET_MATCH_MIN_IOU = float(os.getenv('FACE_YUNET_MATCH_MIN_IOU', '0.22'))
    # 开监控后 N 秒内：每帧识别、降低确认票数，目标 ≤3s 显示姓名
    FACE_MONITOR_FAST_BOOTSTRAP_SEC = float(os.getenv('FACE_MONITOR_FAST_BOOTSTRAP_SEC', '3.0'))
    FACE_MONITOR_RECOG_STRIDE_BOOTSTRAP = int(os.getenv('FACE_MONITOR_RECOG_STRIDE_BOOTSTRAP', '1'))
    FACE_MONITOR_FAST_CONFIRM_CONF = float(os.getenv('FACE_MONITOR_FAST_CONFIRM_CONF', '0.22'))
    FACE_RECOGNITION_SMALL_GALLERY_SIZE = int(os.getenv('FACE_RECOGNITION_SMALL_GALLERY_SIZE', '8'))
    FACE_RECOGNITION_MIN_MARGIN_THRESHOLD_FACTOR = float(os.getenv('FACE_RECOGNITION_MIN_MARGIN_THRESHOLD_FACTOR', '0.02'))
    FACE_RECOGNITION_MARGIN_SCALE_SMALL_GALLERY = float(os.getenv('FACE_RECOGNITION_MARGIN_SCALE_SMALL_GALLERY', '0.35'))
    FACE_RECOGNITION_MARGIN_SCALE_LARGE_GALLERY = float(os.getenv('FACE_RECOGNITION_MARGIN_SCALE_LARGE_GALLERY', '0.6'))
    FACE_RECOGNITION_MIN_MARGIN_FLOOR_SMALL = float(os.getenv('FACE_RECOGNITION_MIN_MARGIN_FLOOR_SMALL', '0.008'))
    FACE_RECOGNITION_MIN_MARGIN_FLOOR_LARGE = float(os.getenv('FACE_RECOGNITION_MIN_MARGIN_FLOOR_LARGE', '0.02'))

    # Attention scoring weights
    EXPRESSION_WEIGHT = float(os.getenv('EXPRESSION_WEIGHT', '0.45'))
    POSTURE_WEIGHT = float(os.getenv('POSTURE_WEIGHT', '0.55'))

    # Attention level thresholds
    HIGH_ATTENTION_MIN = int(os.getenv('HIGH_ATTENTION_MIN', '8'))
    MEDIUM_ATTENTION_MIN = int(os.getenv('MEDIUM_ATTENTION_MIN', '5'))

    # Camera and calibration settings
    CAMERA_DISTANCE_M = float(os.getenv('CAMERA_DISTANCE_M', '10.0'))
    CAMERA_FOV_DEG = float(os.getenv('CAMERA_FOV_DEG', '78.0'))
    RECOG_CALIBRATION_PROFILE = os.getenv('RECOG_CALIBRATION_PROFILE', 'classroom_mid')

    # HTTP server settings
    FLASK_HOST = os.getenv('FLASK_HOST', '0.0.0.0')
    FLASK_PORT = int(os.getenv('FLASK_PORT', '5000'))

    # Vision and inference settings
    VISION_YOLO_IMGSZ = int(os.getenv('VISION_YOLO_IMGSZ', '640'))
    VISION_YOLO_CONF = float(os.getenv('VISION_YOLO_CONF', '0.25'))
    VISION_YOLO_IOU = float(os.getenv('VISION_YOLO_IOU', '0.45'))
    VISION_YOLO_USE_TRACK = os.getenv('VISION_YOLO_USE_TRACK', 'true').lower() in ('1', 'true', 'yes')
    VISION_POSE_IMGSZ = int(os.getenv('VISION_POSE_IMGSZ', '640'))
    VISION_POSE_CONF = float(os.getenv('VISION_POSE_CONF', '0.25'))
    VISION_POSE_IOU = float(os.getenv('VISION_POSE_IOU', '0.45'))
    VISION_POSE_PERSON_MATCH_MIN_IOU = float(os.getenv('VISION_POSE_PERSON_MATCH_MIN_IOU', '0.25'))
    VISION_POSE_MIN_CONFIDENCE = float(os.getenv('VISION_POSE_MIN_CONFIDENCE', '0.3'))
    VISION_POSE_KEYPOINT_MIN_CONFIDENCE = float(os.getenv('VISION_POSE_KEYPOINT_MIN_CONFIDENCE', '0.35'))
    VISION_POSE_FACE_PERSON_MAX_CENTER_DIST_RATIO = float(os.getenv('VISION_POSE_FACE_PERSON_MAX_CENTER_DIST_RATIO', '0.42'))
    VISION_HAND_RAISE_WRIST_OFFSET_PX = float(os.getenv('VISION_HAND_RAISE_WRIST_OFFSET_PX', '16.0'))
    VISION_HAND_RAISE_CONFIRM_FRAMES = int(os.getenv('VISION_HAND_RAISE_CONFIRM_FRAMES', '2'))
    VISION_HAND_RAISE_RELEASE_FRAMES = int(os.getenv('VISION_HAND_RAISE_RELEASE_FRAMES', '2'))
    VISION_HAND_RAISE_MOTION_EMA_THRESHOLD = float(os.getenv('VISION_HAND_RAISE_MOTION_EMA_THRESHOLD', '0.06'))
    VISION_CLASSROOM_STATS_WINDOW_SEC = float(os.getenv('VISION_CLASSROOM_STATS_WINDOW_SEC', '5.0'))
    VISION_FACE_DETECT_WIDE_PX = int(os.getenv('VISION_FACE_DETECT_WIDE_PX', '840'))
    VISION_FACE_DETECT_MED_PX = int(os.getenv('VISION_FACE_DETECT_MED_PX', '560'))
    VISION_DNN_FACE_CONF = float(os.getenv('VISION_DNN_FACE_CONF', '0.38'))
    VISION_TRACK_STATE_HISTORY = int(os.getenv('VISION_TRACK_STATE_HISTORY', '7'))
    VISION_TRACK_EYE_HISTORY = int(os.getenv('VISION_TRACK_EYE_HISTORY', '5'))
    # 监控 API 每人脸轨迹上聚合的帧数（分数取算术平均，离散状态取众数）
    VISION_MONITOR_AGG_FRAMES = int(os.getenv('VISION_MONITOR_AGG_FRAMES', '3'))

    # 课堂行为分类器（人体 ROI + 3 秒时序融合）
    ATTENTION_CLS_ENABLED = os.getenv('ATTENTION_CLS_ENABLED', 'true').lower() in ('1', 'true', 'yes')
    ATTENTION_CLS_MODEL_PATH = os.getenv('ATTENTION_CLS_MODEL_PATH', '').strip()
    ATTENTION_CLS_IMGSZ = int(os.getenv('ATTENTION_CLS_IMGSZ', '384'))
    ATTENTION_CLS_IMGSZ_HIGH_LOAD = int(os.getenv('ATTENTION_CLS_IMGSZ_HIGH_LOAD', '224'))
    ATTENTION_CLS_CONF_THRESHOLD = float(os.getenv('ATTENTION_CLS_CONF_THRESHOLD', '0.55'))
    ATTENTION_CLS_FUSION_WINDOW_SEC = float(os.getenv('ATTENTION_CLS_FUSION_WINDOW_SEC', '3.0'))
    ATTENTION_CLS_USE_PERSON_ROI = os.getenv('ATTENTION_CLS_USE_PERSON_ROI', 'true').lower() in ('1', 'true', 'yes')
    ATTENTION_CLS_ROI_PAD_RATIO = float(os.getenv('ATTENTION_CLS_ROI_PAD_RATIO', '0.06'))
    ATTENTION_CLS_FRAME_STRIDE = int(os.getenv('ATTENTION_CLS_FRAME_STRIDE', '1'))
    ATTENTION_CLS_FRAME_STRIDE_HIGH_LOAD = int(os.getenv('ATTENTION_CLS_FRAME_STRIDE_HIGH_LOAD', '3'))
    # 分类器与启发式融合权重（1.0=完全使用分类器结果）
    ATTENTION_CLS_BLEND_WEIGHT = float(os.getenv('ATTENTION_CLS_BLEND_WEIGHT', '1.0'))

    # 跟踪优化参数 - 减少ID切换
    VISION_TRACK_MAX_AGE = int(os.getenv('VISION_TRACK_MAX_AGE', '7'))
    VISION_TRACK_MIN_HITS = int(os.getenv('VISION_TRACK_MIN_HITS', '2'))
    VISION_ID_LOCK_SEC = float(os.getenv('VISION_ID_LOCK_SEC', '2.4'))
    VISION_SPATIAL_GATE = float(os.getenv('VISION_SPATIAL_GATE', '0.34'))

    # 推理设备选择
    VISION_USE_GPU = os.getenv('VISION_USE_GPU', 'true').lower() in ('1', 'true', 'yes')
    VISION_DEVICE = os.getenv('VISION_DEVICE', '0')

    # Performance optimization settings
    VISION_HIGH_LOAD_CPU_THRESHOLD = float(os.getenv('VISION_HIGH_LOAD_CPU_THRESHOLD', '70.0'))
    VISION_MEDIUM_LOAD_CPU_THRESHOLD = float(os.getenv('VISION_MEDIUM_LOAD_CPU_THRESHOLD', '55.0'))
    VISION_HIGH_LOAD_MEMORY_THRESHOLD = float(os.getenv('VISION_HIGH_LOAD_MEMORY_THRESHOLD', '82.0'))
    VISION_MEDIUM_LOAD_MEMORY_THRESHOLD = float(os.getenv('VISION_MEDIUM_LOAD_MEMORY_THRESHOLD', '66.0'))
    VISION_TARGET_FPS = int(os.getenv('VISION_TARGET_FPS', '18'))
    VISION_MAX_FACES_PER_FRAME = int(os.getenv('VISION_MAX_FACES_PER_FRAME', '8'))
    VISION_SKIP_FRAMES_ON_HIGH_LOAD = int(os.getenv('VISION_SKIP_FRAMES_ON_HIGH_LOAD', '3'))

    # Database performance settings
    MONITOR_PERSIST_MIN_INTERVAL_SEC = float(os.getenv('MONITOR_PERSIST_MIN_INTERVAL_SEC', '1.5'))

    # Connection pool settings
    DB_POOL_SIZE = int(os.getenv('DB_POOL_SIZE', '10'))
    DB_POOL_RECYCLE = int(os.getenv('DB_POOL_RECYCLE', '3600'))
    DB_POOL_TIMEOUT = int(os.getenv('DB_POOL_TIMEOUT', '30'))

    @classmethod
    def validate_config(cls):
        """Validate all configuration values"""
        try:
            # Validate security settings
            if len(cls.SECRET_KEY) < 32:
                raise ConfigValidationError("SECRET_KEY should be at least 32 characters for security")

            # Validate numeric ranges
            ConfigValidator.validate_range(cls.FACE_RECOGNITION_THRESHOLD, 0.1, 1.0, "FACE_RECOGNITION_THRESHOLD")
            ConfigValidator.validate_range(cls.EXPRESSION_WEIGHT, 0.0, 1.0, "EXPRESSION_WEIGHT")
            ConfigValidator.validate_range(cls.POSTURE_WEIGHT, 0.0, 1.0, "POSTURE_WEIGHT")
            ConfigValidator.validate_positive(cls.FACE_EMBEDDING_DIMENSION, "FACE_EMBEDDING_DIMENSION")
            ConfigValidator.validate_positive(cls.JWT_EXPIRATION_HOURS, "JWT_EXPIRATION_HOURS")

            # Validate attention thresholds
            if cls.HIGH_ATTENTION_MIN <= cls.MEDIUM_ATTENTION_MIN:
                raise ConfigValidationError("HIGH_ATTENTION_MIN must be greater than MEDIUM_ATTENTION_MIN")

            # Validate vision settings
            ConfigValidator.validate_positive(cls.VISION_YOLO_IMGSZ, "VISION_YOLO_IMGSZ")
            ConfigValidator.validate_range(cls.VISION_YOLO_CONF, 0.0, 1.0, "VISION_YOLO_CONF")
            ConfigValidator.validate_range(cls.VISION_YOLO_IOU, 0.0, 1.0, "VISION_YOLO_IOU")

            # Validate performance settings
            ConfigValidator.validate_range(cls.VISION_HIGH_LOAD_CPU_THRESHOLD, 50.0, 95.0, "VISION_HIGH_LOAD_CPU_THRESHOLD")
            ConfigValidator.validate_range(cls.VISION_MEDIUM_LOAD_CPU_THRESHOLD, 30.0, 80.0, "VISION_MEDIUM_LOAD_CPU_THRESHOLD")
            ConfigValidator.validate_range(cls.VISION_HIGH_LOAD_MEMORY_THRESHOLD, 60.0, 95.0, "VISION_HIGH_LOAD_MEMORY_THRESHOLD")
            ConfigValidator.validate_range(cls.VISION_MEDIUM_LOAD_MEMORY_THRESHOLD, 50.0, 85.0, "VISION_MEDIUM_LOAD_MEMORY_THRESHOLD")
            ConfigValidator.validate_positive(cls.VISION_TARGET_FPS, "VISION_TARGET_FPS")
            ConfigValidator.validate_positive(cls.VISION_MAX_FACES_PER_FRAME, "VISION_MAX_FACES_PER_FRAME")
            ConfigValidator.validate_range(cls.VISION_SKIP_FRAMES_ON_HIGH_LOAD, 0, 5, "VISION_SKIP_FRAMES_ON_HIGH_LOAD")
            ConfigValidator.validate_range(cls.VISION_MONITOR_AGG_FRAMES, 1, 30, "VISION_MONITOR_AGG_FRAMES")
            ConfigValidator.validate_positive(cls.ATTENTION_CLS_IMGSZ, "ATTENTION_CLS_IMGSZ")
            ConfigValidator.validate_range(cls.ATTENTION_CLS_CONF_THRESHOLD, 0.0, 1.0, "ATTENTION_CLS_CONF_THRESHOLD")
            ConfigValidator.validate_positive(cls.ATTENTION_CLS_FUSION_WINDOW_SEC, "ATTENTION_CLS_FUSION_WINDOW_SEC")
            ConfigValidator.validate_range(cls.ATTENTION_CLS_BLEND_WEIGHT, 0.0, 1.0, "ATTENTION_CLS_BLEND_WEIGHT")

            # Validate CORS origins
            ConfigValidator.validate_cors_origins(cls.CORS_ORIGINS, "CORS_ORIGINS")

            # Validate database config
            ConfigValidator.validate_database_config(cls.DB_SERVER, cls.DB_DATABASE, cls.DB_DRIVER)

            # Validate camera settings
            ConfigValidator.validate_positive(cls.CAMERA_DISTANCE_M, "CAMERA_DISTANCE_M")
            ConfigValidator.validate_range(cls.CAMERA_FOV_DEG, 10.0, 180.0, "CAMERA_FOV_DEG")

            return True

        except ConfigValidationError as e:
            print(f"Configuration validation error: {e}")
            raise

    @classmethod
    def get_database_connection_string(cls) -> str:
        """Generate database connection string"""
        return (
            f"DRIVER={{{cls.DB_DRIVER}}};"
            f"SERVER={cls.DB_SERVER};"
            f"DATABASE={cls.DB_DATABASE};"
            f"Trusted_Connection={cls.DB_TRUSTED_CONNECTION};"
        )

    @classmethod
    def get_config_summary(cls) -> Dict[str, Any]:
        """Get a summary of current configuration (excluding sensitive data)"""
        return {
            'environment': os.getenv('FLASK_ENV', 'development'),
            'debug': getattr(cls, 'DEBUG', False),
            'database': {
                'server': cls.DB_SERVER,
                'database': cls.DB_DATABASE,
                'driver': cls.DB_DRIVER
            },
            'cors_origins': cls.CORS_ORIGINS,
            'vision_settings': {
                'yolo_imgsz': cls.VISION_YOLO_IMGSZ,
                'pose_imgsz': cls.VISION_POSE_IMGSZ,
                'face_detection_threshold': cls.VISION_DNN_FACE_CONF,
                'use_gpu': cls.VISION_USE_GPU,
                'device': cls.VISION_DEVICE
            },
            'tracking_settings': {
                'max_age': cls.VISION_TRACK_MAX_AGE,
                'min_hits': cls.VISION_TRACK_MIN_HITS,
                'id_lock_sec': cls.VISION_ID_LOCK_SEC,
                'spatial_gate': cls.VISION_SPATIAL_GATE
            },
            'performance_settings': {
                'target_fps': cls.VISION_TARGET_FPS,
                'high_load_cpu_threshold': cls.VISION_HIGH_LOAD_CPU_THRESHOLD,
                'max_faces_per_frame': cls.VISION_MAX_FACES_PER_FRAME
            },
            'attention_thresholds': {
                'high_min': cls.HIGH_ATTENTION_MIN,
                'medium_min': cls.MEDIUM_ATTENTION_MIN
            }
        }


class DevelopmentConfig(Config):
    """Development environment configuration"""
    DEBUG = True

    # More permissive settings for development
    # For cookie-based auth, wildcard origins are incompatible with credentials.
    CORS_ORIGINS = Config.CORS_ORIGINS_DEFAULT

    # Faster processing for development
    MONITOR_PERSIST_MIN_INTERVAL_SEC = 0.5


class ProductionConfig(Config):
    """Production environment configuration"""
    DEBUG = False

    # Strict security settings for production
    @classmethod
    def validate_config(cls):
        """Additional validation for production environment"""
        super().validate_config()

        # Ensure strong secret keys in production
        if cls.SECRET_KEY == 'dev-secret-key-change-in-production':
            raise ConfigValidationError("Must set a strong SECRET_KEY in production environment")

        if cls.JWT_SECRET_KEY == 'jwt-secret-key-change-in-production':
            raise ConfigValidationError("Must set a strong JWT_SECRET_KEY in production environment")

        # Ensure CORS is properly configured
        if '*' in cls.CORS_ORIGINS:
            raise ConfigValidationError("Wildcard CORS origin '*' not allowed in production")

        return True


class TestingConfig(Config):
    """Testing environment configuration"""
    DEBUG = True
    TESTING = True

    # Use test database
    DB_DATABASE = os.getenv('TEST_DB_DATABASE', 'ClassroomAttentionTest')

    # Faster processing for tests
    MONITOR_PERSIST_MIN_INTERVAL_SEC = 0.1


config_map = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
}