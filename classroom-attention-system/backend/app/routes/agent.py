"""AI 助教 Agent 路由：工具清单、对话、SSE 流式对话。"""
import json
import logging
from typing import Any, Dict, Optional

from flask import Blueprint, Response, g, jsonify, request, stream_with_context

from app.config import Config
from app.services.agent_service import agent_enabled, run_agent, stream_agent
from app.services.agent_tools import get_tool_schemas
from app.utils.auth import teacher_required

logger = logging.getLogger(__name__)
agent_bp = Blueprint('agent', __name__)


def _classroom_id(value: Any) -> Optional[int]:
    """解析可选 classroomId，非法值返回 None。"""
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _sse(event: Dict[str, Any]) -> str:
    """将事件序列化为 SSE data 帧。"""
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@agent_bp.route('/tools', methods=['GET'])
@teacher_required
def list_tools():
    """返回注册工具与 Agent 运行配置（不含密钥）。"""
    tools = []
    for schema in get_tool_schemas():
        fn = schema.get('function') or {}
        tools.append({
            'name': fn.get('name'),
            'description': fn.get('description'),
            'parameters': fn.get('parameters') or {},
        })
    return jsonify({
        'enabled': agent_enabled(),
        'model': getattr(Config, 'AGENT_MODEL', 'glm-4.5-flash'),
        'maxSteps': int(getattr(Config, 'AGENT_MAX_STEPS', 4)),
        'ragEnabled': bool(getattr(Config, 'RAG_ENABLED', True)),
        'tools': tools,
    })


@agent_bp.route('/chat', methods=['POST'])
@teacher_required
def chat():
    """非流式对话：返回完整回答与工具步骤。"""
    data = request.get_json(silent=True) or {}
    message = str(data.get('message') or '').strip()
    if not message:
        return jsonify({'error': '缺少 message', 'code': 400}), 400

    result = run_agent(
        message,
        int(g.current_user['user_id']),
        classroom_id=_classroom_id(data.get('classroomId')),
        history=data.get('history'),
    )
    status = 200 if result.get('answer') else 400
    return jsonify(result), status


@agent_bp.route('/stream', methods=['POST'])
@teacher_required
def stream():
    """SSE 流式对话：逐字输出，并实时推送工具调用步骤。"""
    data = request.get_json(silent=True) or {}
    message = str(data.get('message') or '').strip()
    if not message:
        return jsonify({'error': '缺少 message', 'code': 400}), 400

    teacher_id = int(g.current_user['user_id'])
    classroom_id = _classroom_id(data.get('classroomId'))
    history = data.get('history')

    def generate():
        try:
            for event in stream_agent(
                message,
                teacher_id,
                classroom_id=classroom_id,
                history=history,
            ):
                yield _sse(event)
        except Exception as exc:  # 生成器内异常需要转成 SSE 错误帧
            logger.exception('Agent SSE 生成失败')
            yield _sse({'type': 'error', 'message': str(exc)})
            yield _sse({'type': 'done', 'source': 'error', 'steps': []})

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
            'Connection': 'keep-alive',
        },
    )
