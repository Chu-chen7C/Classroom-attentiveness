"""Classroom student face-template cache for monitoring hot path."""
from __future__ import annotations

import threading
import time
from typing import Optional

from app.database import execute_query

_students_cache_lock = threading.Lock()
_students_cache = {}  # classroom_id -> {'ts': float, 'rows': list[dict]}
_students_cache_ttl_sec = 30.0


def invalidate_students_cache(classroom_id: Optional[int] = None):
    """
    Invalidate classroom student feature cache used by monitoring analyze API.
    If classroom_id is None, clear all classroom caches.
    """
    with _students_cache_lock:
        if classroom_id is None:
            _students_cache.clear()
            return
        _students_cache.pop(int(classroom_id), None)


def get_cached_students_for_classroom(classroom_id: int):
    now = time.time()
    with _students_cache_lock:
        entry = _students_cache.get(classroom_id)
        if entry and (now - entry.get('ts', 0.0)) <= _students_cache_ttl_sec:
            return entry.get('rows') or []
    students = execute_query(
        """SELECT s.id, s.student_number, s.real_name, s.seat_row,
                  s.seat_col, s.face_features
           FROM Students s
           WHERE s.classroom_id = ? AND s.face_registered = 1""",
        (int(classroom_id),)
    )
    rows = [dict(s) for s in students] if students else []
    with _students_cache_lock:
        _students_cache[classroom_id] = {'ts': now, 'rows': rows}
    return rows
