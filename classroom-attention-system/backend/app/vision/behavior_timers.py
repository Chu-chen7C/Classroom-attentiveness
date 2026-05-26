"""Per-track temporal behavior timers (head down, eyes closed, chat side, stillness)."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Optional

from app.config import Config


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


_track_timers: Dict[int, Dict[str, Any]] = defaultdict(dict)


def _get_track(track_id: int) -> Dict[str, Any]:
    tr = _track_timers.get(track_id)
    if tr is None:
        tr = {
            'last_ts': None,
            'head_down_sec': 0.0,
            'eye_closed_sec': 0.0,
            'chat_side_sec': 0.0,
            'phone_use_sec': 0.0,
            'stillness_sec': 0.0,
            'head_positions': [],
        }
        _track_timers[track_id] = tr
    return tr


def update_behavior_timers(
    track_id: Optional[int],
    now_ts: float,
    *,
    head_down: bool = False,
    eye_closed: bool = False,
    chat_side: bool = False,
    phone_use: bool = False,
    head_xy: Optional[tuple] = None,
) -> Dict[str, Any]:
    """Update wall-clock timers for a track. Returns durations and event flags."""
    if track_id is None:
        return {
            'head_down_duration_sec': 0.0,
            'eye_closed_duration_sec': 0.0,
            'chat_side_duration_sec': 0.0,
            'phone_use_duration_sec': 0.0,
            'stillness_duration_sec': 0.0,
            'long_head_down': False,
            'long_eye_closed': False,
            'chat_side_confirmed': False,
            'phone_use_confirmed': False,
            'stillness_confirmed': False,
        }

    tr = _get_track(int(track_id))
    last = tr.get('last_ts')
    dt = 0.0
    if last is not None and now_ts > last:
        dt = min(0.5, now_ts - last)

    if head_down:
        tr['head_down_sec'] = float(tr.get('head_down_sec', 0.0)) + dt
    else:
        tr['head_down_sec'] = 0.0

    if eye_closed:
        tr['eye_closed_sec'] = float(tr.get('eye_closed_sec', 0.0)) + dt
    else:
        tr['eye_closed_sec'] = 0.0

    if chat_side:
        tr['chat_side_sec'] = float(tr.get('chat_side_sec', 0.0)) + dt
    else:
        tr['chat_side_sec'] = 0.0

    if phone_use:
        tr['phone_use_sec'] = float(tr.get('phone_use_sec', 0.0)) + dt
    else:
        tr['phone_use_sec'] = 0.0

    stillness = False
    if head_xy is not None:
        positions = tr.get('head_positions') or []
        positions.append((float(head_xy[0]), float(head_xy[1])))
        if len(positions) > 8:
            positions = positions[-8:]
        tr['head_positions'] = positions
        if len(positions) >= 5:
            movement = 0.0
            for i in range(1, len(positions)):
                dx = positions[i][0] - positions[i - 1][0]
                dy = positions[i][1] - positions[i - 1][1]
                movement += (dx * dx + dy * dy) ** 0.5
            still_thr = _cfg_float('BEHAVIOR_STILLNESS_PX', 5.0)
            stillness = movement < still_thr

    if stillness:
        tr['stillness_sec'] = float(tr.get('stillness_sec', 0.0)) + dt
    else:
        tr['stillness_sec'] = 0.0

    tr['last_ts'] = now_ts

    head_down_sec = float(tr['head_down_sec'])
    eye_closed_sec = float(tr['eye_closed_sec'])
    chat_side_sec = float(tr['chat_side_sec'])
    phone_use_sec = float(tr.get('phone_use_sec', 0.0))
    stillness_sec = float(tr['stillness_sec'])

    head_down_dur = _cfg_float('BEHAVIOR_HEAD_DOWN_DURATION_SEC', 3.0)
    eye_closed_dur = _cfg_float('BEHAVIOR_EYE_CLOSED_DURATION_SEC', 2.0)
    chat_dur = _cfg_float('BEHAVIOR_CHAT_SIDE_DURATION_SEC', 1.5)
    phone_dur = _cfg_float('BEHAVIOR_PHONE_USE_DURATION_SEC', 1.2)
    still_dur = _cfg_float('BEHAVIOR_STILLNESS_DURATION_SEC', 4.0)

    return {
        'head_down_duration_sec': round(head_down_sec, 2),
        'eye_closed_duration_sec': round(eye_closed_sec, 2),
        'chat_side_duration_sec': round(chat_side_sec, 2),
        'phone_use_duration_sec': round(phone_use_sec, 2),
        'stillness_duration_sec': round(stillness_sec, 2),
        'long_head_down': head_down_sec >= head_down_dur,
        'long_eye_closed': eye_closed_sec >= eye_closed_dur,
        'chat_side_confirmed': chat_side_sec >= chat_dur,
        'phone_use_confirmed': phone_use_sec >= phone_dur,
        'stillness_confirmed': stillness_sec >= still_dur,
    }


def prune_stale_timers(now_ts: float, max_idle_sec: float = 8.0) -> None:
    stale = []
    for tid, tr in _track_timers.items():
        last = tr.get('last_ts')
        if last is None or (now_ts - last) > max_idle_sec:
            stale.append(tid)
    for tid in stale:
        _track_timers.pop(tid, None)
