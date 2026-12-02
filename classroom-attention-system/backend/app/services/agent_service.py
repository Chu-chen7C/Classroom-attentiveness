"""AI 助教 Agent 编排服务。

职责：
- 组织系统提示、历史对话与教师问题；
- 多步 Function Calling 循环，最多 ``AGENT_MAX_STEPS`` 步；
- 工具执行结果回填模型上下文，形成证据链；
- 输出内容安全过滤、LLM 失败时的规则兜底；
- 审计日志（JSONL）记录每次工具调用。
"""
import json
import logging
import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional

from app.config import Config
from app.paths import resolve_under_backend
from app.services.agent_tools import (
    execute_tool,
    get_tool_schemas,
    reference_now,
    serialize_tool_result,
)
from app.services.llm_client import (
    LlmClientError,
    chat_completion_message,
    stream_chat_completion,
)

logger = logging.getLogger(__name__)

_audit_lock = threading.Lock()

# 内容安全：替换人格化 / 歧视性表述，避免给学生贴标签
_NEGATIVE_LABEL_REPLACEMENTS = (
    ('无可救药', '近期持续低专注'),
    ('无药可救', '近期持续低专注'),
    ('差生', '近期专注度较低的学生'),
    ('后进生', '近期专注度较低的学生'),
    ('笨蛋', '需要关注的学生'),
    ('傻子', '需要关注的学生'),
    ('懒惰', '当前参与度较低'),
)


def agent_enabled() -> bool:
    """Agent 开关：需显式开启且配置了 GLM API Key。"""
    if not getattr(Config, 'AGENT_ENABLED', True):
        return False
    return bool((getattr(Config, 'GLM_API_KEY', None) or '').strip())


def _max_steps() -> int:
    # 上限 24：防止异常情况下死循环烧 token；正常课堂分析最多十来步即可收敛
    return max(1, min(int(getattr(Config, 'AGENT_MAX_STEPS', 4)), 24))


def _system_prompt(classroom_id: Optional[int]) -> str:
    """构建系统提示，明确工具使用、证据与安全边界。"""
    today = reference_now().strftime('%Y-%m-%d')
    context_hint = (
        f'\n当前页面选中的班级 ID 为 {classroom_id}，若问题未明确班级，优先使用该班级。'
        if classroom_id else ''
    )
    return (
        '你是「课堂专注度智能分析系统」的 AI 教学助理，服务对象是高校教师。\n'
        f'今天是 {today}。{context_hint}\n'
        '工作规则：\n'
        '1. 涉及班级或学生数据时，必须先调用工具获取真实数据，禁止编造统计值。'
        '没有工具结果时，明确说明“当前没有可用数据”。\n'
        '2. 回答结构：先给结论，再列证据（时间窗口、样本量、分数与占比），最后给 2-4 条可执行建议。\n'
        '3. 专注度口径：0-10 分，越高越专注；'
        f'高专注 ≥ {Config.HIGH_ATTENTION_MIN}，中等 ≥ {Config.MEDIUM_ATTENTION_MIN}，其余为低专注。\n'
        '4. 不给学生贴人格标签，只描述可观察行为与时间窗口；学生状态可能受疲劳、光线、遮挡影响。\n'
        '5. 询问“怎么做/有什么策略”时，先调用 search_strategies 检索策略库。\n'
        '6. 学情分析类问题（趋势、对比、易走神时段、学生状态变化）：\n'
        '   - 先调用 attention_trends 看按天趋势与低专注时段（传 student 查单人，不传查全班）；\n'
        '   - 问「哪节课/哪门课最容易走神」时调用 course_insights（可指定 classroom_id）；\n'
        '   - 问「某个学生这周怎么样」时调用 student_weekly（传姓名或学号）；\n'
        '   - 问课表时调用 schedule_overview；问数据范围/最近有没有数据时调用 data_availability；\n'
        '   - 问学生课堂互动表现时调用 student_interactions；\n'
        '   - 问某节课数据可信度/识别率时调用 course_quality；问某节课班级表现/报告时调用 course_report；\n'
        '   - 需要定位具体学生时再结合 class_rankings 与 student_detail；\n'
        '   - 分析时给出数据依据：时间范围、样本量、环比变化、低专注时段。\n'
        '7. 只有教师明确要求“生成建议/保存建议/给个干预方案”时，才调用 create_intervention。\n'
        '8. 工具报错或数据为空时如实说明缺口，并给出保守建议。\n'
        '9. 使用中文，控制篇幅；不要使用 Markdown 符号（如 **、#、```），'
        '用纯文本、短段落与编号列表表达。\n'
        '10. 速度优先：需要多个相互独立的数据时，在同一轮回复中一次性发起全部工具调用，'
        '不要逐个往返查询；拿到足够数据后立即作答，不做多余查询。\n'
        '11. 最终回答只呈现面向教师的结论、数据依据与建议，'
        '不提及、不描述工具调用过程（如“我先查询了…”）；无需工具即可回答的问题直接作答。\n'
        '12. 数据可信度：在给出课程或班级结论前，若样本量少、或工具提示识别覆盖率低，'
        '先调用 course_quality 或 data_availability，并在回答中明确说明数据限制。\n'
        '13. 不要自行编造或书写页面链接；系统会根据工具结果自动附上「相关页面」。\n'
    )


