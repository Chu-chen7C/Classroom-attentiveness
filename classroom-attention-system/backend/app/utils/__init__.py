"""
工具模块
提供认证、验证、日期时间处理等通用功能
"""

# 认证相关
from .auth import (
    hash_password,
    verify_password,
    generate_token,
    decode_token,
    token_required,
    teacher_required
)

# 日期时间工具
from .datetime import (
    format_datetime,
    parse_datetime,
    format_duration,
    get_time_range_of_day,
    get_week_range
)

# 验证工具
from .validators import (
    validate_username,
    validate_password,
    validate_email,
    validate_student_number,
    validate_student_name,
    validate_required_fields,
    validate_field_types,
    validate_request_data,
    validate_positive_integer,
    validate_range,
    sanitize_string,
    ValidationError
)

# SQL 查询构建器
from .query_builder import (
    QueryBuilder,
    TimelineQueryBuilder,
    SessionQueryBuilder
)

# 性能监控
from .performance_monitor import (
    PerformanceMonitor,
    FrameStats,
    FPSLimiter,
    timed_execution,
    performance_monitor
)

__all__ = [
    # 认证
    'hash_password',
    'verify_password',
    'generate_token',
    'decode_token',
    'token_required',
    'teacher_required',
    # 日期时间
    'format_datetime',
    'parse_datetime',
    'format_duration',
    'get_time_range_of_day',
    'get_week_range',
    # 验证
    'validate_username',
    'validate_password',
    'validate_email',
    'validate_student_number',
    'validate_student_name',
    'validate_required_fields',
    'validate_field_types',
    'validate_request_data',
    'validate_positive_integer',
    'validate_range',
    'sanitize_string',
    'ValidationError',
    # 查询构建器
    'QueryBuilder',
    'TimelineQueryBuilder',
    'SessionQueryBuilder',
    # 性能监控
    'PerformanceMonitor',
    'FrameStats',
    'FPSLimiter',
    'timed_execution',
    'performance_monitor',
]
