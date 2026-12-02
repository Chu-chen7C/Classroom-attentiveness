"""基于 GLM 大模型的课堂互动建议生成。"""
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from app.config import Config
from app.services.llm_client import LlmClientError, chat_completion
from app.services.suggestion_service import generate_suggestions
logger = logging.getLogger(__name__)

VALID_TYPES = frozenset({
    'group_discussion', 'targeted_question', 'thinking_question', 'break',
})
VALID_PRIORITIES = frozenset({'P0', 'P1', 'P2', 'P3'})
_PRIORITY_FROM_TEXT = {
    'P0': 'P0', 'P1': 'P1', 'P2': 'P2', 'P3': 'P3',
    'HIGH': 'P1', 'MEDIUM': 'P2', 'LOW': 'P3', 'URGENT': 'P0',
    '高': 'P1', '中': 'P2', '低': 'P3', '紧急': 'P0',
}

_last_ai_generation: Dict[int, datetime] = {}


def ai_suggestions_enabled() -> bool:
    if not getattr(Config, 'AI_SUGGESTION_ENABLED', True):
        return False
    return bool((getattr(Config, 'GLM_API_KEY', None) or '').strip())


def should_refresh_ai_suggestions(classroom_id: int, *, force: bool = False) -> bool:
    if force:
        return True
    interval = int(getattr(Config, 'AI_SUGGESTION_INTERVAL_MINUTES', 5))
    last = _last_ai_generation.get(classroom_id)
    if not last:
        return True
    return datetime.now() - last >= timedelta(minutes=interval)


def mark_ai_generated(classroom_id: int) -> None:
    _last_ai_generation[classroom_id] = datetime.now()