def _sanitize_history(history: Any) -> List[Dict[str, str]]:
    """裁剪历史消息，避免上下文过长与注入风险。"""
    if not isinstance(history, list):
        return []
    limit = max(0, int(getattr(Config, 'AGENT_MAX_HISTORY', 6)))
    cleaned: List[Dict[str, str]] = []
    for item in history[-limit:]:
        if not isinstance(item, dict):
            continue
        role = item.get('role')
        content = str(item.get('content') or '').strip()
        if role not in ('user', 'assistant') or not content:
            continue
        cleaned.append({'role': role, 'content': content[:1200]})
    return cleaned


def _sanitize_answer(text: str) -> str:
    """内容安全过滤：替换人格化标签并限制长度。"""
    content = (text or '').strip()
    adjusted = False
    for bad, good in _NEGATIVE_LABEL_REPLACEMENTS:
        if bad in content:
            content = content.replace(bad, good)
            adjusted = True
    if adjusted:
        content += '\n\n（表述已按负责任 AI 规范调整为中性描述，请结合课堂实际判断。）'

    max_chars = int(getattr(Config, 'AGENT_MAX_ANSWER_CHARS', 1800))
    if len(content) > max_chars:
        content = content[:max_chars] + '\n...（回答过长已截断）'
    return content


def _audit_path() -> str:
    configured = getattr(Config, 'AGENT_AUDIT_LOG', 'logs/agent_audit.jsonl') or 'logs/agent_audit.jsonl'
    return configured if os.path.isabs(configured) else resolve_under_backend(configured)


def _audit(entry: Dict[str, Any]) -> None:
    """追加审计日志，失败不影响主流程。"""
    try:
        path = _audit_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with _audit_lock:
            with open(path, 'a', encoding='utf-8') as f:
                f.write(line + '\n')
    except Exception as exc:  # 审计失败不应中断对话
        logger.warning('Agent 审计日志写入失败: %s', exc)


def _audit_tool(
    teacher_id: int,
    question: str,
    step: int,
    tool: str,
    arguments: Any,
    result: Dict[str, Any],
    duration_ms: int,
) -> None:
    _audit({
        'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'teacherId': teacher_id,
        'question': question[:200],
        'step': step,
        'tool': tool,
        'arguments': json.dumps(arguments, ensure_ascii=False, default=str)[:500],
        'ok': bool(result.get('ok')),
        'summary': str(result.get('summary') or result.get('error') or '')[:300],
        'durationMs': duration_ms,
    })


def _collect_references(result: Dict[str, Any], references: List[Dict[str, str]]) -> None:
    """收集工具返回的页面链接，供前端渲染「相关页面」按钮。"""
    for link in result.get('links') or []:
        if not isinstance(link, dict) or not link.get('path'):
            continue
        item = {'label': str(link.get('label') or '相关页面'), 'path': str(link['path'])}
        if item not in references:
            references.append(item)


