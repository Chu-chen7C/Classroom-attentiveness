"""
Persist monitoring frame results to SQL Server (BehaviorDetail + AttentionData).
Uses pyodbc via app.database — no other database engines.
"""
from __future__ import annotations

import logging
import threading
import time
import json
from typing import Any, Dict, List, Optional

from app.config import Config
from app.database import execute_insert, execute_one, execute_update, execute_query

logger = logging.getLogger(__name__)

_persist_lock = threading.Lock()
_last_emit: Dict[str, float] = {}
_valid_student_cache: Dict[int, float] = {}
_CACHE_TTL = 60.0
_DEBUG_LOG_PATH = r'D:\专注度\debug-07de84.log'


def _debug_log(message: str, data: dict, hypothesis_id: str):
    # region agent log
    try:
        payload = {
            'sessionId': '07de84',
            'runId': 'pre-fix',
            'hypothesisId': hypothesis_id,
            'location': 'backend/app/services/monitor_persist.py',
            'message': message,
            'data': data,
            'timestamp': int(time.time() * 1000),
        }
        with open(_DEBUG_LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(json.dumps(payload, ensure_ascii=False) + '\n')
    except Exception:
        pass
    # endregion

_EXPR_SCORES = {
    'forward': 9,
    'smile': 8.5,
    'mouth_open': 6,
    'frown': 3,
    'eyes_closed': 2,
    'head_down': 1,
}
_POST_SCORES = {
    'forward_sitting': 9,
    'turn_side': 6,
    'obvious_side': 3,
    'lie_on_desk': 1,
}


def _map_expression_to_db(ui: Optional[str]) -> str:
    key = (ui or 'neutral').lower()
    return {
        'neutral': 'forward',
        'sad': 'head_down',
        'sleepy': 'eyes_closed',
        'happy': 'smile',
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


def _verify_student_exists(student_id: int, classroom_id: int) -> bool:
    now = time.perf_counter()
    cache_key = (student_id, classroom_id)
    if cache_key in _valid_student_cache:
        if now - _valid_student_cache[cache_key] < _CACHE_TTL:
            return True
    row = execute_one(
        "SELECT 1 AS ok FROM Students WHERE id = ? AND classroom_id = ?",
        (int(student_id), int(classroom_id)),
    )
    if row:
        _valid_student_cache[cache_key] = now
        if len(_valid_student_cache) > 500:
            cutoff = now - _CACHE_TTL * 2
            for k in list(_valid_student_cache.keys()):
                if _valid_student_cache[k] < cutoff:
                    del _valid_student_cache[k]
        return True
    return False


def persist_monitoring_frame(
    classroom_id: int,
    session_id: Optional[str],
    faces: List[Dict[str, Any]],
    require_session: bool = False,
    apply_throttle: bool = True,
) -> Dict[str, Any]:
    """
    Insert BehaviorDetail for each face (unknown students allowed with NULL student_id).
    Insert AttentionData only for matched enrolled students (schema requires student_id).
    """
    stats = {
        'behaviorRows': 0,
        'attentionRows': 0,
        'skippedThrottle': 0,
        'errors': [],
    }
    if not faces:
        return stats
    _debug_log('persist_frame_start', {
        'classroomId': int(classroom_id),
        'sessionIdPresent': bool(session_id),
        'faces': len(faces),
        'matchedStudentFaces': sum(1 for f in faces if (f.get('matched_student') or {}).get('id') not in (None, '')),
        'applyThrottle': bool(apply_throttle),
    }, 'H4')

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
    attention_added = 0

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
            att = float(face.get('attention_score') or 0.0)
            level = (face.get('attention_level') or 'medium').lower()
            if level not in ('high', 'medium', 'low'):
                level = 'medium'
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

            if student_id is None:
                continue

            if not _verify_student_exists(student_id, classroom_id):
                logger.debug('[monitor_persist] student_id %s not found in classroom %s, skip AttentionData', student_id, classroom_id)
                continue

            expr_s = float(_EXPR_SCORES.get(expr_db, 5))
            post_s = float(_POST_SCORES.get(post_db, 5))
            try:
                execute_insert(
                    """INSERT INTO AttentionData
                       (session_id, classroom_id, student_id,
                        expression_type, expression_score,
                        posture_type, posture_score,
                        attention_score, attention_level, confidence, timestamp)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())""",
                    (
                        session_id,
                        int(classroom_id),
                        student_id,
                        expr_db,
                        expr_s,
                        post_db,
                        post_s,
                        round(att, 2),
                        level,
                        conf_f if conf_f is not None else 0.85,
                    ),
                )
                stats['attentionRows'] += 1
                attention_added += 1
            except Exception as e:
                logger.warning('[monitor_persist] AttentionData insert failed: %s', e)
                stats['errors'].append(f'attention_data:{str(e)[:180]}')

        if session_id and attention_added > 0:
            try:
                execute_update(
                    """UPDATE ClassSessions
                       SET total_records = total_records + ?
                       WHERE session_id = ? AND classroom_id = ?""",
                    (attention_added, session_id, int(classroom_id)),
                )
            except Exception as e:
                logger.debug('[monitor_persist] session counter update skipped: %s', e)

    _debug_log('persist_frame_done', {
        'classroomId': int(classroom_id),
        'behaviorRows': int(stats.get('behaviorRows') or 0),
        'attentionRows': int(stats.get('attentionRows') or 0),
        'skippedThrottle': int(stats.get('skippedThrottle') or 0),
        'errorCount': len(stats.get('errors') or []),
    }, 'H5')
    return stats
