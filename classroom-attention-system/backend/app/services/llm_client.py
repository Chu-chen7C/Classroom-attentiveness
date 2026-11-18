"""智谱 GLM OpenAPI 客户端（OpenAI 兼容 Chat Completions）。

除基础对话外，额外提供：
- Function Calling：``chat_completion_message`` 返回含 ``tool_calls`` 的完整消息；
- SSE 流式输出：``stream_chat_completion`` 逐块产出文本 / 工具调用增量；
- 文本向量：``create_embeddings`` 供 RAG 检索使用。
"""
import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Iterator, List, Optional

from app.config import Config

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = (429, 500, 502, 503, 504)


def _retry_times() -> int:
    """限流/临时故障的最大重试次数。"""
    return max(0, int(getattr(Config, 'GLM_RETRY_TIMES', 2)))


def _retry_delay(attempt: int) -> float:
    """指数退避：第 1 次 1.5s、第 2 次 3s（可通过 GLM_RETRY_BACKOFF_SEC 调整）。"""
    return float(getattr(Config, 'GLM_RETRY_BACKOFF_SEC', 1.5)) * (attempt + 1)


class LlmClientError(Exception):
    """LLM 调用失败。"""


def _api_key() -> str:
    key = (getattr(Config, 'GLM_API_KEY', None) or '').strip()
    if not key:
        raise LlmClientError('未配置 GLM_API_KEY')
    return key


def _base_url() -> str:
    return (getattr(Config, 'GLM_API_BASE', None)
            or 'https://open.bigmodel.cn/api/paas/v4').rstrip('/')


def _default_timeout() -> int:
    return int(getattr(Config, 'GLM_REQUEST_TIMEOUT_SEC', 60))


def _build_request(path: str, payload: Dict[str, Any], timeout: int) -> urllib.request.Request:
    """构造带鉴权头的 JSON POST 请求。"""
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    return urllib.request.Request(
        f'{_base_url()}{path}',
        data=body,
        method='POST',
        headers={
            'Authorization': f'Bearer {_api_key()}',
            'Content-Type': 'application/json',
            'Accept': 'text/event-stream, application/json',
        },
    )


def _raise_http_error(exc: urllib.error.HTTPError) -> None:
    detail = ''
    try:
        detail = exc.read().decode('utf-8', errors='replace')
    except Exception:
        pass
    logger.warning('GLM HTTP error %s: %s', exc.code, detail[:500])
    raise LlmClientError(f'GLM API 请求失败 ({exc.code})') from exc


def _request_json(path: str, payload: Dict[str, Any], timeout: int) -> Dict[str, Any]:
    """执行一次非流式请求并返回 JSON；遇到限流/临时故障自动退避重试。"""
    attempts = _retry_times() + 1
    raw = ''
    for attempt in range(attempts):
        req = _build_request(path, payload, timeout)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode('utf-8')
            break
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_STATUS and attempt + 1 < attempts:
                delay = _retry_delay(attempt)
                logger.warning('GLM HTTP %s，%.1fs 后重试（%d/%d）', exc.code, delay, attempt + 1, attempts - 1)
                time.sleep(delay)
                continue
            _raise_http_error(exc)
        except urllib.error.URLError as exc:
            if attempt + 1 < attempts:
                delay = _retry_delay(attempt)
                logger.warning('GLM 网络异常，%.1fs 后重试: %s', delay, exc)
                time.sleep(delay)
                continue
            logger.warning('GLM network error: %s', exc)
            raise LlmClientError('GLM API 网络不可达') from exc

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LlmClientError('GLM API 返回非 JSON') from exc


def chat_completion(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str] = None,
    temperature: float = 0.6,
    timeout_sec: Optional[int] = None,
) -> str:
    """基础对话接口：返回纯文本回复。"""
    payload = {
        'model': model or getattr(Config, 'GLM_MODEL', 'glm-4.5-air'),
        'messages': messages,
        'temperature': temperature,
    }
    data = _request_json('/chat/completions', payload, timeout_sec or _default_timeout())

    choices = data.get('choices') or []
    if not choices:
        raise LlmClientError('GLM API 未返回 choices')
    message = choices[0].get('message') or {}
    content = message.get('content')
    if not content or not str(content).strip():
        raise LlmClientError('GLM API 返回空内容')
    return str(content).strip()


def _normalize_tool_calls(raw_calls: Any) -> List[Dict[str, Any]]:
    """统一工具调用结构，兼容 arguments 为字符串或对象两种返回。"""
    normalized: List[Dict[str, Any]] = []
    for idx, call in enumerate(raw_calls or []):
        if not isinstance(call, dict):
            continue
        fn = call.get('function') or {}
        args = fn.get('arguments')
        if isinstance(args, dict):
            args = json.dumps(args, ensure_ascii=False)
        normalized.append({
            'id': call.get('id') or f'call_{idx}',
            'type': 'function',
            'function': {
                'name': fn.get('name') or '',
                'arguments': args or '{}',
            },
        })
    return normalized