def _build_messages(
    question: str,
    classroom_id: Optional[int],
    history: Any,
) -> List[Dict[str, Any]]:
    """组装 system + 历史 + 当前问题。"""
    messages: List[Dict[str, Any]] = [
        {'role': 'system', 'content': _system_prompt(classroom_id)},
    ]
    messages.extend(_sanitize_history(history))
    messages.append({'role': 'user', 'content': question})
    return messages


def _clean_question(question: Any) -> str:
    return str(question or '').strip()[:2000]


def _fallback_answer(question: str, teacher_id: int, classroom_id: Optional[int]) -> Dict[str, Any]:
    """LLM 不可用时的规则兜底：直接调用只读工具给出事实摘要。"""
    steps: List[Dict[str, Any]] = []
    references: List[Dict[str, str]] = []
    if classroom_id:
        result = execute_tool('classroom_overview', {'classroom_id': classroom_id, 'minutes': 10},
                              {'teacher_id': teacher_id})
        steps.append({
            'step': 1,
            'tool': 'classroom_overview',
            'ok': bool(result.get('ok')),
            'summary': result.get('summary') or result.get('error'),
        })
        if result.get('ok'):
            data = result.get('data') or {}
            stats = data.get('summary') or {}
            online_count = int(stats.get('onlineCount') or 0)
            if online_count > 0:
                answer = (
                    f"当前大模型暂不可用，先给出最近 10 分钟的客观数据："
                    f"在线 {online_count} 人，平均专注度 {stats.get('avgScore', 0)} 分，"
                    f"低专注占比 {stats.get('lowRate', 0)}%。\n"
                    f"建议先观察课堂节奏，必要时插入一次 2-3 分钟的提问或小组讨论。"
                )
            else:
                answer = (
                    '当前大模型暂不可用。最近 10 分钟没有在线采样，无法给出专注度结论。'
                    '请确认摄像头监控已开启、学生已完成人脸录入，或稍后重新提问。'
                )
        else:
            answer = f"当前大模型暂不可用，且数据查询失败：{result.get('error')}"
    else:
        result = execute_tool('list_classrooms', {}, {'teacher_id': teacher_id})
        steps.append({
            'step': 1,
            'tool': 'list_classrooms',
            'ok': bool(result.get('ok')),
            'summary': result.get('summary') or result.get('error'),
        })
        names = [c['name'] for c in (result.get('data') or {}).get('classrooms', [])]
        answer = (
            '当前大模型暂不可用。你可以在左侧选择班级后重新提问，'
            '我会直接汇总该班级最近 10 分钟的专注度数据。'
            + (f" 你的班级：{'、'.join(names)}。" if names else '')
        )
    return {
        'answer': answer,
        'steps': steps,
        'source': 'rules_fallback',
        'model': None,
        'warning': 'GLM 服务不可用，已返回规则兜底结果',
    }


