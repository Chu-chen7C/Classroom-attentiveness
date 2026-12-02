"""AI 助教可调用的数据工具。

设计约束：
- 所有工具只读取教师本人有权限的班级数据；
- 每个工具返回 ``summary`` + ``data`` + ``evidence``，便于回答引用证据链；
- 只有 ``create_intervention`` 会写入数据，且仅创建待处理建议。
"""
import json
import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from app.config import Config
from app.database import execute_insert, execute_one, execute_query

logger = logging.getLogger(__name__)

VALID_SUGGESTION_TYPES = frozenset({
    'group_discussion', 'targeted_question', 'thinking_question', 'break',
})
VALID_PRIORITIES = frozenset({'P0', 'P1', 'P2', 'P3'})


def reference_now() -> datetime:
    """AI 助教的参照时间；配置 AGENT_REFERENCE_NOW 时以其为准（用于回看历史数据）。"""
    raw = str(getattr(Config, 'AGENT_REFERENCE_NOW', '') or '').strip()
    if raw:
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
            try:
                return datetime.strptime(raw, fmt)
            except ValueError:
                continue
    return datetime.now()


def _agent_now_sql() -> str:
    """SQL 中表示“当前时间”的表达式，回看模式下固定到参照时间。"""
    raw = str(getattr(Config, 'AGENT_REFERENCE_NOW', '') or '').strip()
    if not raw:
        return 'GETDATE()'
    return "CAST('%s' AS datetime2)" % reference_now().strftime('%Y-%m-%d %H:%M:%S')


def _now() -> str:
    return reference_now().strftime('%Y-%m-%d %H:%M:%S')


def _realtime_anchor(classroom_id: int) -> Optional[datetime]:
    """回看模式下的实时取数基准：用该班级最后一条采样时间，避免窗口内没有数据。"""
    raw = str(getattr(Config, 'AGENT_REFERENCE_NOW', '') or '').strip()
    if not raw:
        return None
    row = execute_one(
        'SELECT MAX(timestamp) AS last_ts FROM AttentionData WHERE classroom_id = ?',
        (classroom_id,),
    ) or {}
    last_ts = row.get('last_ts')
    return last_ts if isinstance(last_ts, datetime) else reference_now()


def _ok(
    summary: str,
    data: Dict[str, Any],
    evidence: List[str],
    links: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """构造成功结果，统一证据链结构。links 用于前端渲染可跳转页面。"""
    return {
        'ok': True,
        'summary': summary,
        'data': data,
        'evidence': evidence,
        'links': links or [],
        'generatedAt': _now(),
    }


def _fail(error: str, hint: str = '') -> Dict[str, Any]:
    return {'ok': False, 'error': error, 'hint': hint, 'generatedAt': _now()}


def _as_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(int(value), high))


def _owned_classroom(classroom_id: int, teacher_id: int) -> Optional[Dict[str, Any]]:
    """校验班级归属，防止跨教师访问。"""
    return execute_one(
        """SELECT id, name, student_count, course_type, status
           FROM Classrooms WHERE id = ? AND teacher_id = ?""",
        (classroom_id, teacher_id),
    )


def _resolve_classroom(ctx: Dict[str, Any], args: Dict[str, Any]) -> Any:
    """返回 (classroom_row, error_result)。"""
    classroom_id = _as_int(args.get('classroom_id'))
    if classroom_id is None:
        return None, _fail('缺少 classroom_id', '请先选择班级，或提供有效的班级 ID')
    row = _owned_classroom(classroom_id, int(ctx['teacher_id']))
    if not row:
        return None, _fail('班级不存在或无权访问', '只能查询本人创建的班级')
    return row, None


