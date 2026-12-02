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
    # 反向代理（Nginx/frp）场景信任 X-Forwarded-*；直连部署可设为 false
    TRUST_PROXY_HEADERS = os.getenv('TRUST_PROXY_HEADERS', 'true').lower() in ('1', 'true', 'yes')
    COOKIE_PATH = os.getenv('COOKIE_PATH', '/')

    # Database settings
    DB_SERVER = os.getenv('DB_SERVER', 'localhost')
    DB_DATABASE = os.getenv('DB_DATABASE', 'ClassroomAttention')
    DB_DRIVER = os.getenv('DB_DRIVER', 'ODBC Driver 17 for SQL Server')
    DB_TRUSTED_CONNECTION = os.getenv('DB_TRUSTED_CONNECTION', 'yes')
    # SQL Server 账号认证（云服务器推荐）：设置 DB_USER 后优先使用 UID/PWD，
    # 不再使用 Windows 集成认证。密码中的 ; { } 会自动转义。
    DB_USER = (os.getenv('DB_USER') or '').strip()
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')

    # CORS settings - secure by default
    # 安全：默认关闭公开注册，避免任何人自助注册为教师
    ALLOW_PUBLIC_REGISTER = os.getenv('ALLOW_PUBLIC_REGISTER', 'false').lower() in ('1', 'true', 'yes')

    CORS_ORIGINS_DEFAULT = [
        'http://localhost:3000',
        'http://localhost:3001',
        'http://localhost:5173',
        'http://localhost:5188',
        'http://localhost:8080',
        'http://127.0.0.1:3000',
        'http://127.0.0.1:3001',
        'http://127.0.0.1:5173',
        'http://127.0.0.1:5188',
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

    # Attention level thresholds (0–10，全系统统一：监控/API/SQL/报表)
    HIGH_ATTENTION_MIN = float(os.getenv('HIGH_ATTENTION_MIN', '6.5'))
    MEDIUM_ATTENTION_MIN = float(os.getenv('MEDIUM_ATTENTION_MIN', '3.5'))

    # 窗内 αᵢ 加权专注度：A(t) = S₀ + Σ αᵢ·fᵢ(t)
    ATTENTION_FUSION_BASE_SCORE = float(os.getenv('ATTENTION_FUSION_BASE_SCORE', '6.8'))
    ATTENTION_ALPHA_ATTENTIVE = float(os.getenv('ATTENTION_ALPHA_ATTENTIVE', '2.8'))
    ATTENTION_ALPHA_HEAD_DOWN = float(os.getenv('ATTENTION_ALPHA_HEAD_DOWN', '-0.3'))
    ATTENTION_ALPHA_HEAD_DOWN_WRITING = float(os.getenv('ATTENTION_ALPHA_HEAD_DOWN_WRITING', '1.8'))
    ATTENTION_ALPHA_CHAT = float(os.getenv('ATTENTION_ALPHA_CHAT', '-2.2'))
    ATTENTION_ALPHA_OTHER = float(os.getenv('ATTENTION_ALPHA_OTHER', '0.0'))
    ATTENTION_BOOST_HAND_RAISE = float(os.getenv('ATTENTION_BOOST_HAND_RAISE', '0.5'))
    ATTENTION_CAP_SLEEPING = float(os.getenv('ATTENTION_CAP_SLEEPING', '2.5'))

    # 明确低头时专注度分数上限（与展示一致）
    ATTENTION_SCORE_CAP_HEAD_DOWN = float(os.getenv('ATTENTION_SCORE_CAP_HEAD_DOWN', '6.4'))

    # 实时监控数据页：在最近 N 分钟内找该班最新数据，再按 3 秒窗口聚合平均分
    REALTIME_DATA_WINDOW_MINUTES = int(os.getenv('REALTIME_DATA_WINDOW_MINUTES', '30'))
    # 超过该秒数没有新数据则判定全班「未检测」，避免展示过期状态
    REALTIME_STALE_SECONDS = float(os.getenv('REALTIME_STALE_SECONDS', '6'))
    # 智谱 GLM 大模型 — 实时监控互动建议
    AI_SUGGESTION_ENABLED = os.getenv('AI_SUGGESTION_ENABLED', 'true').lower() in ('1', 'true', 'yes')
    AI_SUGGESTION_INTERVAL_MINUTES = int(os.getenv('AI_SUGGESTION_INTERVAL_MINUTES', '10'))
    GLM_API_KEY = os.getenv('GLM_API_KEY', '')
    GLM_API_BASE = os.getenv('GLM_API_BASE', 'https://open.bigmodel.cn/api/paas/v4')
    GLM_MODEL = os.getenv('GLM_MODEL', 'glm-4.5-air')
    GLM_TEMPERATURE = float(os.getenv('GLM_TEMPERATURE', '0.6'))
    GLM_REQUEST_TIMEOUT_SEC = int(os.getenv('GLM_REQUEST_TIMEOUT_SEC', '90'))

    # AI 助教 Agent（Function Calling + 多步工具编排）
    AGENT_ENABLED = os.getenv('AGENT_ENABLED', 'true').lower() in ('1', 'true', 'yes')
    # 默认使用免费可用的 glm-4.5-flash，避免 AIR 模型余额不足时 Agent 不可用
    AGENT_MODEL = os.getenv('AGENT_MODEL', 'glm-4.5-flash')
    AGENT_MAX_STEPS = int(os.getenv('AGENT_MAX_STEPS', '4'))
    # AI 助教参照时间：非空时（如 2026-10-30 23:59:59）助教的“今天”与“最近 N 天”都以此为基准
    AGENT_REFERENCE_NOW = os.getenv('AGENT_REFERENCE_NOW', '').strip()
    AGENT_TIMEOUT_SEC = int(os.getenv('AGENT_TIMEOUT_SEC', '90'))
    AGENT_MAX_HISTORY = int(os.getenv('AGENT_MAX_HISTORY', '6'))
    AGENT_AUDIT_LOG = os.getenv('AGENT_AUDIT_LOG', 'logs/agent_audit.jsonl')
    AGENT_MAX_ANSWER_CHARS = int(os.getenv('AGENT_MAX_ANSWER_CHARS', '1800'))

    # RAG 知识库（Markdown 文档 + 向量/字符 n-gram 检索）
    RAG_ENABLED = os.getenv('RAG_ENABLED', 'true').lower() in ('1', 'true', 'yes')
    RAG_TOP_K = int(os.getenv('RAG_TOP_K', '3'))
    RAG_KNOWLEDGE_DIR = os.getenv('RAG_KNOWLEDGE_DIR', 'knowledge')
    EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL', 'embedding-3')

    # Camera and calibration settings
    CAMERA_DISTANCE_M = float(os.getenv('CAMERA_DISTANCE_M', '10.0'))
    CAMERA_FOV_DEG = float(os.getenv('CAMERA_FOV_DEG', '78.0'))
    RECOG_CALIBRATION_PROFILE = os.getenv('RECOG_CALIBRATION_PROFILE', 'classroom_mid')

    # RTSP / 网络摄像头（萤石等局域网流）
    CAMERA_RTSP_URL = (os.getenv('CAMERA_RTSP_URL') or '').strip()
    CAMERA_RTSP_ANALYZE_INTERVAL_MS = int(os.getenv('CAMERA_RTSP_ANALYZE_INTERVAL_MS', '800'))
    CAMERA_RTSP_PREVIEW_JPEG_QUALITY = int(os.getenv('CAMERA_RTSP_PREVIEW_JPEG_QUALITY', '70'))
    CAMERA_RTSP_RECONNECT_SEC = float(os.getenv('CAMERA_RTSP_RECONNECT_SEC', '3'))
    CAMERA_RTSP_CONNECT_TIMEOUT_SEC = float(os.getenv('CAMERA_RTSP_CONNECT_TIMEOUT_SEC', '12'))

    # HTTP server settings
    FLASK_HOST = os.getenv('FLASK_HOST', '0.0.0.0')
    FLASK_PORT = int(os.getenv('FLASK_PORT', '5000'))

    # Vision and inference settings（方案 A：YOLO11n-pose 统一人体+姿态）
    VISION_POSE_MODEL = os.getenv('VISION_POSE_MODEL', 'yolo11n-pose.pt').strip()
    VISION_POSE_IMGSZ = int(
        os.getenv('VISION_POSE_IMGSZ') or os.getenv('VISION_YOLO_IMGSZ', '640')
    )
    VISION_POSE_CONF = float(
        os.getenv('VISION_POSE_CONF') or os.getenv('VISION_YOLO_CONF', '0.25')
    )
    VISION_POSE_IOU = float(
        os.getenv('VISION_POSE_IOU') or os.getenv('VISION_YOLO_IOU', '0.45')
    )
    VISION_POSE_USE_TRACK = os.getenv(
        'VISION_POSE_USE_TRACK',
        os.getenv('VISION_YOLO_USE_TRACK', 'true'),
    ).lower() in ('1', 'true', 'yes')
    # 已废弃：仅作 .env 向后兼容，新配置请使用 VISION_POSE_*
    VISION_YOLO_IMGSZ = VISION_POSE_IMGSZ
    VISION_YOLO_CONF = VISION_POSE_CONF
    VISION_YOLO_IOU = VISION_POSE_IOU
    VISION_YOLO_USE_TRACK = VISION_POSE_USE_TRACK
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
    # 监控 API 每人脸轨迹上聚合的帧数（分数取算术平均，离散状态取众数）
    VISION_MONITOR_AGG_FRAMES = int(os.getenv('VISION_MONITOR_AGG_FRAMES', '6'))
    VISION_BEHAVIOR_STABILIZE_FRAMES = int(os.getenv('VISION_BEHAVIOR_STABILIZE_FRAMES', '7'))
    VISION_BEHAVIOR_SWITCH_RATIO = float(os.getenv('VISION_BEHAVIOR_SWITCH_RATIO', '0.55'))
    VISION_TRACK_MATCH_SCORE = float(os.getenv('VISION_TRACK_MATCH_SCORE', '0.32'))
    VISION_POSE_FACE_PERSON_MIN_IOU = float(os.getenv('VISION_POSE_FACE_PERSON_MIN_IOU', '0.12'))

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
    # 1.0 = 展示分与等级完全以 3 秒窗内 α 融合分为准（与 ATTENTION_CLS_FUSION_WINDOW_SEC 一致）
    ATTENTION_CLS_BLEND_WEIGHT = float(os.getenv('ATTENTION_CLS_BLEND_WEIGHT', '1.0'))
    # 几何判定低头时，分类器融合权重上限（避免「认真听课」覆盖低头）
    ATTENTION_CLS_BLEND_WEIGHT_HEAD_DOWN = float(
        os.getenv('ATTENTION_CLS_BLEND_WEIGHT_HEAD_DOWN', '0.15')
    )
    ATTENTION_CLS_CHAT_CONF_THRESHOLD = float(os.getenv('ATTENTION_CLS_CHAT_CONF_THRESHOLD', '0.42'))

    # head_pose：仅依据头部朝向（pitch/骨架/几何），不使用眼部状态
    # 俯视摄像头安装俯角补偿（度）；正视屏幕/抬头看镜头时 pitch 常虚高
    HEAD_PITCH_CAMERA_BIAS = float(os.getenv('HEAD_PITCH_CAMERA_BIAS', '8.0'))
    HEAD_PITCH_DOWN_DEG = float(os.getenv('HEAD_PITCH_DOWN_DEG', '10.0'))
    # 躯干低头软阈值（配合骨架/俯仰角）
    HEAD_PITCH_DOWN_SOFT_DEG = float(os.getenv('HEAD_PITCH_DOWN_SOFT_DEG', '7.0'))
    HEAD_PITCH_UP_DEG = float(os.getenv('HEAD_PITCH_UP_DEG', '-12.0'))
    HEAD_YAW_SIDE_DEG = float(os.getenv('HEAD_YAW_SIDE_DEG', '18.0'))
    # 鼻点相对肩中心横向偏移 / 肩宽，超过该比例判为转头
    HEAD_TURN_NOSE_OFFSET_RATIO = float(os.getenv('HEAD_TURN_NOSE_OFFSET_RATIO', '0.28'))
    HEAD_POSE_HEAD_DOWN_ASPECT_MIN = float(os.getenv('HEAD_POSE_HEAD_DOWN_ASPECT_MIN', '0.88'))
    HEAD_DOWN_FACE_REL_Y_IN_PERSON = float(os.getenv('HEAD_DOWN_FACE_REL_Y_IN_PERSON', '0.60'))
    HEAD_DOWN_FACE_REL_Y_SOFT = float(os.getenv('HEAD_DOWN_FACE_REL_Y_SOFT', '0.54'))
    HEAD_POSE_NOSE_BELOW_SHOULDER_PX = float(os.getenv('HEAD_POSE_NOSE_BELOW_SHOULDER_PX', '12.0'))
    # 鼻点低于肩线 = 肩宽 × 该比例（替代纯固定像素，远景更灵敏）
    HEAD_NOSE_BELOW_SHOULDER_RATIO = float(os.getenv('HEAD_NOSE_BELOW_SHOULDER_RATIO', '0.06'))
    # 肩-髋躯干前倾：头在躯干上段比例超过该值视为俯身
    HEAD_TRUNK_BOW_RATIO_MIN = float(os.getenv('HEAD_TRUNK_BOW_RATIO_MIN', '0.28'))
    # 无骨架时：脸框宽高比 / 框位推断低头
    HEAD_DOWN_FACE_ASPECT_MIN = float(os.getenv('HEAD_DOWN_FACE_ASPECT_MIN', '0.94'))
    HEAD_DOWN_FACE_BOX_ASPECT_MIN = float(os.getenv('HEAD_DOWN_FACE_BOX_ASPECT_MIN', '1.02'))
    HEAD_POSE_SCORE_HEAD_DOWN = float(os.getenv('HEAD_POSE_SCORE_HEAD_DOWN', '6.2'))
    HEAD_POSE_SCORE_HEAD_UP = float(os.getenv('HEAD_POSE_SCORE_HEAD_UP', '6.5'))
    HEAD_POSE_SCORE_LOOKING_SIDE = float(os.getenv('HEAD_POSE_SCORE_LOOKING_SIDE', '6.8'))
    HEAD_POSE_SCORE_FORWARD = float(os.getenv('HEAD_POSE_SCORE_FORWARD', '9.0'))

    # 行为时序计时（秒）
    BEHAVIOR_HEAD_DOWN_DURATION_SEC = float(os.getenv('BEHAVIOR_HEAD_DOWN_DURATION_SEC', '3.0'))
    BEHAVIOR_CHAT_SIDE_DURATION_SEC = float(os.getenv('BEHAVIOR_CHAT_SIDE_DURATION_SEC', '1.0'))
    ATTENTION_SCORE_CAP_CHAT = float(os.getenv('ATTENTION_SCORE_CAP_CHAT', '5.5'))
    BEHAVIOR_STILLNESS_DURATION_SEC = float(os.getenv('BEHAVIOR_STILLNESS_DURATION_SEC', '4.0'))
    BEHAVIOR_STILLNESS_PX = float(os.getenv('BEHAVIOR_STILLNESS_PX', '5.0'))

    # 写字场景判定（姿态 + 腕部区域 + 微动）
    WRITING_CONFIRM_DURATION_SEC = float(os.getenv('WRITING_CONFIRM_DURATION_SEC', '1.5'))
    WRITING_FRAME_SCORE_THRESHOLD = float(os.getenv('WRITING_FRAME_SCORE_THRESHOLD', '0.45'))
    WRITING_DESK_BAND_Y_MIN = float(os.getenv('WRITING_DESK_BAND_Y_MIN', '0.55'))
    WRITING_DESK_BAND_Y_MAX = float(os.getenv('WRITING_DESK_BAND_Y_MAX', '0.88'))
    WRITING_PITCH_MILD_MIN_DEG = float(os.getenv('WRITING_PITCH_MILD_MIN_DEG', '10.0'))
    WRITING_PITCH_MILD_MAX_DEG = float(os.getenv('WRITING_PITCH_MILD_MAX_DEG', '35.0'))
    WRITING_FACE_REL_Y_MIN = float(os.getenv('WRITING_FACE_REL_Y_MIN', '0.52'))
    WRITING_MICRO_MOTION_AMP_MIN = float(os.getenv('WRITING_MICRO_MOTION_AMP_MIN', '3.0'))
    WRITING_MICRO_MOTION_AMP_MAX = float(os.getenv('WRITING_MICRO_MOTION_AMP_MAX', '45.0'))
    WRITING_DESK_MOTION_EMA_MIN = float(os.getenv('WRITING_DESK_MOTION_EMA_MIN', '0.038'))
    WRITING_SCORE_FLOOR = float(os.getenv('WRITING_SCORE_FLOOR', '7.0'))

    # 课堂行为 YOLO 检测器（阶段 B：笔/本/举手/头姿/睡觉/手机）
    BEHAVIOR_DET_ENABLED = os.getenv('BEHAVIOR_DET_ENABLED', 'true').lower() in ('1', 'true', 'yes')
    BEHAVIOR_DET_MODEL_PATH = os.getenv('BEHAVIOR_DET_MODEL_PATH', '').strip()
    BEHAVIOR_DET_IMGSZ = int(os.getenv('BEHAVIOR_DET_IMGSZ', '960'))
    BEHAVIOR_DET_IMGSZ_HIGH_LOAD = int(os.getenv('BEHAVIOR_DET_IMGSZ_HIGH_LOAD', '640'))
    BEHAVIOR_DET_CONF = float(os.getenv('BEHAVIOR_DET_CONF', '0.35'))
    # 低头类专项阈值：v4 模型 bow_head 精确率仅约 0.29，单独抬阈值抑制误报（抬头类仍用 BEHAVIOR_DET_CONF）
    BEHAVIOR_DET_BOW_HEAD_CONF = float(os.getenv('BEHAVIOR_DET_BOW_HEAD_CONF', '0.5'))
    BEHAVIOR_DET_IOU = float(os.getenv('BEHAVIOR_DET_IOU', '0.45'))
    BEHAVIOR_DET_PERSON_MATCH_MIN_IOU = float(os.getenv('BEHAVIOR_DET_PERSON_MATCH_MIN_IOU', '0.14'))
    BEHAVIOR_DET_PEN_BOOK_WRITING_BOOST = float(os.getenv('BEHAVIOR_DET_PEN_BOOK_WRITING_BOOST', '0.22'))

    # 行为证据策略：骨架优先 + 写字/玩手机需检测到物体
    BEHAVIOR_POSE_FIRST_HEAD_DOWN = os.getenv('BEHAVIOR_POSE_FIRST_HEAD_DOWN', 'true').lower() in ('1', 'true', 'yes')
    BEHAVIOR_CHAT_REQUIRE_POSE_YAW = os.getenv('BEHAVIOR_CHAT_REQUIRE_POSE_YAW', 'true').lower() in ('1', 'true', 'yes')
    BEHAVIOR_HAND_RAISE_REQUIRE_POSE = os.getenv('BEHAVIOR_HAND_RAISE_REQUIRE_POSE', 'true').lower() in ('1', 'true', 'yes')
    BEHAVIOR_REQUIRE_PEN_FOR_WRITING = os.getenv('BEHAVIOR_REQUIRE_PEN_FOR_WRITING', 'true').lower() in ('1', 'true', 'yes')
    BEHAVIOR_REQUIRE_PHONE_FOR_PHONE = os.getenv('BEHAVIOR_REQUIRE_PHONE_FOR_PHONE', 'true').lower() in ('1', 'true', 'yes')
    BEHAVIOR_PHONE_USE_DURATION_SEC = float(os.getenv('BEHAVIOR_PHONE_USE_DURATION_SEC', '1.2'))
    ATTENTION_CLS_BLEND_WEIGHT_POSE_RELIABLE = float(os.getenv('ATTENTION_CLS_BLEND_WEIGHT_POSE_RELIABLE', '0.38'))
    ATTENTION_SCORE_CAP_PHONE = float(os.getenv('ATTENTION_SCORE_CAP_PHONE', '4.5'))

    # 监控帧质量 / 误检过滤（手挡镜头、失焦）
    MONITOR_FRAME_QUALITY_ENABLED = os.getenv('MONITOR_FRAME_QUALITY_ENABLED', 'true').lower() in ('1', 'true', 'yes')
    MONITOR_FRAME_MIN_LAPLACIAN = float(os.getenv('MONITOR_FRAME_MIN_LAPLACIAN', '22.0'))
    MONITOR_FRAME_MIN_LUMA = float(os.getenv('MONITOR_FRAME_MIN_LUMA', '18.0'))
    MONITOR_FRAME_MAX_LUMA = float(os.getenv('MONITOR_FRAME_MAX_LUMA', '252.0'))
    MONITOR_FRAME_MIN_STD = float(os.getenv('MONITOR_FRAME_MIN_STD', '8.0'))
    MONITOR_BRIGHT_SCENE_LUMA = float(os.getenv('MONITOR_BRIGHT_SCENE_LUMA', '210.0'))
    MONITOR_BACKLIGHT_EDGE_LUMA_MIN = float(os.getenv('MONITOR_BACKLIGHT_EDGE_LUMA_MIN', '185.0'))
    MONITOR_BACKLIGHT_CENTER_DARK_RATIO = float(os.getenv('MONITOR_BACKLIGHT_CENTER_DARK_RATIO', '0.72'))
    MONITOR_MAX_LOW_TEXTURE_BLOCK_RATIO = float(os.getenv('MONITOR_MAX_LOW_TEXTURE_BLOCK_RATIO', '0.82'))
    MONITOR_BLOCK_LAPLACIAN_MIN = float(os.getenv('MONITOR_BLOCK_LAPLACIAN_MIN', '18.0'))
    MONITOR_FACE_MIN_YUNET_SCORE = float(os.getenv('MONITOR_FACE_MIN_YUNET_SCORE', '0.45'))
    MONITOR_FACE_MIN_BLUR = float(os.getenv('MONITOR_FACE_MIN_BLUR', '42.0'))
    MONITOR_FACE_MIN_ASPECT = float(os.getenv('MONITOR_FACE_MIN_ASPECT', '0.62'))
    MONITOR_FACE_MAX_ASPECT = float(os.getenv('MONITOR_FACE_MAX_ASPECT', '1.55'))
    MONITOR_FACE_REQUIRE_LANDMARKS = os.getenv('MONITOR_FACE_REQUIRE_LANDMARKS', 'true').lower() in ('1', 'true', 'yes')
    MONITOR_RESULT_HOLD_SEC = float(os.getenv('MONITOR_RESULT_HOLD_SEC', '1.2'))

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
    MONITOR_PERSIST_MIN_INTERVAL_SEC = float(os.getenv('MONITOR_PERSIST_MIN_INTERVAL_SEC', '0.8'))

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
            ConfigValidator.validate_positive(cls.VISION_POSE_IMGSZ, "VISION_POSE_IMGSZ")
            ConfigValidator.validate_range(cls.VISION_POSE_CONF, 0.0, 1.0, "VISION_POSE_CONF")
            ConfigValidator.validate_range(cls.VISION_POSE_IOU, 0.0, 1.0, "VISION_POSE_IOU")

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
            ConfigValidator.validate_range(cls.HIGH_ATTENTION_MIN, 0.0, 10.0, "HIGH_ATTENTION_MIN")
            ConfigValidator.validate_range(cls.MEDIUM_ATTENTION_MIN, 0.0, 10.0, "MEDIUM_ATTENTION_MIN")
            ConfigValidator.validate_range(cls.ATTENTION_FUSION_BASE_SCORE, 0.0, 10.0, "ATTENTION_FUSION_BASE_SCORE")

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

    @staticmethod
    def _odbc_escape(value: str) -> str:
        """转义 ODBC 连接串中的特殊字符（; { }），避免密码截断。"""
        text = str(value)
        if any(ch in text for ch in ';{}'):
            return '{' + text.replace('}', '}}') + '}'
        return text

    @classmethod
    def get_database_connection_string(cls) -> str:
        """Generate database connection string"""
        base = (
            f"DRIVER={{{cls.DB_DRIVER}}};"
            f"SERVER={cls.DB_SERVER};"
            f"DATABASE={cls.DB_DATABASE};"
        )
        if cls.DB_USER:
            return (
                base
                + f"UID={cls._odbc_escape(cls.DB_USER)};"
                + f"PWD={cls._odbc_escape(cls.DB_PASSWORD)};"
            )
        return base + f"Trusted_Connection={cls.DB_TRUSTED_CONNECTION};"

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
                'pose_model': cls.VISION_POSE_MODEL,
                'pose_imgsz': cls.VISION_POSE_IMGSZ,
                'pose_use_track': cls.VISION_POSE_USE_TRACK,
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

        # 数据库认证方式校验：SQL 账号认证必须提供用户名和密码
        if cls.DB_USER and not cls.DB_PASSWORD:
            raise ConfigValidationError("DB_PASSWORD is required when DB_USER is set")
        if str(cls.DB_TRUSTED_CONNECTION).lower() in ('no', 'false', '0') and not cls.DB_USER:
            raise ConfigValidationError(
                "DB_TRUSTED_CONNECTION=no requires DB_USER and DB_PASSWORD (SQL authentication)"
            )

        # 生产环境必须启用 Secure Cookie（HTTPS 部署）
        if not cls.COOKIE_SECURE:
            raise ConfigValidationError(
                "COOKIE_SECURE must be true in production (HTTPS deployment)"
            )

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