def run_agent(
    question: str,
    teacher_id: int,
    *,
    classroom_id: Optional[int] = None,
    history: Any = None,
) -> Dict[str, Any]:
    """非流式 Agent：多步工具调用后返回最终回答。"""
    question = _clean_question(question)
    if not question:
        return {'answer': '', 'steps': [], 'source': 'error', 'error': '问题不能为空'}
    if not agent_enabled():
        result = _fallback_answer(question, teacher_id, classroom_id)
        result['warning'] = '未开启 AGENT_ENABLED 或未配置 GLM_API_KEY'
        return result

    started = time.time()
    messages = _build_messages(question, classroom_id, history)
    steps: List[Dict[str, Any]] = []
    references: List[Dict[str, str]] = []
    model = getattr(Config, 'AGENT_MODEL', 'glm-4.5-flash')
    timeout = int(getattr(Config, 'AGENT_TIMEOUT_SEC', 90))

    try:
        for step in range(1, _max_steps() + 1):
            message = chat_completion_message(
                messages,
                model=model,
                temperature=0.3,
                timeout_sec=timeout,
                tools=get_tool_schemas(),
            )
            content = message.get('content')
            tool_calls = message.get('tool_calls') or []
            if not tool_calls:
                answer = _sanitize_answer(content or '')
                return {
                    'answer': answer,
                    'steps': steps,
                    'references': references,
                    'source': 'agent',
                    'model': model,
                    'elapsedMs': int((time.time() - started) * 1000),
                }

            messages.append({
                'role': 'assistant',
                'content': content,
                'tool_calls': tool_calls,
            })
            for call in tool_calls:
                fn = call.get('function') or {}
                name = fn.get('name') or ''
                arguments = fn.get('arguments') or '{}'
                tool_started = time.time()
                result = execute_tool(name, arguments, {'teacher_id': teacher_id})
                duration_ms = int((time.time() - tool_started) * 1000)
                _collect_references(result, references)
                _audit_tool(teacher_id, question, step, name, arguments, result, duration_ms)
                steps.append({
                    'step': step,
                    'tool': name,
                    'arguments': arguments,
                    'ok': bool(result.get('ok')),
                    'summary': result.get('summary') or result.get('error'),
                    'evidence': result.get('evidence') or [],
                    'durationMs': duration_ms,
                })
                messages.append({
                    'role': 'tool',
                    'tool_call_id': call.get('id'),
                    'content': serialize_tool_result(result),
                })

        # 达到最大步数仍未收敛：强制生成一次无工具回答
        messages.append({
            'role': 'user',
            'content': '请基于已获取的工具结果直接给出结论与建议，不要再调用工具。',
        })
        message = chat_completion_message(
            messages, model=model, temperature=0.3, timeout_sec=timeout,
        )
        return {
            'answer': _sanitize_answer(message.get('content') or ''),
            'steps': steps,
            'references': references,
            'source': 'agent',
            'model': model,
            'warning': f'已达到最大工具步数 {_max_steps()}',
            'elapsedMs': int((time.time() - started) * 1000),
        }
    except (LlmClientError, ValueError, KeyError) as exc:
        logger.warning('Agent 调用失败: %s', exc)
        result = _fallback_answer(question, teacher_id, classroom_id)
        result['steps'] = steps + result.get('steps', [])
        result['error'] = str(exc)
        result['elapsedMs'] = int((time.time() - started) * 1000)
        return result


def _merge_tool_deltas(buffer: Dict[int, Dict[str, Any]],
                      event: Dict[str, Any]) -> None:
    """合并流式工具调用增量（id/name 首包出现，arguments 逐段拼接）。"""
    index = int(event.get('index') or 0)
    entry = buffer.setdefault(index, {'id': None, 'name': '', 'arguments': ''})
    if event.get('id'):
        entry['id'] = event['id']
    if event.get('name'):
        entry['name'] = event['name']
    if event.get('arguments'):
        entry['arguments'] += event['arguments']


