"""运行时指标：帧处理、推理耗时、持久化、错误与滚动 FPS。

单进程内存实现，供 /api/system/metrics 与监控页诊断使用。
"""
import threading
import time
from collections import deque
from typing import Any, Dict, Optional

_lock = threading.Lock()
_started_at = time.time()
_frame_times: deque = deque(maxlen=1200)

_state: Dict[str, Any] = {
    'framesTotal': 0,
    'framesBusy': 0,
    'framesError': 0,
    'inferenceMsSum': 0.0,
    'inferenceSamples': 0,
    'inferenceMaxMs': 0.0,
    'persistBehaviorRows': 0,
    'persistAttentionRows': 0,
    'lastFrameAt': None,
    'lastPersistAt': None,
    'lastError': None,
}


def record_frame(duration_ms: Optional[float] = None, busy: bool = False, error: Optional[str] = None) -> None:
    """记录一次分析请求；busy 表示因上一帧未处理完而跳过。"""
    now = time.time()
    with _lock:
        if busy:
            _state['framesBusy'] += 1
            return
        _state['framesTotal'] += 1
        _frame_times.append(now)
        _state['lastFrameAt'] = now
        if duration_ms is not None:
            _state['inferenceMsSum'] += float(duration_ms)
            _state['inferenceSamples'] += 1
            _state['inferenceMaxMs'] = max(_state['inferenceMaxMs'], float(duration_ms))
        if error:
            _state['framesError'] += 1
            _state['lastError'] = str(error)[:300]


def record_persist(stats: Optional[Dict[str, Any]] = None) -> None:
    """记录一次持久化结果。"""
    if not stats:
        return
    with _lock:
        _state['persistBehaviorRows'] += int(stats.get('behaviorRows') or 0)
        _state['persistAttentionRows'] += int(stats.get('attentionRows') or 0)
        _state['lastPersistAt'] = time.time()


def snapshot() -> Dict[str, Any]:
    """返回可直接 JSON 序列化的指标快照（最近 60 秒 FPS）。"""
    now = time.time()
    with _lock:
        recent = [stamp for stamp in _frame_times if now - stamp <= 60]
        fps = round(len(recent) / 60.0, 2)
        avg_ms = (
            round(_state['inferenceMsSum'] / _state['inferenceSamples'], 1)
            if _state['inferenceSamples'] else None
        )

        def _iso(value):
            return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(value)) if value else None

        return {
            'uptimeSeconds': int(now - _started_at),
            'fps60s': fps,
            'framesTotal': _state['framesTotal'],
            'framesBusy': _state['framesBusy'],
            'framesError': _state['framesError'],
            'inferenceAvgMs': avg_ms,
            'inferenceMaxMs': round(_state['inferenceMaxMs'], 1) if _state['inferenceSamples'] else None,
            'persistBehaviorRows': _state['persistBehaviorRows'],
            'persistAttentionRows': _state['persistAttentionRows'],
            'lastFrameAt': _iso(_state['lastFrameAt']),
            'lastPersistAt': _iso(_state['lastPersistAt']),
            'lastError': _state['lastError'],
        }
