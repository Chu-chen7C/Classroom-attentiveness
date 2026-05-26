import json

from app.services.ai_suggestion_service import _parse_llm_suggestions, _normalize_priority


def test_normalize_priority():
    assert _normalize_priority('P1') == 'P1'
    assert _normalize_priority('high') == 'P1'
    assert _normalize_priority('紧急') == 'P0'


def test_parse_llm_suggestions_json():
    raw = json.dumps({
        'suggestions': [
            {
                'type': 'break',
                'title': '短暂休息',
                'description': '建议全班休息 3 分钟',
                'durationMinutes': 3,
                'priority': 'P0',
                'materials': '',
                'triggerCondition': '低专注占比高',
            },
        ],
    })
    stats = {'avgScore': 4.2, 'lowRate': 55}
    items = _parse_llm_suggestions(raw, stats)
    assert len(items) == 1
    assert items[0]['type'] == 'break'
    assert items[0]['priority'] == 'P0'
