"""登录失败限流：同一 IP + 用户名连续失败 5 次后锁定 5 分钟。

单进程内存实现，适用于当前单实例部署；多实例部署时应替换为 Redis。
"""
import threading
import time
from typing import Dict, List, Tuple

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 300

_lock = threading.Lock()
_failures: Dict[str, List[float]] = {}


def _prune(key: str, now: float) -> List[float]:
    stamps = [stamp for stamp in _failures.get(key, []) if now - stamp < WINDOW_SECONDS]
    if stamps:
        _failures[key] = stamps
    else:
        _failures.pop(key, None)
    return stamps


def check_login_allowed(key: str) -> Tuple[bool, int]:
    """返回 (是否允许登录, 剩余锁定秒数)。"""
    now = time.time()
    with _lock:
        stamps = _prune(key, now)
        if len(stamps) >= MAX_ATTEMPTS:
            retry = int(WINDOW_SECONDS - (now - stamps[0])) + 1
            return False, max(retry, 1)
        return True, 0


def record_login_failure(key: str) -> None:
    now = time.time()
    with _lock:
        stamps = _prune(key, now)
        stamps.append(now)
        _failures[key] = stamps


def clear_login_failures(key: str) -> None:
    with _lock:
        _failures.pop(key, None)