def _tool_list_classrooms(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """列出教师本人创建的班级。"""
    rows = execute_query(
        """SELECT id, name, course_type, student_count, status
           FROM Classrooms WHERE teacher_id = ? ORDER BY created_at DESC""",
        (int(ctx['teacher_id']),),
    )
    items = [
        {
            'classroomId': int(r['id']),
            'name': r['name'],
            'courseType': r['course_type'],
            'studentCount': int(r['student_count'] or 0),
            'status': r['status'],
        }
        for r in rows or []
    ]
    summary = f'共 {len(items)} 个班级' if items else '当前账号还没有创建班级'
    return _ok(summary, {'classrooms': items}, [f'数据源 Classrooms，按 teacher_id 过滤，共 {len(items)} 条'])


def _tool_classroom_overview(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """班级近 N 分钟专注概览，含低专注学生清单。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error

    minutes = _clamp(_as_int(args.get('minutes'), 10) or 10, 1, 60)
    from app.routes.attention import (
        _build_realtime_summary,
        _expression_display,
        _fetch_realtime_roster_snapshot,
    )
    from app.services.attention_scoring import finalize_attention

    rows = _fetch_realtime_roster_snapshot(
        int(classroom['id']), minutes, _realtime_anchor(int(classroom['id']))
    ) or []
    records: List[Dict[str, Any]] = []
    for row in rows:
        online = row.get('recorded_at') is not None
        if online:
            score, level = finalize_attention(float(row.get('attention_score') or 0))
        else:
            score, level = 0.0, 'offline'
        records.append({
            'studentNumber': row.get('student_number'),
            'name': row.get('real_name'),
            'score': round(float(score), 2),
            'level': level,
            'online': online,
            'expression': _expression_display(row.get('expression_type')),
            'posture': row.get('posture_type') or '',
            'stateType': row.get('state_type') or '',
            'timestamp': row.get('recorded_at').strftime('%Y-%m-%d %H:%M:%S')
            if row.get('recorded_at') is not None else None,
        })

    summary_stats = _build_realtime_summary(records, len(rows))
    low_students = sorted(
        [r for r in records if r['online'] and r['level'] == 'low'],
        key=lambda x: x['score'],
    )[:5]

    data = {
        'classroom': {
            'classroomId': int(classroom['id']),
            'name': classroom['name'],
        },
        'windowSeconds': 3,
        'windowMinutes': minutes,
        'summary': summary_stats,
        'lowAttentionStudents': low_students,
        'offlineCount': len(rows) - sum(1 for r in records if r['online']),
    }
    online_count = summary_stats.get('onlineCount', 0)
    if online_count == 0:
        summary = (
            '当前 3 秒窗口没有在线采样，无法判断当前课堂专注状态'
            '（可能尚未开始监控，或数据已超过 6 秒未更新）'
        )
    else:
        summary = (
            f"当前 3 秒窗口在线 {online_count} 人，平均专注度 "
            f"{summary_stats.get('avgScore', 0)} 分，低专注占比 "
            f"{summary_stats.get('lowRate', 0)}%"
        )
    evidence = [
        '时间口径：最近 3 秒窗口平均分（每 3 秒刷新一个状态）',
        f'数据源：BehaviorDetail 最近 {minutes} 分钟内最新锚点',
        f'样本量：在线 {online_count} / 录入 {len(rows)} 人',
        f"分档阈值：高 ≥ {Config.HIGH_ATTENTION_MIN}，中 ≥ {Config.MEDIUM_ATTENTION_MIN}",
    ]
    return _ok(summary, data, evidence)


def _tool_student_detail(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """单个学生近期专注表现与行为分布。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error

    student_key = str(args.get('student') or '').strip()
    if not student_key:
        return _fail('缺少 student 参数', '可传学号或姓名')

    student = execute_one(
        """SELECT id, student_number, real_name, seat_row, seat_col
           FROM Students
           WHERE classroom_id = ? AND (student_number = ? OR real_name = ?)""",
        (int(classroom['id']), student_key, student_key),
    )
    if not student:
        return _fail(f'班级中未找到学生：{student_key}', '请确认学号或姓名是否正确')

    days = _clamp(_as_int(args.get('days'), 7) or 7, 1, 30)
    student_id = int(student['id'])
    stats = execute_one(
        f"""SELECT COUNT(*) AS record_count,
                  AVG(attention_score) AS avg_score,
                  SUM(CASE WHEN attention_level = 'high' THEN 1 ELSE 0 END) AS high_count,
                  SUM(CASE WHEN attention_level = 'medium' THEN 1 ELSE 0 END) AS medium_count,
                  SUM(CASE WHEN attention_level = 'low' THEN 1 ELSE 0 END) AS low_count
           FROM AttentionData
           WHERE classroom_id = ? AND student_id = ?
             AND timestamp >= DATEADD(day, -?, {_agent_now_sql()})""",
        (int(classroom['id']), student_id, days),
    ) or {}
    record_count = int(stats.get('record_count') or 0)
    if record_count == 0:
        data = {
            'student': {'studentNumber': student['student_number'], 'name': student['real_name']},
            'days': days,
            'hasData': False,
        }
        return _ok(
            f"最近 {days} 天没有 {student['real_name']} 的专注度采样记录",
            data,
            [f'查询窗口：最近 {days} 天', '数据源 AttentionData，结果为空'],
        )

    total = record_count
    high_count = int(stats.get('high_count') or 0)
    medium_count = int(stats.get('medium_count') or 0)
    low_count = int(stats.get('low_count') or 0)
    avg_score = round(float(stats.get('avg_score') or 0), 2)

    distribution = execute_query(
        f"""SELECT expression_type, posture_type, COUNT(*) AS cnt
           FROM AttentionData
           WHERE classroom_id = ? AND student_id = ?
             AND timestamp >= DATEADD(day, -?, {_agent_now_sql()})
           GROUP BY expression_type, posture_type
           ORDER BY cnt DESC""",
        (int(classroom['id']), student_id, days),
    ) or []
    recent = execute_query(
        """SELECT TOP 8 attention_score, attention_level, expression_type, posture_type, timestamp
           FROM AttentionData
           WHERE classroom_id = ? AND student_id = ?
           ORDER BY timestamp DESC""",
        (int(classroom['id']), student_id),
    ) or []

    data = {
        'student': {'studentNumber': student['student_number'], 'name': student['real_name']},
        'days': days,
        'hasData': True,
        'avgScore': avg_score,
        'recordCount': total,
        'highRate': round(high_count / total * 100, 2),
        'mediumRate': round(medium_count / total * 100, 2),
        'lowRate': round(low_count / total * 100, 2),
        'behaviorDistribution': [
            {
                'expression': _expression_display(r.get('expression_type')),
                'posture': r.get('posture_type'),
                'count': int(r.get('cnt') or 0),
            }
            for r in distribution[:6]
        ],
        'recentRecords': [
            {
                'score': round(float(r.get('attention_score') or 0), 2),
                'level': r.get('attention_level'),
                'posture': r.get('posture_type'),
                'time': r['timestamp'].strftime('%Y-%m-%d %H:%M:%S')
                if r.get('timestamp') is not None else None,
            }
            for r in recent
        ],
    }
    summary = (
        f"最近 {days} 天 {student['real_name']}（{student['student_number']}）"
        f"平均 {avg_score} 分，高专注 {data['highRate']}%，低专注 {data['lowRate']}%，"
        f"共 {total} 条采样"
    )
    evidence = [
        f'查询窗口：最近 {days} 天',
        f'数据源 AttentionData，样本 {total} 条',
        '行为分布按表情类型与姿态类型统计，不构成学生人格评价',
    ]
    return _ok(summary, data, evidence)


def _tool_session_summary(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """最近课堂会话摘要。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error

    days = _clamp(_as_int(args.get('days'), 7) or 7, 1, 60)
    rows = execute_query(
        f"""SELECT TOP 5 session_id, start_time, end_time, status,
                  total_records, avg_attention_score,
                  high_attention_rate, medium_attention_rate, low_attention_rate
           FROM ClassSessions
           WHERE classroom_id = ? AND start_time >= DATEADD(day, -?, {_agent_now_sql()})
           ORDER BY start_time DESC""",
        (int(classroom['id']), days),
    ) or []
    sessions = [
        {
            'sessionId': r['session_id'],
            'startTime': r['start_time'].strftime('%Y-%m-%d %H:%M:%S') if r.get('start_time') else None,
            'endTime': r['end_time'].strftime('%Y-%m-%d %H:%M:%S') if r.get('end_time') else None,
            'status': r['status'],
            'totalRecords': int(r.get('total_records') or 0),
            'avgScore': round(float(r.get('avg_attention_score') or 0), 2),
            'highRate': round(float(r.get('high_attention_rate') or 0), 2),
            'mediumRate': round(float(r.get('medium_attention_rate') or 0), 2),
            'lowRate': round(float(r.get('low_attention_rate') or 0), 2),
        }
        for r in rows
    ]
    if not sessions:
        return _ok(
            f'最近 {days} 天没有课堂会话记录',
            {'sessions': [], 'days': days},
            [f'查询窗口：最近 {days} 天', '数据源 ClassSessions，结果为空'],
        )

    latest = sessions[0]
    summary = (
        f"最近 {days} 天共 {len(sessions)} 场会话，最近一场平均 "
        f"{latest['avgScore']} 分，低专注占比 {latest['lowRate']}%"
    )
    evidence = [
        f'查询窗口：最近 {days} 天',
        f'数据源 ClassSessions，取最近 {len(sessions)} 场',
        '会话汇总在结束时写入；进行中的会话统计可能尚未完成',
    ]
    return _ok(summary, {'sessions': sessions, 'days': days}, evidence)


def _tool_class_rankings(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """班级学生平均专注度排行（不做负面标签，仅排序）。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error

    days = _clamp(_as_int(args.get('days'), 7) or 7, 1, 60)
    rows = execute_query(
        f"""SELECT TOP 10 s.student_number, s.real_name,
                  AVG(ad.attention_score) AS avg_score,
                  COUNT(*) AS sample_count,
                  SUM(CASE WHEN ad.attention_level = 'low' THEN 1 ELSE 0 END) AS low_count
           FROM AttentionData ad
           JOIN Students s ON s.id = ad.student_id
           WHERE ad.classroom_id = ?
             AND ad.timestamp >= DATEADD(day, -?, {_agent_now_sql()})
           GROUP BY s.student_number, s.real_name
           ORDER BY avg_score DESC""",
        (int(classroom['id']), days),
    ) or []
    students = [
        {
            'rank': i + 1,
            'studentNumber': r['student_number'],
            'name': r['real_name'],
            'avgScore': round(float(r.get('avg_score') or 0), 2),
            'sampleCount': int(r.get('sample_count') or 0),
            'lowCount': int(r.get('low_count') or 0),
        }
        for i, r in enumerate(rows)
    ]
    summary = f'最近 {days} 天有 {len(students)} 名学生产生采样，已按平均专注度排序'
    evidence = [
        f'查询窗口：最近 {days} 天',
        f'数据源 AttentionData，取前 {len(students)} 名学生',
        '排名仅反映采样期内的平均分，不代表学生能力或态度',
    ]
    return _ok(summary, {'students': students, 'days': days}, evidence)


def _tool_attention_trends(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """班级或单个学生近 N 天的专注度趋势（按天聚合）与低专注时段分布，用于学情分析。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error

    days = _clamp(_as_int(args.get('days'), 7) or 7, 1, 30)
    student_key = str(args.get('student') or '').strip()

    student_filter = ''
    student_info: Optional[Dict[str, Any]] = None
    base_params: List[Any] = [int(classroom['id'])]
    if student_key:
        student = execute_one(
            """SELECT id, student_number, real_name
               FROM Students
               WHERE classroom_id = ? AND (student_number = ? OR real_name = ?)""",
            (int(classroom['id']), student_key, student_key),
        )
        if not student:
            return _fail(f'班级中未找到学生：{student_key}', '请确认学号或姓名是否正确')
        student_filter = ' AND student_id = ?'
        base_params.append(int(student['id']))
        student_info = student

    trend_params = base_params + [days]
    trend_rows = execute_query(
        f"""SELECT CONVERT(date, timestamp) AS day,
                   COUNT(*) AS samples,
                   AVG(attention_score) AS avg_score,
                   SUM(CASE WHEN attention_level = 'high' THEN 1 ELSE 0 END) AS high_count,
                   SUM(CASE WHEN attention_level = 'medium' THEN 1 ELSE 0 END) AS medium_count,
                   SUM(CASE WHEN attention_level = 'low' THEN 1 ELSE 0 END) AS low_count
            FROM AttentionData
            WHERE classroom_id = ?{student_filter}
              AND timestamp >= DATEADD(day, -?, {_agent_now_sql()})
            GROUP BY CONVERT(date, timestamp)
            ORDER BY day""",
        tuple(trend_params),
    ) or []

    daily: List[Dict[str, Any]] = []
    for row in trend_rows:
        daily.append({
            'day': row['day'].strftime('%Y-%m-%d') if row.get('day') is not None else None,
            'samples': int(row.get('samples') or 0),
            'avgScore': round(float(row.get('avg_score') or 0), 2),
            'highCount': int(row.get('high_count') or 0),
            'mediumCount': int(row.get('medium_count') or 0),
            'lowCount': int(row.get('low_count') or 0),
        })

    hour_rows = execute_query(
        f"""SELECT DATEPART(hour, timestamp) AS hour,
                   COUNT(*) AS samples,
                   AVG(attention_score) AS avg_score
            FROM AttentionData
            WHERE classroom_id = ?{student_filter}
              AND timestamp >= DATEADD(day, -?, {_agent_now_sql()})
            GROUP BY DATEPART(hour, timestamp)
            ORDER BY hour""",
        tuple(trend_params),
    ) or []
    by_hour = [
        {
            'hour': int(row.get('hour') or 0),
            'samples': int(row.get('samples') or 0),
            'avgScore': round(float(row.get('avg_score') or 0), 2),
        }
        for row in hour_rows
    ]
    low_hours = sorted([h for h in by_hour if h['samples'] >= 3], key=lambda x: x['avgScore'])[:3]

    total_samples = sum(d['samples'] for d in daily)
    if total_samples == 0:
        scope = f"{student_info['real_name']} " if student_info else ''
        return _ok(
            f"最近 {days} 天 {scope}没有专注度采样记录",
            {'days': days, 'hasData': False},
            [f'查询范围：最近 {days} 天'],
        )

    # 环比：最近一个有效日 vs 前一个有效日
    trend_direction = '数据不足，无法判断趋势'
    if len(daily) >= 2:
        prev, last = daily[-2], daily[-1]
        delta = last['avgScore'] - prev['avgScore']
        if delta >= 2.0:
            trend_direction = f"上升趋势（{prev['day']} {prev['avgScore']} → {last['day']} {last['avgScore']}）"
        elif delta <= -2.0:
            trend_direction = f"下降趋势（{prev['day']} {prev['avgScore']} → {last['day']} {last['avgScore']}）"
        else:
            trend_direction = f"基本持平（{prev['day']} {prev['avgScore']} → {last['day']} {last['avgScore']}）"

    scope_label = (
        f"{student_info['real_name']}（{student_info['student_number']}）" if student_info else f"班级「{classroom['name']}」"
    )
    summary = (
        f"最近 {days} 天 {scope_label}共 {total_samples} 条采样，"
        f"整体均值 {round(sum(d['avgScore'] * d['samples'] for d in daily) / total_samples, 2)} 分；{trend_direction}"
    )
    if low_hours:
        hours_text = '、'.join(f"{h['hour']}点({h['avgScore']}分)" for h in low_hours)
        summary += f"；低专注时段集中在：{hours_text}"

    data = {
        'days': days,
        'hasData': True,
        'student': (
            {'studentNumber': student_info['student_number'], 'name': student_info['real_name']}
            if student_info else None
        ),
        'dailyTrend': daily,
        'avgScoreByHour': by_hour,
        'lowestAttentionHours': low_hours,
        'trendDirection': trend_direction,
    }
    evidence = [
        f'时间范围：最近 {days} 天（按天聚合）',
        '数据源：AttentionData 表 attention_score / attention_level',
        '时段分布：仅统计样本数 ≥ 3 的小时，取均值最低的前 3 个时段',
    ]
    return _ok(summary, data, evidence)


def _tool_search_strategies(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """检索课堂干预策略知识库（RAG）。"""
    query = str(args.get('query') or '').strip()
    if not query:
        return _fail('缺少 query 参数', '请描述需要哪类课堂问题，例如“低专注占比升高怎么调整”')

    from app.services.rag_service import search

    result = search(query, top_k=_as_int(args.get('top_k')))
    items = [
        {
            'title': r['section'],
            'doc': r['doc'],
            'content': r['content'][:600],
            'score': r.get('score', 0),
        }
        for r in result.get('results') or []
    ]
    summary = result.get('message') or ''
    evidence = [
        f'检索方式：{result.get("retrieval")}',
        f'知识库文档数：{len({i["doc"] for i in items})}',
    ]
    return _ok(summary, {'query': query, 'results': items}, evidence)


def _tool_create_intervention(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """创建一条待处理的课堂干预建议（唯一写入工具）。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error

    title = str(args.get('title') or '').strip()
    description = str(args.get('description') or '').strip()
    if not title or not description:
        return _fail('缺少 title 或 description', '建议需包含标题与可执行说明')

    suggestion_type = str(args.get('suggestion_type') or 'targeted_question').strip()
    if suggestion_type not in VALID_SUGGESTION_TYPES:
        return _fail(f'不支持的 suggestion_type：{suggestion_type}',
                     '可选 group_discussion / targeted_question / thinking_question / break')
    priority = str(args.get('priority') or 'P1').strip().upper()
    if priority not in VALID_PRIORITIES:
        return _fail(f'不支持的 priority：{priority}', '可选 P0 / P1 / P2 / P3')

    duration = _clamp(_as_int(args.get('duration_minutes'), 5) or 5, 1, 30)
    from app.routes.attention import _get_classroom_summary

    stats = _get_classroom_summary(int(classroom['id']))
    trigger = f"[AI-AGENT] 教师通过 AI 助教创建；触发时平均专注度 {stats.get('avgScore', 0)}"
    suggestion_id = execute_insert(
        """INSERT INTO InteractionSuggestions
           (session_id, classroom_id, suggestion_type, title, description,
            duration_minutes, materials, trigger_condition, priority, status,
            before_attention_rate)
           VALUES (NULL, ?, ?, ?, ?, ?, '', ?, ?, 'pending', ?)""",
        (
            int(classroom['id']),
            suggestion_type,
            title[:200],
            description[:1000],
            duration,
            trigger[:500],
            priority,
            stats.get('avgScore', 0),
        ),
    )
    data = {
        'suggestionId': str(suggestion_id),
        'classroomId': int(classroom['id']),
        'type': suggestion_type,
        'priority': priority,
        'durationMinutes': duration,
        'status': 'pending',
    }
    summary = f'已创建待处理建议「{title[:40]}」，优先级 {priority}'
    evidence = [
        f'触发时平均专注度：{stats.get("avgScore", 0)} 分',
        '写入表 InteractionSuggestions，状态 pending，可在建议面板执行或关闭',
    ]
    return _ok(summary, data, evidence)


SECTION_TIMES = {
    1: (time(8, 0), time(8, 45)), 2: (time(8, 55), time(9, 40)),
    3: (time(10, 0), time(10, 45)), 4: (time(10, 55), time(11, 40)),
    5: (time(14, 0), time(14, 45)), 6: (time(14, 55), time(15, 40)),
    7: (time(16, 0), time(16, 45)), 8: (time(16, 55), time(17, 40)),
    9: (time(19, 0), time(19, 45)), 10: (time(19, 55), time(20, 40)),
    11: (time(20, 50), time(21, 35)), 12: (time(21, 45), time(22, 30)),
}


def _utc_offset() -> timedelta:
    return datetime.now() - datetime.utcnow()


def _tool_course_insights(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """按课表（星期 + 节次）对比各门课程的平均专注度，回答「哪节课最容易走神」。"""
    days = _clamp(_as_int(args.get('days'), 28) or 28, 1, 90)
    classroom_id = _as_int(args.get('classroom_id'))

    if classroom_id is not None:
        classroom, error = _resolve_classroom(ctx, args)
        if error:
            return error
        classrooms = [classroom]
    else:
        classrooms = execute_query(
            'SELECT id, name FROM Classrooms WHERE teacher_id = ?',
            (int(ctx['teacher_id']),),
        ) or []
    if not classrooms:
        return _fail('当前账号还没有班级', '请先在「班级管理」中创建班级')

    ids = [int(item['id']) for item in classrooms]
    classroom_names = {int(item['id']): item['name'] for item in classrooms}
    placeholders = ','.join('?' for _ in ids)

    schedules = execute_query(
        f"""SELECT id, classroom_id, course_name, weekday, section_start, section_end
            FROM ClassSchedules WHERE classroom_id IN ({placeholders})""",
        tuple(ids),
    ) or []
    if not schedules:
        return _fail('还没有课表数据', '请先在「我的课表」中创建课程，再对比各门课')

    sessions = execute_query(
        f"""SELECT TOP 800 classroom_id, start_time, avg_attention_score
            FROM ClassSessions
            WHERE classroom_id IN ({placeholders})
              AND start_time >= DATEADD(day, -?, GETDATE())
              AND avg_attention_score IS NOT NULL
              AND avg_attention_score > 0""",
        (*ids, days),
    ) or []

    by_classroom: Dict[int, List[Dict[str, Any]]] = {}
    for schedule in schedules:
        by_classroom.setdefault(int(schedule['classroom_id']), []).append(schedule)
    by_schedule = {int(schedule['id']): schedule for schedule in schedules}

    # 优先使用「课表绑定」的会话：教师从课表点「开始上课」后，会话带 schedule_id
    bound_rows = execute_query(
        f"""SELECT schedule_id, COUNT(*) AS sessions,
                   AVG(avg_attention_score) AS avg_score,
                   MIN(avg_attention_score) AS min_score
            FROM ClassSessions
            WHERE classroom_id IN ({placeholders})
              AND schedule_id IS NOT NULL
              AND start_time >= DATEADD(day, -?, GETDATE())
              AND avg_attention_score > 0
            GROUP BY schedule_id""",
        (*ids, days),
    ) or []

    stats: Dict[int, Dict[str, Any]] = {}
    matched_by = 'schedule_binding'
    for row in bound_rows:
        schedule = by_schedule.get(int(row['schedule_id']))
        count = int(row['sessions'] or 0)
        if not schedule or count <= 0:
            continue
        stats[int(schedule['id'])] = {
            'scheduleId': int(schedule['id']),
            'courseName': schedule['course_name'],
            'classroomName': classroom_names.get(int(schedule['classroom_id']), ''),
            'weekday': int(schedule['weekday']),
            'sectionStart': int(schedule['section_start']),
            'sectionEnd': int(schedule['section_end']),
            'sessions': count,
            'scoreSum': float(row['avg_score'] or 0) * count,
            'minScore': float(row['min_score']) if row['min_score'] is not None else None,
        }

    def _collect(require_window: bool) -> Dict[int, Dict[str, Any]]:
        stats: Dict[int, Dict[str, Any]] = {}
        for session in sessions:
            classroom_key = int(session['classroom_id'])
            start_time = session['start_time']
            weekday = start_time.isoweekday()
            for schedule in by_classroom.get(classroom_key, []):
                if int(schedule['weekday']) != weekday:
                    continue
                start_window = SECTION_TIMES.get(int(schedule['section_start']))
                end_window = SECTION_TIMES.get(int(schedule['section_end']))
                if not start_window or not end_window:
                    continue
                inside = start_window[0] <= start_time.time() <= end_window[1]
                if require_window and not inside:
                    continue
                key = int(schedule['id'])
                item = stats.setdefault(key, {
                    'scheduleId': key,
                    'courseName': schedule['course_name'],
                    'classroomName': classroom_names.get(classroom_key, ''),
                    'weekday': weekday,
                    'sectionStart': int(schedule['section_start']),
                    'sectionEnd': int(schedule['section_end']),
                    'sessions': 0,
                    'scoreSum': 0.0,
                    'minScore': None,
                })
                score = float(session['avg_attention_score'])
                item['sessions'] += 1
                item['scoreSum'] += score
                item['minScore'] = score if item['minScore'] is None else min(item['minScore'], score)
                break
        return stats

    if not stats:
        stats = _collect(True)
        matched_by = 'weekday_section'
    if not stats:
        # 历史数据的监控会话时间可能没对齐课表节次，退化为「按星期」匹配
        stats = _collect(False)
        matched_by = 'weekday'
    if not stats:
        # 连星期都对不上时（数据与课表完全错位），按「星期 + 时段」给出可比较的结论
        slot_stats: Dict[str, Dict[str, Any]] = {}
        weekday_cn = ['一', '二', '三', '四', '五', '六', '日']
        for session in sessions:
            start_time = session['start_time']
            hour = start_time.hour
            period = '上午' if hour < 12 else ('下午' if hour < 18 else '晚上')
            label = f"周{weekday_cn[start_time.isoweekday() - 1]}{period}"
            item = slot_stats.setdefault(label, {
                'scheduleId': None,
                'courseName': label,
                'classroomName': classroom_names.get(int(session['classroom_id']), ''),
                'weekday': start_time.isoweekday(),
                'sectionStart': None,
                'sectionEnd': None,
                'sessions': 0,
                'scoreSum': 0.0,
                'minScore': None,
            })
            score = float(session['avg_attention_score'])
            item['sessions'] += 1
            item['scoreSum'] += score
            item['minScore'] = score if item['minScore'] is None else min(item['minScore'], score)
        if slot_stats:
            stats = dict(enumerate(slot_stats.values()))
            matched_by = 'time_slot'

    if not stats:
        return _fail(
            f'近 {days} 天没有可对比的课堂数据',
            '需要先积累课堂会话，且课表要与上课时间对应',
        )

    rows = []
    for item in stats.values():
        rows.append({
            'scheduleId': item['scheduleId'],
            'courseName': item['courseName'],
            'classroomName': item['classroomName'],
            'weekday': item['weekday'],
            'sectionStart': item['sectionStart'],
            'sectionEnd': item['sectionEnd'],
            'sessions': item['sessions'],
            'avgScore': round(item['scoreSum'] / item['sessions'], 2),
            'minScore': round(item['minScore'], 2),
        })
    rows.sort(key=lambda row: row['avgScore'])
    worst = rows[0]
    if matched_by == 'time_slot':
        summary = (
            f"近 {days} 天最容易走神的时段：{worst['courseName']}（平均 {worst['avgScore']} 分，"
            f"{worst['sessions']} 节样本）"
        )
    else:
        summary = (
            f"近 {days} 天最容易走神的课：{worst['courseName']}（周{worst['weekday']} 第"
            f"{worst['sectionStart']}-{worst['sectionEnd']} 节，平均 {worst['avgScore']} 分，"
            f"{worst['sessions']} 节样本）"
        )
    return _ok(
        summary,
        {'days': days, 'courses': rows[:10], 'worst': worst, 'best': rows[-1], 'matchedBy': matched_by},
        [
            f'按课表匹配 ClassSessions 后聚合，共 {len(rows)} 门课、{len(sessions)} 个会话',
            '匹配方式：课表绑定' if matched_by == 'schedule_binding' else (
                '匹配方式：星期+节次' if matched_by == 'weekday_section' else (
                    '匹配方式：按星期兜底（会话时间未对齐节次）' if matched_by == 'weekday'
                    else '匹配方式：按星期+时段兜底（课表与课堂数据未对齐）'
                )
            ),
            '平均分为会话均分的算术平均；样本少于 2 节的课程仅供参考',
        ],
    )


def _tool_student_weekly(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """查询某个学生最近 N 天的专注与互动表现，回答「张三这周怎么样」。"""
    student_key = str(args.get('student') or '').strip()
    if not student_key:
        return _fail('缺少 student 参数', '请提供学生姓名或学号')
    days = _clamp(_as_int(args.get('days'), 7) or 7, 1, 60)
    classroom_id = _as_int(args.get('classroom_id'))
    teacher_id = int(ctx['teacher_id'])

    if classroom_id is not None:
        classroom, error = _resolve_classroom(ctx, args)
        if error:
            return error
        student = execute_one(
            """SELECT s.id, s.real_name, s.student_number, s.classroom_id, c.name AS classroom_name
               FROM Students s JOIN Classrooms c ON c.id = s.classroom_id
               WHERE s.classroom_id = ? AND (s.real_name = ? OR s.student_number = ?)""",
            (int(classroom['id']), student_key, student_key),
        )
    else:
        student = execute_one(
            """SELECT TOP 1 s.id, s.real_name, s.student_number, s.classroom_id, c.name AS classroom_name
               FROM Students s JOIN Classrooms c ON c.id = s.classroom_id
               WHERE c.teacher_id = ? AND (s.real_name = ? OR s.student_number = ?)""",
            (teacher_id, student_key, student_key),
        )
    if not student:
        return _fail(f'没有找到学生：{student_key}', '请确认姓名或学号，必要时先指定 classroom_id')

    now = reference_now()
    offset = _utc_offset()
    start_local = now - timedelta(days=days)
    previous_start_local = start_local - timedelta(days=days)
    student_id = int(student['id'])

    def _window_stats(start, end):
        return execute_one(
            """SELECT AVG(attention_score) AS avg_score, COUNT(*) AS samples,
                      COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS minutes
               FROM BehaviorDetail
               WHERE student_id = ? AND recorded_at >= ? AND recorded_at < ?""",
            (student_id, start - offset, end - offset),
        ) or {}

    current = _window_stats(start_local, now)
    previous = _window_stats(previous_start_local, start_local)
    interactions = execute_one(
        """SELECT COUNT(*) AS answered,
                  SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct,
                  ISNULL(SUM(r.score), 0) AS score
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           WHERE r.student_id = ? AND q.question_type <> 'poll'
             AND r.responded_at >= ? AND r.responded_at < ?""",
        (student_id, start_local, now),
    ) or {}

    avg_score = round(float(current['avg_score']), 2) if current.get('avg_score') is not None else None
    prev_avg = round(float(previous['avg_score']), 2) if previous.get('avg_score') is not None else None
    delta = round(avg_score - prev_avg, 2) if avg_score is not None and prev_avg is not None else None
    answered = int(interactions.get('answered') or 0)
    correct = int(interactions.get('correct') or 0)
    accuracy = round(correct * 100.0 / answered, 1) if answered else 0.0
    minutes = int(current.get('minutes') or 0)

    parts = [f"{student['real_name']} 近 {days} 天"]
    parts.append(f"平均专注 {avg_score} 分" if avg_score is not None else '暂无专注数据')
    parts.append(f"专注时长 {minutes} 分钟")
    if answered:
        parts.append(f"互动 {answered} 次（正确率 {accuracy}%）")
    if delta is not None:
        parts.append(f"较前 {days} 天 {'+' if delta >= 0 else ''}{delta} 分")
    summary = '，'.join(parts)

    return _ok(
        summary,
        {
            'student': {
                'studentNumber': student['student_number'],
                'name': student['real_name'],
                'classroomName': student['classroom_name'],
            },
            'days': days,
            'avgScore': avg_score,
            'focusMinutes': minutes,
            'samples': int(current.get('samples') or 0),
            'previousAvgScore': prev_avg,
            'delta': delta,
            'interactions': answered,
            'accuracy': accuracy,
        },
        [
            f'统计窗口：{start_local.strftime("%Y-%m-%d %H:%M")} 至 {now.strftime("%Y-%m-%d %H:%M")}',
            '专注数据来自 BehaviorDetail，互动数据来自课堂互动；未识别时段不计入',
        ],
        links=[{'label': '班级管理', 'path': '/classes'}],
    )


def _tool_schedule_overview(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """列出班级课表，供 AI 回答「周三有什么课」这类问题。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error
    rows = execute_query(
        """SELECT id, course_name, lecturer, location, weekday,
                  section_start, section_end, start_date, end_date
           FROM ClassSchedules WHERE classroom_id = ?
           ORDER BY weekday, section_start""",
        (int(classroom['id']),),
    ) or []
    weekday_labels = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
    courses = [{
        'scheduleId': int(row['id']),
        'courseName': row['course_name'],
        'weekday': int(row['weekday']),
        'weekdayLabel': weekday_labels[int(row['weekday'])],
        'sectionStart': int(row['section_start']),
        'sectionEnd': int(row['section_end']),
        'lecturer': row.get('lecturer') or '',
        'location': row.get('location') or '',
        'startDate': row['start_date'].isoformat() if row.get('start_date') else None,
        'endDate': row['end_date'].isoformat() if row.get('end_date') else None,
    } for row in rows]
    summary = f"{classroom['name']} 共有 {len(courses)} 门课" if courses else f"{classroom['name']} 还没有课表"
    return _ok(summary, {'classroom': classroom['name'], 'courses': courses},
               [f'数据源 ClassSchedules，classroom_id={int(classroom["id"])}'],
               links=[{'label': '我的课表', 'path': '/schedule'}])


def _tool_student_interactions(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """查询某个学生的课堂互动表现（答题数、正确率、互动分、最近记录）。"""
    student_key = str(args.get('student') or '').strip()
    if not student_key:
        return _fail('缺少 student 参数', '请提供学生姓名或学号')
    days = _clamp(_as_int(args.get('days'), 30) or 30, 1, 90)
    classroom_id = _as_int(args.get('classroom_id'))

    if classroom_id is not None:
        classroom, error = _resolve_classroom(ctx, args)
        if error:
            return error
        student = execute_one(
            """SELECT s.id, s.real_name, s.student_number, c.name AS classroom_name
               FROM Students s JOIN Classrooms c ON c.id = s.classroom_id
               WHERE s.classroom_id = ? AND (s.real_name = ? OR s.student_number = ?)""",
            (int(classroom['id']), student_key, student_key),
        )
    else:
        student = execute_one(
            """SELECT TOP 1 s.id, s.real_name, s.student_number, c.name AS classroom_name
               FROM Students s JOIN Classrooms c ON c.id = s.classroom_id
               WHERE c.teacher_id = ? AND (s.real_name = ? OR s.student_number = ?)""",
            (int(ctx['teacher_id']), student_key, student_key),
        )
    if not student:
        return _fail(f'没有找到学生：{student_key}', '请确认姓名或学号')

    aggregate = execute_one(
        """SELECT COUNT(*) AS answered,
                  SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct,
                  ISNULL(SUM(r.score), 0) AS score
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           WHERE r.student_id = ? AND q.question_type <> 'poll'
             AND r.responded_at >= DATEADD(day, -?, GETDATE())""",
        (int(student['id']), days),
    ) or {}
    recent = execute_query(
        """SELECT TOP 5 i.title, q.stem, q.question_type, r.is_correct, r.score, r.responded_at
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           JOIN ClassInteractions i ON i.id = r.interaction_id
           WHERE r.student_id = ? AND r.responded_at >= DATEADD(day, -?, GETDATE())
           ORDER BY r.responded_at DESC""",
        (int(student['id']), days),
    ) or []

    answered = int(aggregate.get('answered') or 0)
    correct = int(aggregate.get('correct') or 0)
    accuracy = round(correct * 100.0 / answered, 1) if answered else 0.0
    summary = (
        f"{student['real_name']} 近 {days} 天答题 {answered} 次，"
        f"正确率 {accuracy}%，累计互动分 {round(float(aggregate.get('score') or 0), 2)}"
    )
    return _ok(
        summary,
        {
            'student': {'studentNumber': student['student_number'], 'name': student['real_name'],
                        'classroomName': student['classroom_name']},
            'days': days,
            'answered': answered,
            'correct': correct,
            'accuracy': accuracy,
            'score': round(float(aggregate.get('score') or 0), 2),
            'recent': [{
                'title': row['title'],
                'stem': row['stem'],
                'type': row['question_type'],
                'isCorrect': bool(row['is_correct']),
                'score': float(row['score'] or 0),
                'respondedAt': row['responded_at'].isoformat(timespec='minutes') if row['responded_at'] else None,
            } for row in recent],
        },
        [f'数据源 InteractionResponses，统计窗口近 {days} 天，已排除投票题'],
        links=[{'label': '班级管理', 'path': '/classes'}],
    )


def _tool_data_availability(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """告知班级有哪些日期的课堂数据，避免 AI 对空数据编造结论。"""
    classroom, error = _resolve_classroom(ctx, args)
    if error:
        return error
    classroom_id = int(classroom['id'])
    row = execute_one(
        """SELECT COUNT(*) AS frames, MIN(recorded_at) AS min_utc, MAX(recorded_at) AS max_utc,
                  COUNT(DISTINCT CAST(DATEADD(minute, 480, recorded_at) AS DATE)) AS days
           FROM BehaviorDetail WHERE classroom_id = ?""",
        (classroom_id,),
    ) or {}
    session_row = execute_one(
        'SELECT COUNT(*) AS sessions FROM ClassSessions WHERE classroom_id = ?',
        (classroom_id,),
    ) or {}
    frames = int(row.get('frames') or 0)
    if frames == 0:
        return _fail(f'{classroom["name"]} 还没有课堂数据', '需要先开启摄像头监控')
    min_local = row['min_utc'] + (datetime.now() - datetime.utcnow())
    max_local = row['max_utc'] + (datetime.now() - datetime.utcnow())
    summary = (
        f"{classroom['name']} 数据范围 {min_local:%Y-%m-%d} 至 {max_local:%Y-%m-%d}，"
        f"共 {frames} 帧、{int(session_row.get('sessions') or 0)} 个会话"
    )
    return _ok(
        summary,
        {
            'classroom': classroom['name'],
            'frames': frames,
            'days': int(row.get('days') or 0),
            'firstDate': min_local.strftime('%Y-%m-%d'),
            'lastDate': max_local.strftime('%Y-%m-%d'),
            'sessions': int(session_row.get('sessions') or 0),
        },
        ['数据源 BehaviorDetail（UTC 换算为本地日期）与 ClassSessions'],
        links=[{'label': '历史复盘', 'path': '/history'}],
    )


def _resolve_schedule(ctx: Dict[str, Any], args: Dict[str, Any]):
    """校验课程归属，返回 (schedule_row, error)。"""
    schedule_id = _as_int(args.get('schedule_id'))
    if schedule_id is None:
        return None, _fail('缺少 schedule_id', '请先提供课表课程 ID')
    row = execute_one(
        """SELECT s.id, s.classroom_id, s.course_name, s.weekday,
                  s.section_start, s.section_end, c.name AS classroom_name
           FROM ClassSchedules s JOIN Classrooms c ON c.id = s.classroom_id
           WHERE s.id = ? AND c.teacher_id = ?""",
        (int(schedule_id), int(ctx['teacher_id'])),
    )
    if not row:
        return None, _fail('课程不存在或无权访问', '只能查询本人班级的课表课程')
    return row, None


def _schedule_day(schedule: Dict[str, Any], args: Dict[str, Any]):
    raw = str(args.get('date') or '').strip()
    if raw:
        try:
            return datetime.strptime(raw[:10], '%Y-%m-%d').date(), None
        except ValueError:
            return None, _fail('date 格式应为 YYYY-MM-DD', '例如 2026-05-25')
    today = date.today()
    return today + timedelta(days=int(schedule['weekday']) - today.isoweekday()), None


def _schedule_window(schedule: Dict[str, Any], day):
    start_t = SECTION_TIMES.get(int(schedule['section_start']), (time(8, 0), None))[0]
    end_t = SECTION_TIMES.get(int(schedule['section_end']), (None, time(8, 45)))[1]
    start_local = datetime.combine(day, start_t)
    end_local = datetime.combine(day, end_t)
    offset = datetime.now() - datetime.utcnow()
    return start_local, end_local, start_local - offset, end_local - offset


def _tool_course_quality(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """某节课的数据质量：识别覆盖率、置信度、低覆盖学生与区域差异。"""
    schedule, error = _resolve_schedule(ctx, args)
    if error:
        return error
    day, date_error = _schedule_day(schedule, args)
    if date_error:
        return date_error
    start_local, end_local, utc_start, utc_end = _schedule_window(schedule, day)
    total_minutes = max(1, int((end_local - start_local).total_seconds() // 60) + 1)
    classroom_id = int(schedule['classroom_id'])

    frame_row = execute_one(
        """SELECT COUNT(*) AS frames,
                  SUM(CASE WHEN student_id IS NOT NULL THEN 1 ELSE 0 END) AS identified,
                  AVG(CAST(confidence AS FLOAT)) AS avg_confidence
           FROM BehaviorDetail
           WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?""",
        (classroom_id, utc_start, utc_end),
    ) or {}
    frames = int(frame_row.get('frames') or 0)
    identified = int(frame_row.get('identified') or 0)
    coverage = round(identified / frames, 3) if frames else 0.0
    confidence = round(float(frame_row['avg_confidence']), 3) if frame_row.get('avg_confidence') is not None else None

    if frames == 0:
        return _fail(
            f'{day} 这节课没有采集数据',
            '可先用 date 参数指定有数据的日期，或先开启课堂监控',
        )

    student_rows = execute_query(
        """SELECT s.real_name,
                  COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, b.recorded_at), 0)) AS minutes
           FROM Students s
           LEFT JOIN BehaviorDetail b
                  ON b.student_id = s.id AND b.classroom_id = ?
                 AND b.recorded_at >= ? AND b.recorded_at <= ?
           WHERE s.classroom_id = ?
           GROUP BY s.real_name""",
        (classroom_id, utc_start, utc_end, classroom_id),
    ) or []
    low_coverage = [
        row['real_name'] for row in student_rows
        if int(row['minutes'] or 0) < total_minutes * 0.5
    ]

    region_rows = execute_query(
        """WITH frames AS (
               SELECT attention_score, face_y, NTILE(3) OVER (ORDER BY face_y) AS band
               FROM BehaviorDetail
               WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?
                 AND student_id IS NOT NULL AND face_y IS NOT NULL
           )
           SELECT band, AVG(CAST(attention_score AS FLOAT)) AS avg_score
           FROM frames GROUP BY band ORDER BY band""",
        (classroom_id, utc_start, utc_end),
    ) or []
    scores = [float(row['avg_score']) for row in region_rows if row['avg_score'] is not None]
    region_gap = round(max(scores) - min(scores), 2) if len(scores) >= 2 else None

    notes = []
    if coverage < 0.6:
        notes.append(f'识别覆盖率仅 {round(coverage * 100)}%，结论需谨慎')
    if low_coverage:
        notes.append(f'{len(low_coverage)} 名学生覆盖不足 50%')
    if confidence is not None and confidence < 0.8:
        notes.append(f'平均置信度 {round(confidence * 100)}% 偏低')
    if region_gap is not None and region_gap >= 0.8:
        notes.append(f'画面上下区域平均专注度差 {region_gap} 分，可能存在视角差异')

    summary = (
        f"{schedule['course_name']}（{day}）识别覆盖率 {round(coverage * 100)}%，"
        f"已采集 {len(student_rows) - len(low_coverage)}/{len(student_rows)} 名学生"
        + (f"；{'；'.join(notes)}" if notes else '')
    )
    return _ok(
        summary,
        {
            'scheduleId': int(schedule['id']),
            'courseName': schedule['course_name'],
            'date': day.isoformat(),
            'frames': frames,
            'identifiedFrames': identified,
            'coverageRate': coverage,
            'avgConfidence': confidence,
            'studentCount': len(student_rows),
            'lowCoverageStudents': low_coverage[:8],
            'regionGap': region_gap,
            'notes': notes,
        },
        [f'数据源 BehaviorDetail，窗口 {start_local:%H:%M}-{end_local:%H:%M}（本地时间）'],
        links=[{
            'label': '查看课程数据',
            'path': f"/schedule/{int(schedule['id'])}/data?date={day.isoformat()}",
        }],
    )


def _tool_course_report(ctx: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """某节课的班级报告摘要：平均分、高/中/低占比、突出学生、互动量。"""
    schedule, error = _resolve_schedule(ctx, args)
    if error:
        return error
    day, date_error = _schedule_day(schedule, args)
    if date_error:
        return date_error
    start_local, end_local, utc_start, utc_end = _schedule_window(schedule, day)
    classroom_id = int(schedule['classroom_id'])

    rows = execute_query(
        """SELECT s.real_name, COUNT(*) AS samples,
                  AVG(b.attention_score) AS avg_score,
                  SUM(CASE WHEN b.attention_level = 'high' THEN 1 ELSE 0 END) AS high_count,
                  SUM(CASE WHEN b.attention_level = 'medium' THEN 1 ELSE 0 END) AS medium_count,
                  SUM(CASE WHEN b.attention_level = 'low' THEN 1 ELSE 0 END) AS low_count
           FROM BehaviorDetail b
           JOIN Students s ON s.id = b.student_id
           WHERE b.classroom_id = ? AND b.recorded_at >= ? AND b.recorded_at <= ?
           GROUP BY s.real_name""",
        (classroom_id, utc_start, utc_end),
    ) or []
    if not rows:
        return _fail(f'{day} 这节课没有采集到学生数据', '可用 date 指定其他日期，或先开启监控')

    total = sum(int(row['samples'] or 0) for row in rows)
    weighted = sum(float(row['avg_score'] or 0) * int(row['samples'] or 0) for row in rows)
    avg_score = round(weighted / total, 2) if total else None
    high = sum(int(row['high_count'] or 0) for row in rows)
    medium = sum(int(row['medium_count'] or 0) for row in rows)
    low = sum(int(row['low_count'] or 0) for row in rows)
    level_total = high + medium + low

    ordered = sorted(rows, key=lambda row: float(row['avg_score'] or 0), reverse=True)
    top = [{'name': row['real_name'], 'avgScore': round(float(row['avg_score']), 2)}
           for row in ordered[:3]]
    bottom = [{'name': row['real_name'], 'avgScore': round(float(row['avg_score']), 2)}
              for row in ordered[-3:][::-1]]
    interaction_row = execute_one(
        """SELECT COUNT(r.id) AS answered
           FROM ClassInteractions i
           LEFT JOIN InteractionResponses r ON r.interaction_id = i.id
           WHERE i.teacher_id = ? AND i.schedule_id = ? AND i.interaction_date = ?""",
        (int(ctx['teacher_id']), int(schedule['id']), day),
    ) or {}

    summary = (
        f"{schedule['course_name']}（{day}）班级平均 {avg_score} 分，"
        f"采集 {len(rows)} 人；高专注 {round(high * 100 / level_total, 1) if level_total else 0}%，"
        f"互动 {int(interaction_row.get('answered') or 0)} 次"
    )
    return _ok(
        summary,
        {
            'scheduleId': int(schedule['id']),
            'courseName': schedule['course_name'],
            'classroomName': schedule['classroom_name'],
            'date': day.isoformat(),
            'students': len(rows),
            'samples': total,
            'avgScore': avg_score,
            'highRate': round(high * 100.0 / level_total, 1) if level_total else 0.0,
            'mediumRate': round(medium * 100.0 / level_total, 1) if level_total else 0.0,
            'lowRate': round(low * 100.0 / level_total, 1) if level_total else 0.0,
            'topStudents': top,
            'lowStudents': bottom,
            'interactions': int(interaction_row.get('answered') or 0),
        },
        [f'数据源 BehaviorDetail，窗口 {start_local:%H:%M}-{end_local:%H:%M}（本地时间）'],
        links=[{
            'label': '查看课程数据',
            'path': f"/schedule/{int(schedule['id'])}/data?date={day.isoformat()}",
        }],
    )


TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        'type': 'function',
        'function': {
            'name': 'list_classrooms',
            'description': '列出当前教师创建的班级，获取 classroom_id。',
            'parameters': {'type': 'object', 'properties': {}, 'required': []},
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'classroom_overview',
            'description': '获取班级最近若干分钟的专注度概览、在线人数、低专注学生清单。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                    'minutes': {'type': 'integer', 'description': '时间窗口（分钟），1-60，默认 10'},
                },
                'required': ['classroom_id'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'student_detail',
            'description': '查询单个学生近期专注度、分档占比与行为分布；需提供学号或姓名。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                    'student': {'type': 'string', 'description': '学号或姓名'},
                    'days': {'type': 'integer', 'description': '统计天数，1-30，默认 7'},
                },
                'required': ['classroom_id', 'student'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'session_summary',
            'description': '获取班级最近若干天的课堂会话摘要（平均分、高中低专注占比）。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                    'days': {'type': 'integer', 'description': '统计天数，1-60，默认 7'},
                },
                'required': ['classroom_id'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'class_rankings',
            'description': '获取班级学生平均专注度排行，仅用于发现需要关注的样本。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                    'days': {'type': 'integer', 'description': '统计天数，1-60，默认 7'},
                },
                'required': ['classroom_id'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'attention_trends',
            'description': '查询班级或单个学生近 N 天的专注度趋势（按天聚合、环比方向）与低专注时段分布；做学情分析、趋势对比、找出易走神时段时调用。传 student 参数查单人，不传查全班。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                    'student': {'type': 'string', 'description': '学号或姓名；不传则为全班趋势'},
                    'days': {'type': 'integer', 'description': '统计天数，1-30，默认 7'},
                },
                'required': ['classroom_id'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'search_strategies',
            'description': '检索课堂干预策略知识库，回答“怎么做”“有什么策略”类问题前调用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'query': {'type': 'string', 'description': '检索问题或关键词'},
                    'top_k': {'type': 'integer', 'description': '返回条数，1-6'},
                },
                'required': ['query'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'create_intervention',
            'description': '在教师明确要求生成或保存干预建议时，创建一条待处理建议。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                    'title': {'type': 'string', 'description': '建议标题，不超过 200 字'},
                    'description': {'type': 'string', 'description': '可执行说明，不超过 1000 字'},
                    'suggestion_type': {
                        'type': 'string',
                        'enum': ['group_discussion', 'targeted_question', 'thinking_question', 'break'],
                    },
                    'priority': {'type': 'string', 'enum': ['P0', 'P1', 'P2', 'P3']},
                    'duration_minutes': {'type': 'integer', 'description': '建议时长，1-30 分钟'},
                },
                'required': ['classroom_id', 'title', 'description'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'course_insights',
            'description': '按课表（星期 + 节次）对比各门课程的平均专注度，回答「哪节课/哪门课最容易走神」时调用；可选指定 classroom_id，不指定则对比本人全部班级。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID，可选'},
                    'days': {'type': 'integer', 'description': '统计天数，1-90，默认 28'},
                },
                'required': [],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'student_weekly',
            'description': '查询某个学生最近 N 天的专注与互动表现（平均分、专注时长、互动次数、正确率、环比），回答「张三这周怎么样」时调用。student 传姓名或学号。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'student': {'type': 'string', 'description': '学生姓名或学号'},
                    'classroom_id': {'type': 'integer', 'description': '班级 ID，可选；不传则在本人班级中查找'},
                    'days': {'type': 'integer', 'description': '统计天数，1-60，默认 7'},
                },
                'required': ['student'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'schedule_overview',
            'description': '列出班级课表（课程、星期、节次、地点、授课教师），回答「周三有什么课」时调用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                },
                'required': ['classroom_id'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'student_interactions',
            'description': '查询学生近期课堂互动表现（答题数、正确率、互动分、最近作答），回答「张三互动怎么样」时调用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'student': {'type': 'string', 'description': '学生姓名或学号'},
                    'classroom_id': {'type': 'integer', 'description': '班级 ID，可选'},
                    'days': {'type': 'integer', 'description': '统计天数，1-90，默认 30'},
                },
                'required': ['student'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'data_availability',
            'description': '查询班级有哪些日期的课堂数据（首末日期、帧数、会话数），回答「最近有数据吗」或数据不足时调用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'classroom_id': {'type': 'integer', 'description': '班级 ID'},
                },
                'required': ['classroom_id'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'course_quality',
            'description': '查询某节课的数据质量（识别覆盖率、平均置信度、覆盖不足学生、画面区域差异），回答「数据可信吗/识别率怎么样」时调用；date 可选，默认本周对应星期。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'schedule_id': {'type': 'integer', 'description': '课表课程 ID'},
                    'date': {'type': 'string', 'description': '日期 YYYY-MM-DD，可选'},
                },
                'required': ['schedule_id'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'course_report',
            'description': '生成某节课的班级报告摘要（平均分、高中低占比、突出学生、需关注学生、互动量），回答「这节课上得怎么样」时调用；date 可选。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'schedule_id': {'type': 'integer', 'description': '课表课程 ID'},
                    'date': {'type': 'string', 'description': '日期 YYYY-MM-DD，可选'},
                },
                'required': ['schedule_id'],
            },
        },
    },
]

TOOL_HANDLERS = {
    'list_classrooms': _tool_list_classrooms,
    'classroom_overview': _tool_classroom_overview,
    'student_detail': _tool_student_detail,
    'session_summary': _tool_session_summary,
    'class_rankings': _tool_class_rankings,
    'attention_trends': _tool_attention_trends,
    'search_strategies': _tool_search_strategies,
    'create_intervention': _tool_create_intervention,
    'course_insights': _tool_course_insights,
    'student_weekly': _tool_student_weekly,
    'schedule_overview': _tool_schedule_overview,
    'student_interactions': _tool_student_interactions,
    'data_availability': _tool_data_availability,
    'course_quality': _tool_course_quality,
    'course_report': _tool_course_report,
}


def get_tool_schemas() -> List[Dict[str, Any]]:
    """返回可暴露给 LLM 的工具定义。"""
    return TOOL_SCHEMAS


def get_tool_names() -> List[str]:
    return list(TOOL_HANDLERS.keys())


def execute_tool(name: str, arguments: Any, context: Dict[str, Any]) -> Dict[str, Any]:
    """执行工具并返回统一结构；异常不会向上抛出。"""
    handler = TOOL_HANDLERS.get(name)
    if not handler:
        return _fail(f'未知工具：{name}', '请只调用已注册工具')

    if isinstance(arguments, str):
        try:
            args = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            return _fail('工具参数不是合法 JSON', '请检查 arguments 字段')
    elif isinstance(arguments, dict):
        args = arguments
    else:
        args = {}

    try:
        return handler(context, args)
    except Exception as exc:
        logger.exception('Agent 工具执行失败 name=%s', name)
        return _fail(f'工具执行失败：{exc}', '可改用其他工具或稍后重试')


def serialize_tool_result(result: Dict[str, Any], max_chars: int = 4000) -> str:
    """将工具结果压缩为可放入上下文的 JSON 字符串。"""
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + '...(已截断)'


def _expression_display(expr: Any) -> str:
    """与实时监控页一致的表情展示口径。"""
    from app.routes.attention import _expression_display as display
    return display(str(expr or ''))
