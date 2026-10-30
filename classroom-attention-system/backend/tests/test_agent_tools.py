"""AI 助教 Agent 工具链与安全兜底单测（不依赖真实数据库与 LLM）。"""
import json

import pytest

from app.config import Config
from app.services import agent_service, agent_tools, rag_service


@pytest.fixture(autouse=True)
def _agent_env(monkeypatch):
    monkeypatch.setattr(Config, 'AGENT_ENABLED', True, raising=False)
    monkeypatch.setattr(Config, 'GLM_API_KEY', 'test-key', raising=False)
    monkeypatch.setattr(Config, 'AGENT_MAX_STEPS', 4, raising=False)


def _tool_call(name: str, arguments: dict) -> dict:
    return {
        'role': 'assistant',
        'content': None,
        'tool_calls': [{
            'id': 'call_1',
            'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(arguments)},
        }],
    }


def test_tool_schemas_registered():
    names = {s['function']['name'] for s in agent_tools.get_tool_schemas()}
    assert 'classroom_overview' in names
    assert 'search_strategies' in names
    assert 'create_intervention' in names


def test_unknown_tool_returns_error():
    result = agent_tools.execute_tool('drop_table', {}, {'teacher_id': 1})
    assert result['ok'] is False
    assert '未知工具' in result['error']


def test_classroom_ownership_enforced(monkeypatch):
    monkeypatch.setattr(agent_tools, 'execute_one', lambda *a, **k: None)
    result = agent_tools.execute_tool(
        'classroom_overview', {'classroom_id': 99}, {'teacher_id': 1},
    )
    assert result['ok'] is False
    assert '无权访问' in result['error']


def test_create_intervention_rejects_invalid_type(monkeypatch):
    monkeypatch.setattr(
        agent_tools, 'execute_one',
        lambda *a, **k: {'id': 1, 'name': '班级', 'student_count': 30, 'course_type': None, 'status': 'ongoing'},
    )
    called = {'insert': False}
    monkeypatch.setattr(
        agent_tools, 'execute_insert',
        lambda *a, **k: called.update(insert=True) or 1,
    )
    result = agent_tools.execute_tool(
        'create_intervention',
        {'classroom_id': 1, 'title': '提问', 'description': '点名回答', 'suggestion_type': 'bad'},
        {'teacher_id': 1},
    )
    assert result['ok'] is False
    assert called['insert'] is False


def test_agent_runs_tool_then_answers(monkeypatch):
    responses = [
        _tool_call('classroom_overview', {'classroom_id': 1, 'minutes': 10}),
        {'role': 'assistant', 'content': '最近 10 分钟平均专注度 6.8 分。', 'tool_calls': []},
    ]
    monkeypatch.setattr(agent_service, 'chat_completion_message', lambda *a, **k: responses.pop(0))
    monkeypatch.setattr(
        agent_service, 'execute_tool',
        lambda name, args, ctx: {
            'ok': True, 'summary': '在线 30 人，平均 6.8 分', 'evidence': ['时间窗口：10 分钟'],
            'data': {}, 'generatedAt': '2026-10-28 10:00:00',
        },
    )

    result = agent_service.run_agent('这节课怎么样？', 1, classroom_id=1)
    assert result['source'] == 'agent'
    assert result['steps'][0]['tool'] == 'classroom_overview'
    assert '6.8' in result['answer']


def test_agent_falls_back_when_llm_fails(monkeypatch):
    def _raise(*args, **kwargs):
        raise agent_service.LlmClientError('network down')

    monkeypatch.setattr(agent_service, 'chat_completion_message', _raise)
    monkeypatch.setattr(
        agent_service, 'execute_tool',
        lambda name, args, ctx: {
            'ok': True, 'summary': '在线 0 人', 'evidence': [], 'data': {'summary': {}},
            'generatedAt': '2026-10-28 10:00:00',
        },
    )
    result = agent_service.run_agent('班级情况', 1, classroom_id=1)
    assert result['source'] == 'rules_fallback'
    assert '暂不可用' in result['answer']


def test_agent_respects_max_steps(monkeypatch):
    monkeypatch.setattr(Config, 'AGENT_MAX_STEPS', 2, raising=False)
    calls = {'count': 0}

    def _always_tool(*args, **kwargs):
        calls['count'] += 1
        if calls['count'] <= 2:
            return _tool_call('class_rankings', {'classroom_id': 1})
        return {'role': 'assistant', 'content': '基于工具结果的结论。', 'tool_calls': []}

    monkeypatch.setattr(agent_service, 'chat_completion_message', _always_tool)
    monkeypatch.setattr(
        agent_service, 'execute_tool',
        lambda name, args, ctx: {'ok': True, 'summary': 'ok', 'evidence': [], 'data': {}},
    )
    result = agent_service.run_agent('反复查询', 1, classroom_id=1)
    assert result['source'] == 'agent'
    assert '最大工具步数' in result.get('warning', '')
    assert calls['count'] == 3


def test_sanitize_answer_replaces_negative_labels():
    text = agent_service._sanitize_answer('这些差生无可救药，建议放弃。')
    assert '差生' not in text
    assert '无可救药' not in text
    assert '负责任 AI' in text


def test_rag_search_falls_back_to_ngram(monkeypatch):
    monkeypatch.setattr(Config, 'GLM_API_KEY', '', raising=False)
    monkeypatch.setattr(Config, 'RAG_ENABLED', True, raising=False)
    result = rag_service.search('低专注占比升高怎么调整', top_k=2)
    assert result['retrieval'] == 'ngram'
    assert len(result['results']) > 0
    assert result['results'][0]['content']


def test_sse_route_streams_events(monkeypatch):
    from app import create_app
    from app.routes import agent as agent_route
    from app.utils.auth import generate_token

    def _fake_stream(question, teacher_id, *, classroom_id=None, history=None):
        yield {'type': 'step', 'step': 1}
        yield {'type': 'delta', 'content': '测试回答'}
        yield {'type': 'done', 'source': 'agent', 'steps': []}

    monkeypatch.setattr(agent_route, 'stream_agent', _fake_stream)
    app, _ = create_app('testing')
    client = app.test_client()
    client.set_cookie('csrf_token', 'csrf-test')
    token = generate_token(1, 'teacher', 'teacher')

    resp = client.post(
        '/api/agent/stream',
        json={'message': '测试', 'classroomId': 1},
        headers={
            'Authorization': f'Bearer {token}',
            'X-CSRF-Token': 'csrf-test',
        },
    )
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert 'text/event-stream' in resp.mimetype
    assert 'data: ' in body
    assert '测试回答' in body

