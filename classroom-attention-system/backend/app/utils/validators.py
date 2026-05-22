"""
数据验证工具模块
提供常用的输入验证函数和装饰器
"""
import re
from functools import wraps
from typing import Any, Callable, Dict, List, Optional, Tuple, Type, Union
from flask import request, jsonify

# 正则表达式模式
USERNAME_PATTERN = re.compile(r'^[a-zA-Z0-9_\u4e00-\u9fa5]{3,20}$')
EMAIL_PATTERN = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')
STUDENT_NUMBER_PATTERN = re.compile(r'^[0-9]{4,20}$')

# 验证配置
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 50
USERNAME_MIN_LENGTH = 3
USERNAME_MAX_LENGTH = 20
STUDENT_NAME_MIN_LENGTH = 2
STUDENT_NAME_MAX_LENGTH = 20


class ValidationError(Exception):
    """验证错误异常"""
    def __init__(self, message: str, field: str = None):
        self.message = message
        self.field = field
        super().__init__(message)


def validate_username(username: str) -> Tuple[bool, str]:
    """
    验证用户名格式

    Args:
        username: 用户名字符串

    Returns:
        (是否有效, 错误消息) 的元组

    Examples:
        >>> validate_username('admin')
        (True, '')

        >>> validate_username('ab')
        (False, '用户名长度必须在3-20之间')
    """
    if not username:
        return False, '用户名不能为空'

    if len(username) < USERNAME_MIN_LENGTH:
        return False, f'用户名长度不能少于{USERNAME_MIN_LENGTH}位'

    if len(username) > USERNAME_MAX_LENGTH:
        return False, f'用户名长度不能超过{USERNAME_MAX_LENGTH}位'

    if not USERNAME_PATTERN.match(username):
        return False, '用户名格式无效（支持中文、字母、数字、下划线，3-20字符）'

    return True, ''


def validate_password(password: str) -> Tuple[bool, str]:
    """
    验证密码强度

    Args:
        password: 密码字符串

    Returns:
        (是否有效, 错误消息) 的元组
    """
    if not password:
        return False, '密码不能为空'

    if len(password) < PASSWORD_MIN_LENGTH:
        return False, f'密码长度不能少于{PASSWORD_MIN_LENGTH}位'

    if len(password) > PASSWORD_MAX_LENGTH:
        return False, f'密码长度不能超过{PASSWORD_MAX_LENGTH}位'

    # 可选：添加更复杂的密码规则
    # if not re.search(r'[A-Z]', password):
    #     return False, '密码必须包含至少一个大写字母'
    # if not re.search(r'[a-z]', password):
    #     return False, '密码必须包含至少一个小写字母'
    # if not re.search(r'[0-9]', password):
    #     return False, '密码必须包含至少一个数字'

    return True, ''


def validate_email(email: str) -> Tuple[bool, str]:
    """
    验证邮箱格式

    Args:
        email: 邮箱地址

    Returns:
        (是否有效, 错误消息) 的元组
    """
    if not email:
        return False, '邮箱不能为空'

    if not EMAIL_PATTERN.match(email):
        return False, '邮箱格式无效'

    return True, ''


def validate_student_number(student_number: str) -> Tuple[bool, str]:
    """
    验证学号格式

    Args:
        student_number: 学号

    Returns:
        (是否有效, 错误消息) 的元组
    """
    if not student_number:
        return False, '学号不能为空'

    if not STUDENT_NUMBER_PATTERN.match(student_number):
        return False, '学号格式无效（4-20位数字）'

    return True, ''


def validate_student_name(name: str) -> Tuple[bool, str]:
    """
    验证学生姓名格式

    Args:
        name: 学生姓名

    Returns:
        (是否有效, 错误消息) 的元组
    """
    if not name:
        return False, '姓名不能为空'

    if len(name) < STUDENT_NAME_MIN_LENGTH:
        return False, f'姓名长度不能少于{STUDENT_NAME_MIN_LENGTH}位'

    if len(name) > STUDENT_NAME_MAX_LENGTH:
        return False, f'姓名长度不能超过{STUDENT_NAME_MAX_LENGTH}位'

    if not re.match(r'^[\u4e00-\u9fa5a-zA-Z]+$', name):
        return False, '姓名只能包含中文和字母'

    return True, ''