def stream_agent(
    question: str,
    teacher_id: int,
    *,
    classroom_id: Optional[int] = None,
    history: Any = None,
) -> Iterator[Dict[str, Any]]:
    """流式 Agent：产出 SSE 事件字典。

    事件类型：step / delta / tool_call / tool_result / done / error。
    """
    question = _clean_question(question)
    if not question:
        yield {'type': 'error', 'message': '问题不能为空'}
        return

    if not agent_enabled():
        fallback = _fallback_answer(question, teacher_id, classroom_id)
        yield {'type': 'delta', 'content': fallback['answer']}
        yield {'type': 'done', 'source': fallback['source'], 'steps': fallback['steps'],
               'references': [], 'warning': '未开启 AGENT_ENABLED 或未配置 GLM_API_KEY'}
        return

    started = time.time()
    messages = _build_messages(question, classroom_id, history)
    steps: List[Dict[str, Any]] = []
    references: List[Dict[str, str]] = []
    model = getattr(Config, 'AGENT_MODEL', 'glm-4.5-flash')
    timeout = int(getattr(Config, 'AGENT_TIMEOUT_SEC', 90))

    try:
        for step in range(1, _max_steps() + 1):
            yield {'type': 'step', 'step': step}
            content_parts: List[str] = []
            tool_buffer: Dict[int, Dict[str, Any]] = {}

            for event in stream_chat_completion(
                messages,
                model=model,
                temperature=0.3,
                timeout_sec=timeout,
                tools=get_tool_schemas(),
            ):
                if event.get('type') == 'content':
                    text = str(event.get('text') or '')
                    if text:
                        content_parts.append(text)
                        yield {'type': 'delta', 'content': text}
                elif event.get('type') == 'tool_call_delta':
                    _merge_tool_deltas(tool_buffer, event)

            if not tool_buffer:
                answer = _sanitize_answer(''.join(content_parts))
                yield {'type': 'done', 'source': 'agent', 'model': model,
                       'steps': steps, 'elapsedMs': int((time.time() - started) * 1000),
                       'answer': answer}
                return

            tool_calls = []
            for index in sorted(tool_buffer):
                entry = tool_buffer[index]
                tool_calls.append({
                    'id': entry.get('id') or f'call_{index}',
                    'type': 'function',
                    'function': {
                        'name': entry.get('name') or '',
                        'arguments': entry.get('arguments') or '{}',
                    },
                })
            messages.append({
                'role': 'assistant',
                'content': ''.join(content_parts) or None,
                'tool_calls': tool_calls,
            })

            for call in tool_calls:
                fn = call.get('function') or {}
                name = fn.get('name') or ''
                arguments = fn.get('arguments') or '{}'
                yield {'type': 'tool_call', 'name': name, 'arguments': arguments}
                tool_started = time.time()
                result = execute_tool(name, arguments, {'teacher_id': teacher_id})
                duration_ms = int((time.time() - tool_started) * 1000)
                _collect_references(result, references)
                _audit_tool(teacher_id, question, step, name, arguments, result, duration_ms)
                step_info = {
                    'step': step,
                    'tool': name,
                    'arguments': arguments,
                    'ok': bool(result.get('ok')),
                    'summary': result.get('summary') or result.get('error'),
                    'evidence': result.get('evidence') or [],
                    'durationMs': duration_ms,
                }
                steps.append(step_info)
                yield {'type': 'tool_result', **step_info}
                messages.append({
                    'role': 'tool',
                    'tool_call_id': call.get('id'),
                    'content': serialize_tool_result(result),
                })

        # 最大步数保护：追加一次无工具收口
        yield {'type': 'step', 'step': _max_steps() + 1}
        messages.append({
            'role': 'user',
            'content': '请基于已获取的工具结果直接给出结论与建议，不要再调用工具。',
        })
        final_parts: List[str] = []
        for event in stream_chat_completion(
            messages, model=model, temperature=0.3, timeout_sec=timeout,
        ):
            if event.get('type') == 'content' and event.get('text'):
                final_parts.append(str(event['text']))
                yield {'type': 'delta', 'content': str(event['text'])}
        yield {
            'type': 'done',
            'source': 'agent',
            'model': model,
            'steps': steps,
            'references': references,
            'answer': _sanitize_answer(''.join(final_parts)),
            'warning': f'已达到最大工具步数 {_max_steps()}',
            'elapsedMs': int((time.time() - started) * 1000),
        }
    except (LlmClientError, ValueError, KeyError) as exc:
        logger.warning('Agent 流式调用失败: %s', exc)
        fallback = _fallback_answer(question, teacher_id, classroom_id)
        yield {'type': 'error', 'message': str(exc)}
        yield {'type': 'delta', 'content': fallback['answer']}
        yield {
            'type': 'done',
            'source': fallback['source'],
            'steps': steps + fallback.get('steps', []),
            'references': references,
            'warning': fallback.get('warning'),
            'answer': fallback['answer'],
            'elapsedMs': int((time.time() - started) * 1000),
        }