def gather_detection_context(classroom_id: int) -> Dict[str, Any]:
    """汇总实时监控检测结果，供大模型分析。"""
    from app.routes.attention import (
        _build_realtime_summary,
        _expression_display,
        _fetch_realtime_roster_snapshot,
    )

    window = int(getattr(Config, 'REALTIME_DATA_WINDOW_MINUTES', 30))
    rows = _fetch_realtime_roster_snapshot(classroom_id, window) or []

    records = []
    low_students = []
    medium_students = []
    for r in rows:
        online = r.get('recorded_at') is not None
        if not online:
            records.append({
                'studentNumber': r.get('student_number'),
                'name': r.get('real_name'),
                'online': False,
            })
            continue
        level = (r.get('attention_level') or 'medium').lower()
        score = float(r.get('attention_score') or 0)
        item = {
            'studentNumber': r.get('student_number'),
            'name': r.get('real_name'),
            'online': True,
            'score': round(score, 2),
            'level': level,
            'expression': _expression_display(r.get('expression_type')),
            'posture': r.get('posture_type') or 'sitting_upright',
            'stateType': r.get('state_type') or 'looking_forward',
        }
        records.append(item)
        if level == 'low':
            low_students.append(item)
        elif level == 'medium':
            medium_students.append(item)

    online_records = [x for x in records if x.get('online')]
    summary = _build_realtime_summary(
        [
            {
                'score': x['score'],
                'level': x['level'],
                'online': True,
            }
            for x in online_records
        ],
        len(rows),
    )
    summary['enrolledCount'] = len(rows)
    summary['offlineCount'] = len(rows) - len(online_records)

    return {
        'classroomId': classroom_id,
        'windowSeconds': 3,
        'windowMinutes': window,
        'summary': summary,
        'lowAttentionStudents': low_students[:15],
        'mediumAttentionStudents': medium_students[:10],
        'sampleStudents': records[:20],
        'generatedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }


def _extract_json_block(text: str) -> Any:
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s*```$', '', text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            return json.loads(match.group(0))
        match = re.search(r'\[[\s\S]*\]', text)
        if match:
            return json.loads(match.group(0))
        raise


def _normalize_priority(raw: Any) -> str:
    if raw is None:
        return 'P2'
    key = str(raw).strip().upper()
    if key in VALID_PRIORITIES:
        return key
    return _PRIORITY_FROM_TEXT.get(key, 'P2')


def _normalize_suggestion_item(raw: Dict[str, Any], stats: Dict) -> Optional[Dict[str, Any]]:
    stype = str(raw.get('type') or raw.get('suggestion_type') or '').strip()
    if stype not in VALID_TYPES:
        return None
    title = str(raw.get('title') or '').strip()
    description = str(raw.get('description') or '').strip()
    if not title or not description:
        return None
    duration = raw.get('durationMinutes', raw.get('duration_minutes', 5))
    try:
        duration = max(1, min(int(duration), 30))
    except (TypeError, ValueError):
        duration = 5
    trigger = str(
        raw.get('triggerCondition')
        or raw.get('trigger_condition')
        or f"基于当前课堂检测：平均专注度 {stats.get('avgScore', 0)} 分"
    ).strip()
    return {
        'type': stype,
        'title': title[:200],
        'description': description[:1000],
        'durationMinutes': duration,
        'priority': _normalize_priority(raw.get('priority')),
        'materials': '',
        'triggerCondition': trigger[:500],
        'status': 'pending',
        'createdAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'beforeAttentionRate': stats.get('avgScore', 0),
        'source': 'ai',
    }


def _parse_llm_suggestions(content: str, stats: Dict) -> List[Dict[str, Any]]:
    parsed = _extract_json_block(content)
    items = parsed if isinstance(parsed, list) else (parsed.get('suggestions') if isinstance(parsed, dict) else [])
    if not isinstance(items, list):
        raise ValueError('模型返回格式无效')
    result = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        norm = _normalize_suggestion_item(raw, stats)
        if norm:
            result.append(norm)
    return result[:5]


def _build_prompt(context: Dict[str, Any]) -> List[Dict[str, str]]:
    summary = context.get('summary') or {}
    system = (
        '你是资深课堂互动教学设计专家。根据实时监控的专注度与行为检测结果，'
        '为教师生成可立即执行的课堂互动建议。'
        '只输出 JSON，不要 Markdown 代码块，不要额外解释。'
        'JSON 格式：{"suggestions":[{"type":"...","title":"...","description":"...",'
        '"durationMinutes":5,"priority":"P1","triggerCondition":"..."}]}'
        'type 只能是：group_discussion、targeted_question、thinking_question、break 之一。'
        'priority 只能是 P0（紧急）、P1（重要）、P2（一般）、P3（可选）。'
        '不要输出配套素材、PPT、教具等字段。建议 2～4 条，具体、可操作，面向中国高校课堂。'
    )
    user_payload = {
        '课堂检测快照': context,
        '说明': {
            '分数': '0-10，越高越专注',
            '等级': 'high/medium/low/offline',
        },
    }
    user = json.dumps(user_payload, ensure_ascii=False, indent=2)
    return [
        {'role': 'system', 'content': system},
        {'role': 'user', 'content': user},
    ]


def generate_ai_suggestions(classroom_id: int, *, force: bool = False) -> Dict[str, Any]:
    """
    调用 GLM-4.5-air 生成建议；失败时不回退规则引擎。
    返回 { suggestions, source, generatedAt, contextSummary }。
    """
    context = gather_detection_context(classroom_id)
    stats = {
        'avgScore': context['summary'].get('avgScore', 0),
        'highRate': context['summary'].get('highRate', 0),
        'mediumRate': context['summary'].get('mediumRate', 0),
        'lowRate': context['summary'].get('lowRate', 0),
        'onlineCount': context['summary'].get('onlineCount', 0),
        'enrolledCount': context['summary'].get('enrolledCount', 0),
    }

    if not ai_suggestions_enabled():
        return {
            'suggestions': [],
            'source': 'ai',
            'generatedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'contextSummary': stats,
            'message': '未配置 GLM_API_KEY，无法生成 AI 建议',
        }

    if not should_refresh_ai_suggestions(classroom_id, force=force):
        return {
            'suggestions': [],
            'source': 'ai',
            'generatedAt': _last_ai_generation[classroom_id].strftime('%Y-%m-%d %H:%M:%S'),
            'contextSummary': stats,
            'skipped': True,
            'message': '距上次生成未满刷新间隔',
        }

    try:
        content = chat_completion(
            _build_prompt(context),
            model=getattr(Config, 'GLM_MODEL', 'glm-4.5-air'),
            temperature=float(getattr(Config, 'GLM_TEMPERATURE', 0.6)),
        )
        suggestions = _parse_llm_suggestions(content, stats)
        if not suggestions:
            raise ValueError('模型未返回有效建议')
        mark_ai_generated(classroom_id)
        return {
            'suggestions': suggestions,
            'source': 'ai',
            'model': getattr(Config, 'GLM_MODEL', 'glm-4.5-air'),
            'generatedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'contextSummary': stats,
        }
    except (LlmClientError, ValueError, json.JSONDecodeError) as exc:
        logger.warning('AI suggestion failed for classroom %s: %s', classroom_id, exc)
        fallback = generate_suggestions(stats)
        if fallback:
            mark_ai_generated(classroom_id)
            return {
                'suggestions': fallback,
                'source': 'rules_fallback',
                'generatedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'contextSummary': stats,
                'message': f'GLM 暂不可用（{exc}），已改用规则引擎生成 {len(fallback)} 条建议',
            }
        return {
            'suggestions': [],
            'source': 'ai',
            'generatedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'contextSummary': stats,
            'message': f'AI 建议生成失败：{exc}',
        }