def validate_required_fields(data: dict, required_fields: List[str]) -> List[str]:
    """
    验证必填字段是否存在

    Args:
        data: 请求数据字典
        required_fields: 必填字段列表

    Returns:
        缺失字段列表
    """
    missing = [field for field in required_fields if field not in data or data[field] is None]
    return missing


def validate_field_types(data: dict, field_types: Dict[str, Type]) -> List[Tuple[str, Type]]:
    """
    验证字段类型是否正确

    Args:
        data: 请求数据字典
        field_types: 字段名到类型的映射

    Returns:
        (字段名, 期望类型) 的列表，表示类型不匹配的字段
    """
    mismatched = []
    for field, expected_type in field_types.items():
        if field in data and data[field] is not None:
            # 处理 Union 类型
            if hasattr(expected_type, '__origin__'):  # Union 类型
                actual_type = type(data[field])
                if actual_type not in expected_type.__args__:
                    mismatched.append((field, expected_type))
            elif not isinstance(data[field], expected_type):
                mismatched.append((field, expected_type))
    return mismatched


def validate_request_data(required_fields: Optional[List[str]] = None,
                          field_types: Optional[Dict[str, Type]] = None,
                          custom_validators: Optional[Dict[str, Callable]] = None):
    """
    请求数据验证装饰器

    Args:
        required_fields: 必填字段列表
        field_types: 字段类型映射
        custom_validators: 自定义验证器映射 {字段名: 验证函数}

    Examples:
        @validate_request_data(
            required_fields=['username', 'password'],
            field_types={'username': str, 'password': str},
            custom_validators={'username': validate_username, 'password': validate_password}
        )
        def register():
            # 处理注册逻辑
            pass
    """
    def decorator(f: Callable) -> Callable:
        @wraps(f)
        def wrapper(*args, **kwargs):
            data = request.get_json()

            if not data:
                return jsonify({'error': '请求体不能为空', 'code': 400}), 400

            # 验证必填字段
            if required_fields:
                missing = validate_required_fields(data, required_fields)
                if missing:
                    return jsonify({
                        'error': f'缺少必填字段: {", ".join(missing)}',
                        'code': 400
                    }), 400

            # 验证字段类型
            if field_types:
                mismatched = validate_field_types(data, field_types)
                if mismatched:
                    field_names = [f for f, _ in mismatched]
                    return jsonify({
                        'error': f'字段类型错误: {", ".join(field_names)}',
                        'code': 400
                    }), 400

            # 自定义验证
            if custom_validators:
                for field, validator in custom_validators.items():
                    if field in data:
                        is_valid, error_msg = validator(data[field])
                        if not is_valid:
                            return jsonify({
                                'error': error_msg,
                                'code': 400,
                                'field': field
                            }), 400

            return f(*args, **kwargs)
        return wrapper
    return decorator


def validate_positive_integer(value: Any, field_name: str = '值') -> Tuple[bool, str]:
    """
    验证是否为正整数

    Args:
        value: 待验证的值
        field_name: 字段名称（用于错误消息）

    Returns:
        (是否有效, 错误消息) 的元组
    """
    try:
        num = int(value)
        if num <= 0:
            return False, f'{field_name}必须是正整数'
        return True, ''
    except (ValueError, TypeError):
        return False, f'{field_name}必须是整数'


def validate_range(value: Any, min_val: float, max_val: float, field_name: str = '值') -> Tuple[bool, str]:
    """
    验证值是否在指定范围内

    Args:
        value: 待验证的值
        min_val: 最小值
        max_val: 最大值
        field_name: 字段名称（用于错误消息）

    Returns:
        (是否有效, 错误消息) 的元组
    """
    try:
        num = float(value)
        if num < min_val or num > max_val:
            return False, f'{field_name}必须在 {min_val} 到 {max_val} 之间'
        return True, ''
    except (ValueError, TypeError):
        return False, f'{field_name}必须是数字'


def sanitize_string(value: str, max_length: Optional[int] = None) -> str:
    """
    清理字符串（去除前后空格，限制长度）

    Args:
        value: 输入字符串
        max_length: 最大长度，None 表示不限制

    Returns:
        清理后的字符串
    """
    if not isinstance(value, str):
        return str(value)

    cleaned = value.strip()
    if max_length is not None and len(cleaned) > max_length:
        cleaned = cleaned[:max_length]

    return cleaned
