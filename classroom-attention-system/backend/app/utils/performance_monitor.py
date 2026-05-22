"""
性能监控工具 - 用于追踪FPS、延迟和系统资源使用
"""
import time
import logging
import functools
from collections import deque
from typing import Dict, Any, Optional, Callable
from dataclasses import dataclass, field

logger = logging.getLogger('PerformanceMonitor')


@dataclass
class FrameStats:
    """单帧处理统计"""
    timestamp: float = field(default_factory=time.perf_counter)
    processing_time_ms: float = 0.0
    detection_time_ms: float = 0.0
    recognition_time_ms: float = 0.0
    tracking_time_ms: float = 0.0
    face_count: int = 0
    skipped: bool = False


class PerformanceMonitor:
    """
    性能监控器 - 追踪系统性能和帧处理统计
    """

    def __init__(self, window_size: int = 30):
        self.window_size = window_size
        self.frame_history: deque = deque(maxlen=window_size)
        self.last_frame_time: Optional[float] = None
        self.current_fps: float = 0.0
        self.target_fps: int = 15
        self._system_stats: Dict[str, float] = {
            'cpu_percent': 0.0,
            'memory_percent': 0.0,
            'last_update': 0.0
        }

    def record_frame(self, stats: FrameStats):
        """记录帧处理统计"""
        self.frame_history.append(stats)

        current_time = time.perf_counter()
        if self.last_frame_time is not None:
            delta = current_time - self.last_frame_time
            if delta > 0:
                instant_fps = 1.0 / delta
                self.current_fps = 0.7 * self.current_fps + 0.3 * instant_fps

        self.last_frame_time = current_time

    def get_stats(self) -> Dict[str, Any]:
        """获取性能统计"""
        if not self.frame_history:
            return {
                'fps': 0.0,
                'avg_processing_time_ms': 0.0,
                'target_fps': self.target_fps,
                'cpu_percent': 0.0,
                'memory_percent': 0.0
            }

        valid_frames = [f for f in self.frame_history if not f.skipped]
        if valid_frames:
            avg_time = sum(f.processing_time_ms for f in valid_frames) / len(valid_frames)
        else:
            avg_time = 0.0

        cpu, mem = self._get_system_load()

        return {
            'fps': round(self.current_fps, 1),
            'avg_processing_time_ms': round(avg_time, 1),
            'target_fps': self.target_fps,
            'frame_count': len(self.frame_history),
            'skipped_frames': sum(1 for f in self.frame_history if f.skipped),
            'cpu_percent': cpu,
            'memory_percent': mem,
            'performance_status': self._get_performance_status(avg_time, cpu, mem)
        }

    def _get_system_load(self) -> tuple:
        """获取系统负载（带缓存）"""
        current_time = time.perf_counter()

        if current_time - self._system_stats['last_update'] > 2.0:
            try:
                import psutil
                self._system_stats['cpu_percent'] = psutil.cpu_percent(interval=0.1)
                self._system_stats['memory_percent'] = psutil.virtual_memory().percent
                self._system_stats['last_update'] = current_time
            except ImportError:
                pass
            except Exception as e:
                logger.warning("获取系统负载失败: %s", e)

        return (
            self._system_stats['cpu_percent'],
            self._system_stats['memory_percent']
        )

    def _get_performance_status(self, avg_time: float, cpu: float, mem: float) -> str:
        """获取性能状态评估"""
        target_time = 1000.0 / max(1, self.target_fps)

        if avg_time > target_time * 1.5 or cpu > 85 or mem > 90:
            return 'critical'
        elif avg_time > target_time * 1.2 or cpu > 70 or mem > 80:
            return 'warning'
        else:
            return 'good'

    def should_skip_frame(self) -> bool:
        """根据性能状况决定是否跳过当前帧"""
        stats = self.get_stats()

        if stats['performance_status'] == 'critical':
            return len(self.frame_history) % 2 == 0

        return False

    def reset(self):
        """重置统计"""
        self.frame_history.clear()
        self.last_frame_time = None
        self.current_fps = 0.0


def timed_execution(name: str, monitor: Optional[PerformanceMonitor] = None):
    """
    装饰器 - 测量函数执行时间

    使用示例:
        @timed_execution("face_detection")
        def detect_faces(image):
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                elapsed_ms = (time.perf_counter() - start) * 1000
                logger.debug("[%s] 执行时间: %.1fms", name, elapsed_ms)
        return wrapper
    return decorator


class FPSLimiter:
    """
    FPS限制器 - 控制最大帧率
    """

    def __init__(self, target_fps: int = 15):
        self.target_fps = target_fps
        self.target_interval = 1.0 / target_fps
        self.last_frame_time: Optional[float] = None

    def wait(self):
        """等待以达到目标帧率"""
        current_time = time.perf_counter()

        if self.last_frame_time is not None:
            elapsed = current_time - self.last_frame_time
            sleep_time = self.target_interval - elapsed

            if sleep_time > 0:
                time.sleep(sleep_time)

        self.last_frame_time = time.perf_counter()

    def set_target_fps(self, fps: int):
        """设置目标FPS"""
        self.target_fps = max(1, fps)
        self.target_interval = 1.0 / self.target_fps


performance_monitor = PerformanceMonitor()