def chat_completion_message(
    messages: List[Dict[str, Any]],
    *,
    model: Optional[str] = None,
    temperature: float = 0.3,
    timeout_sec: Optional[int] = None,
    tools: Optional[List[Dict[str, Any]]] = None,
    tool_choice: Optional[str] = None,
) -> Dict[str, Any]:
    """Function Calling 对话：返回 assistant 消息（含 tool_calls）。"""
    payload: Dict[str, Any] = {
        'model': model or getattr(Config, 'AGENT_MODEL', None)
        or 'glm-4.5-flash',
        'messages': messages,
        'temperature': temperature,
    }
    if tools:
        payload['tools'] = tools
        payload['tool_choice'] = tool_choice or 'auto'

    data = _request_json('/chat/completions', payload, timeout_sec or _default_timeout())
    choices = data.get('choices') or []
    if not choices:
        raise LlmClientError('GLM API 未返回 choices')

    message = choices[0].get('message') or {}
    content = (message.get('content') or '').strip()
    tool_calls = _normalize_tool_calls(message.get('tool_calls'))
    if not content and not tool_calls:
        raise LlmClientError('GLM API 返回空内容')
    return {
        'role': 'assistant',
        'content': content or None,
        'tool_calls': tool_calls,
    }


def stream_chat_completion(
    messages: List[Dict[str, Any]],
    *,
    model: Optional[str] = None,
    temperature: float = 0.3,
    timeout_sec: Optional[int] = None,
    tools: Optional[List[Dict[str, Any]]] = None,
    tool_choice: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    """SSE 流式对话。

    产出事件：
    - ``{'type': 'content', 'text': str}`` 文本增量
    - ``{'type': 'tool_call_delta', 'index': int, 'id': str, 'name': str, 'arguments': str}``
    - ``{'type': 'finish', 'reason': str}`` 结束原因
    """
    payload: Dict[str, Any] = {
        'model': model or getattr(Config, 'AGENT_MODEL', None)
        or 'glm-4.5-flash',
        'messages': messages,
        'temperature': temperature,
        'stream': True,
    }
    if tools:
        payload['tools'] = tools
        payload['tool_choice'] = tool_choice or 'auto'

    req = _build_request('/chat/completions', payload, timeout_sec or _default_timeout())
    resp = None
    attempts = _retry_times() + 1
    for attempt in range(attempts):
        try:
            resp = urllib.request.urlopen(req, timeout=timeout_sec or _default_timeout())
            break
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_STATUS and attempt + 1 < attempts:
                delay = _retry_delay(attempt)
                logger.warning('GLM 流式 HTTP %s，%.1fs 后重试（%d/%d）', exc.code, delay, attempt + 1, attempts - 1)
                time.sleep(delay)
                req = _build_request('/chat/completions', payload, timeout_sec or _default_timeout())
                continue
            _raise_http_error(exc)
        except urllib.error.URLError as exc:
            if attempt + 1 < attempts:
                delay = _retry_delay(attempt)
                logger.warning('GLM 流式网络异常，%.1fs 后重试: %s', delay, exc)
                time.sleep(delay)
                req = _build_request('/chat/completions', payload, timeout_sec or _default_timeout())
                continue
            logger.warning('GLM stream network error: %s', exc)
            raise LlmClientError('GLM API 网络不可达') from exc

    if resp is None:
        raise LlmClientError('GLM API 请求失败')

    with resp:
        for raw_line in resp:
            line = raw_line.decode('utf-8', errors='replace').strip()
            if not line.startswith('data:'):
                continue
            data = line[len('data:'):].strip()
            if not data or data == '[DONE]':
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = chunk.get('choices') or []
            if not choices:
                continue
            choice = choices[0] or {}
            delta = choice.get('delta') or {}
            text = delta.get('content')
            if text:
                yield {'type': 'content', 'text': str(text)}
            for call in delta.get('tool_calls') or []:
                fn = call.get('function') or {}
                yield {
                    'type': 'tool_call_delta',
                    'index': int(call.get('index') or 0),
                    'id': call.get('id'),
                    'name': fn.get('name'),
                    'arguments': fn.get('arguments'),
                }
            if choice.get('finish_reason'):
                yield {'type': 'finish', 'reason': choice.get('finish_reason')}


def create_embeddings(
    texts: List[str],
    *,
    model: Optional[str] = None,
    timeout_sec: Optional[int] = None,
) -> List[List[float]]:
    """文本向量化（智谱 ``/embeddings``），用于 RAG 语义检索。"""
    if not texts:
        return []
    data = _request_json(
        '/embeddings',
        {
            'model': model or getattr(Config, 'EMBEDDING_MODEL', 'embedding-3'),
            'input': texts,
        },
        timeout_sec or min(_default_timeout(), 30),
    )
    items = data.get('data') or []
    vectors: List[List[float]] = []
    for item in sorted(items, key=lambda x: x.get('index', 0)):
        embedding = item.get('embedding') or []
        vectors.append([float(v) for v in embedding])
    if len(vectors) != len(texts):
        raise LlmClientError('Embedding 返回数量与输入不一致')
    return vectors
