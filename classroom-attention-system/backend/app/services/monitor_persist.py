"""
Persist monitoring frame results to SQL Server (BehaviorDetail is the only write target).
Uses pyodbc via app.database — no other database engines.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional

from app.config import Config
from app.database import execute_insert, execute_one

logger = logging.getLogger(__name__)

_persist_lock = threading.Lock()
_last_emit: Dict[str, float] = {}
_CACHE_TTL = 60.0


def _map_expression_to_db(ui: Optional[str]) -> str:
    """库字段 expression_type：仅表达头部姿态（forward / head_down），保留旧值兼容。"""
    key = (ui or 'forward').lower()
    return {
        'forward': 'forward',
        'head_down': 'head_down',
        'neutral': 'forward',
        'happy': 'forward',
        # 旧版眼部取值统一归并到非低头
        'eyes_open': 'forward',
        'eyes_closed': 'forward',
        'eyes_partial': 'forward',
        'sleepy': 'forward',
        'sad': 'head_down',
    }.get(key, 'forward')


def _map_posture_to_db(ui: Optional[str]) -> str:
    key = (ui or 'sitting_upright').lower()
    return {
        'sitting_upright': 'forward_sitting',
        'turning_head': 'turn_side',
        'slouching': 'lie_on_desk',
        'leaning_back': 'obvious_side',
    }.get(key, 'forward_sitting')


def _throttle_key(session_id: Optional[str], student_id: Optional[int], track_id: Optional[int]) -> str:
    sid = str(student_id) if student_id is not None else f't{track_id if track_id is not None else 0}'
    return f"{session_id or 'none'}:{sid}"


def _should_emit(key: str, now: float) -> bool:
    interval = float(getattr(Config, 'MONITOR_PERSIST_MIN_INTERVAL_SEC', 1.5))
    prev = _last_emit.get(key, 0.0)
    if now - prev >= interval:
        _last_emit[key] = now
        if len(_last_emit) > 800:
            cutoff = now - 600.0
            for k in list(_last_emit.keys()):
                if _last_emit[k] < cutoff:
                    del _last_emit[k]
        return True
    return False


def verify_active_session(session_id: str, classroom_id: int) -> bool:
    row = execute_one(
        """SELECT 1 AS ok FROM ClassSessions
           WHERE session_id = ? AND classroom_id = ? AND status = 'active'""",
        (session_id, int(classroom_id)),
    )
    return bool(row)


def persist_monitoring_frame(
    classroom_id: int,
    session_id: Optional[str],
    faces: List[Dict[str, Any]],
    require_session: bool = False,
    apply_throttle: bool = True,
) -> Dict[str, Any]:
    """
    Insert BehaviorDetail for each face (unknown students allowed with NULL student_id).
    AttentionData 是兼容视图，不再写入。
    """
    stats = {
        'behaviorRows': 0,
        'attentionRows': 0,
        'skippedThrottle': 0,
        'errors': [],
    }
    if not faces:
        return stats

    if require_session:
        if not session_id:
            stats['errors'].append('session_required')
            return stats
        if not verify_active_session(session_id, classroom_id):
            stats['errors'].append('invalid_or_inactive_session')
            return stats

    if session_id and not require_session:
        if not verify_active_session(session_id, classroom_id):
            session_id = None
            stats['errors'].append('session_cleared_invalid')

    now = time.perf_counter()

    with _persist_lock:
        for face in faces:
            bbox = face.get('bbox') or [0, 0, 0, 0]
            if len(bbox) < 4:
                bbox = [0, 0, 0, 0]
            fx, fy, fw, fh = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
            ms = face.get('matched_student') or {}
            student_id = None
            if isinstance(ms, dict) and ms.get('id') not in (None, ''):
                try:
                    student_id = int(ms['id'])
                except (TypeError, ValueError):
                    student_id = None

            track_id = face.get('track_id')
            try:
                tid = int(track_id) if track_id is not None else None
            except (TypeError, ValueError):
                tid = None

            key = _throttle_key(session_id, student_id, tid)
            if apply_throttle and not _should_emit(key, now):
                stats['skippedThrottle'] += 1
                continue

            expr_db = _map_expression_to_db(face.get('expression_type'))
            post_db = _map_posture_to_db(face.get('posture_type'))
            from app.services.attention_scoring import finalize_attention

            att, level = finalize_attention(float(face.get('attention_score') or 0.0))
            conf = face.get('confidence')
            try:
                conf_f = float(conf) if conf is not None else None
            except (TypeError, ValueError):
                conf_f = None
            state_type = face.get('state_type')

            def _fangle(v: Any) -> Optional[float]:
                if v is None:
                    return None
                try:
                    return round(float(v), 3)
                except (TypeError, ValueError):
                    return None

            pitch_v = _fangle(face.get('pitch_deg'))
            yaw_v = _fangle(face.get('yaw_deg'))
            roll_v = _fangle(face.get('roll_deg'))

            try:
                execute_insert(
                    """INSERT INTO BehaviorDetail
                       (classroom_id, student_id, session_id, track_id,
                        pitch_deg, yaw_deg, roll_deg,
                        face_x, face_y, face_w, face_h,
                        state_type, attention_score, attention_level,
                        expression_type, posture_type, confidence)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        int(classroom_id),
                        student_id,
                        session_id,
                        tid,
                        pitch_v,
                        yaw_v,
                        roll_v,
                        fx, fy, fw, fh,
                        state_type,
                        round(att, 2),
                        level,
                        expr_db,
                        post_db,
                        conf_f,
                    ),
                )
                stats['behaviorRows'] += 1
            except Exception as e:
                logger.warning('[monitor_persist] BehaviorDetail insert failed: %s', e)
                stats['errors'].append(f'behavior_detail:{str(e)[:180]}')

    return stats
