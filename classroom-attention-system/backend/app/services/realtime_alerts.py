"""实时课堂警报。

基于最近窗口的帧级数据，给出「班级专注偏低 / 多人低头 / 持续低专注学生 /
识别率低 / 无数据」等提示。只做提示，不改动任何数据。
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from app.database import execute_one, execute_query
from app.services.attention_scoring import attention_thresholds

_LOW_STATE_SQL = "('head_down', 'eyes_closed', 'eyes_closed_both', 'eyes_closed_single')"


def _utc_offset() -> timedelta:
    return datetime.now() - datetime.utcnow()


def _behavior_metrics(classroom_id: int, start_utc: datetime, end_utc: datetime):
    thresholds = attention_thresholds()
    high_min = thresholds['high_min']
    medium_min = thresholds['medium_min']
    row = execute_one(
        f"""SELECT COUNT(*) AS samples,
                   AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score,
                   SUM(CASE WHEN attention_score >= ? THEN 1 ELSE 0 END) AS high_count,
                   SUM(CASE WHEN attention_score >= ? AND attention_score < ? THEN 1 ELSE 0 END) AS medium_count,
                   SUM(CASE WHEN state_type IN {_LOW_STATE_SQL} THEN 1 ELSE 0 END) AS low_state_count,
                   SUM(CASE WHEN student_id IS NULL THEN 1 ELSE 0 END) AS null_student_count,
                   MAX(recorded_at) AS last_at
            FROM BehaviorDetail
            WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?""",
        (high_min, medium_min, high_min, classroom_id, start_utc, end_utc),
    ) or {}
    samples = int(row.get('samples') or 0)
    return {
        'samples': samples,
        'avgScore': round(float(row['avg_score']), 2) if row.get('avg_score') is not None else None,
        'highRate': round(int(row.get('high_count') or 0) * 100.0 / samples, 1) if samples else 0.0,
        'lowStateRate': round(int(row.get('low_state_count') or 0) * 100.0 / samples, 1) if samples else 0.0,
        'nullStudentRate': round(int(row.get('null_student_count') or 0) * 100.0 / samples, 1) if samples else 0.0,
        'lastAt': row.get('last_at'),
    }


def _attention_metrics(classroom_id: int, start_local: datetime, end_local: datetime):
    row = execute_one(
        """SELECT COUNT(*) AS samples,
                  AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score,
                  SUM(CASE WHEN attention_level = 'high' THEN 1 ELSE 0 END) AS high_count,
                  MAX(timestamp) AS last_at
           FROM AttentionData
           WHERE classroom_id = ? AND timestamp >= ? AND timestamp <= ?""",
        (classroom_id, start_local, end_local),
    ) or {}
    samples = int(row.get('samples') or 0)
    return {
        'samples': samples,
        'avgScore': round(float(row['avg_score']), 2) if row.get('avg_score') is not None else None,
        'highRate': round(int(row.get('high_count') or 0) * 100.0 / samples, 1) if samples else 0.0,
        'lowStateRate': None,
        'nullStudentRate': None,
        'lastAt': row.get('last_at'),
    }


def _sustained_low_students(
    classroom_id: int,
    start_utc: datetime,
    end_utc: datetime,
    medium_min: float,
    min_samples: int = 20,
) -> List[Dict[str, Any]]:
    rows = execute_query(
        """SELECT b.student_id, s.real_name,
                  AVG(CAST(b.attention_score AS DECIMAL(9,4))) AS avg_score,
                  COUNT(*) AS samples
           FROM BehaviorDetail b
           JOIN Students s ON s.id = b.student_id
           WHERE b.classroom_id = ? AND b.recorded_at >= ? AND b.recorded_at <= ?
             AND b.student_id IS NOT NULL
           GROUP BY b.student_id, s.real_name
           HAVING COUNT(*) >= ?""",
        (classroom_id, start_utc, end_utc, min_samples),
    ) or []
    result = []
    for row in rows:
        avg = float(row['avg_score'])
        if avg < medium_min:
            result.append({
                'studentId': str(row['student_id']),
                'name': row['real_name'],
                'avgScore': round(avg, 2),
                'samples': int(row['samples']),
            })
    result.sort(key=lambda item: item['avgScore'])
    return result


def build_realtime_alerts(classroom_id: int, window_minutes: int = 10) -> Dict[str, Any]:
    window_minutes = max(3, min(int(window_minutes), 60))
    now_local = datetime.now()
    start_local = now_local - timedelta(minutes=window_minutes)
    offset = _utc_offset()

    metrics = _behavior_metrics(
        classroom_id,
        start_local - offset,
        now_local - offset,
    )
    source = 'behavior'
    if metrics['samples'] == 0:
        metrics = _attention_metrics(classroom_id, start_local, now_local)
        source = 'attention'

    thresholds = attention_thresholds()
    medium_min = float(thresholds['medium_min'])
    alerts: List[Dict[str, Any]] = []

    if metrics['samples'] == 0:
        alerts.append({
            'code': 'no_data',
            'level': 'info',
            'title': f'近 {window_minutes} 分钟没有采集到数据',
            'detail': '可能摄像头未开启、画面无人，或监控页未在运行。',
        })
    else:
        if metrics['avgScore'] is not None and metrics['avgScore'] < medium_min:
            alerts.append({
                'code': 'class_low',
                'level': 'warning',
                'title': '全班专注度偏低',
                'detail': f"近 {window_minutes} 分钟平均 {metrics['avgScore']} 分，"
                          f"低于中等阈值 {medium_min}。建议插入提问或短暂互动。",
            })

        if metrics['lowStateRate'] is not None and metrics['lowStateRate'] >= 40:
            alerts.append({
                'code': 'posture_low',
                'level': 'warning',
                'title': '多人低头 / 闭眼',
                'detail': f"低头或闭眼占比 {metrics['lowStateRate']}%，"
                          f"可能存在疲劳期，可安排短休或切换讲授方式。",
            })

        if source == 'behavior':
            sustained = _sustained_low_students(
                classroom_id,
                start_local - offset,
                now_local - offset,
                medium_min,
            )
            if len(sustained) >= 3:
                names = '、'.join(item['name'] for item in sustained[:5])
                more = f" 等 {len(sustained)} 人" if len(sustained) > 5 else ''
                alerts.append({
                    'code': 'students_low',
                    'level': 'warning',
                    'title': f'{len(sustained)} 名学生持续低专注',
                    'detail': f"{names}{more} 在本窗口均分低于 {medium_min}，建议点名互动。",
                    'students': sustained[:5],
                })

        if metrics['nullStudentRate'] is not None and metrics['nullStudentRate'] >= 50:
            alerts.append({
                'code': 'low_recognition',
                'level': 'info',
                'title': '人脸识别率偏低',
                'detail': f"未识别到身份的帧占 {metrics['nullStudentRate']}%，"
                          f"建议检查人脸录入与摄像头视角。",
            })

    return {
        'classroomId': str(classroom_id),
        'windowMinutes': window_minutes,
        'source': source,
        'generatedAt': now_local.isoformat(timespec='seconds'),
        'metrics': {
            'samples': metrics['samples'],
            'avgScore': metrics['avgScore'],
            'highRate': metrics['highRate'],
            'lastAt': metrics['lastAt'].isoformat(timespec='seconds') if metrics['lastAt'] else None,
        },
        'alerts': alerts,
    }
