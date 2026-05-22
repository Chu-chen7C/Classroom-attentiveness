"""
日期时间工具函数模块
提供统一的日期格式化和时间处理功能
"""
from datetime import datetime
from typing import Optional, Tuple


def format_datetime(dt: Optional[datetime], fmt: str = '%Y-%m-%d %H:%M:%S') -> Optional[str]:
    """
    格式化日期时间为字符串

    Args:
        dt: 日期时间对象或字符串
        fmt: 目标格式，默认为 '%Y-%m-%d %H:%M:%S'

    Returns:
        格式化后的字符串，如果输入为 None 则返回 None

    Examples:
        >>> format_datetime(datetime(2024, 1, 1, 12, 30, 45))
        '2024-01-01 12:30:45'

        >>> format_datetime('2024-01-01 12:30:45')
        '2024-01-01 12:30:45'

        >>> format_datetime(None)
        None
    """
    if dt is None:
        return None

    # 如果是字符串，尝试解析为 datetime
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace('T', ' '))
        except (ValueError, TypeError):
            # 解析失败，返回原字符串
            return dt

    return dt.strftime(fmt)


def parse_datetime(dt_str: Optional[str], fmt: str = '%Y-%m-%d %H:%M:%S') -> Optional[datetime]:
    """
    解析日期时间字符串为 datetime 对象

    Args:
        dt_str: 日期时间字符串
        fmt: 字符串格式，默认为 '%Y-%m-%d %H:%M:%S'

    Returns:
        datetime 对象，如果输入为 None 或解析失败则返回 None
    """
    if dt_str is None:
        return None

    if isinstance(dt_str, datetime):
        return dt_str

    try:
        return datetime.strptime(dt_str, fmt)
    except (ValueError, TypeError):
        # 尝试使用 ISO 格式解析
        try:
            return datetime.fromisoformat(dt_str.replace('T', ' '))
        except (ValueError, TypeError):
            return None


def format_duration(seconds: float) -> str:
    """
    格式化时长为人类可读格式

    Args:
        seconds: 时长（秒）

    Returns:
        格式化后的时长字符串

    Examples:
        >>> format_duration(3661)
        '1小时1分1秒'

        >>> format_duration(65)
        '1分5秒'
    """
    if seconds < 0:
        return '0秒'

    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)

    parts = []
    if hours > 0:
        parts.append(f'{hours}小时')
    if minutes > 0:
        parts.append(f'{minutes}分')
    if secs > 0 or not parts:
        parts.append(f'{secs}秒')

    return ''.join(parts)


def get_time_range_of_day(date: Optional[datetime] = None) -> Tuple[datetime, datetime]:
    """
    获取指定日期的开始和结束时间

    Args:
        date: 日期对象，默认为今天

    Returns:
        (当天开始时间, 当天结束时间) 的元组
    """
    if date is None:
        date = datetime.now()

    start = date.replace(hour=0, minute=0, second=0, microsecond=0)
    end = date.replace(hour=23, minute=59, second=59, microsecond=999999)
    return start, end


def get_week_range(date: Optional[datetime] = None) -> Tuple[datetime, datetime]:
    """
    获取指定日期所在周的开始和结束时间（周一到周日）

    Args:
        date: 日期对象，默认为今天

    Returns:
        (周一开始时间, 周日结束时间) 的元组
    """
    if date is None:
        date = datetime.now()

    # 获取周一（weekday 0 = 周一）
    start = date - timedelta(days=date.weekday())
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)

    # 获取周日
    end = start + timedelta(days=6)
    end = end.replace(hour=23, minute=59, second=59, microsecond=999999)

    return start, end
