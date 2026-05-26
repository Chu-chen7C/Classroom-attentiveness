"""智谱 GLM OpenAPI 客户端（OpenAI 兼容 Chat Completions）。"""
import json
import logging
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from app.config import Config

logger = logging.getLogger(__name__)


class LlmClientError(Exception):
    """LLM 调用失败。"""


def chat_completion(
    messages: List[Dict[str, str]],
    *,
    model: Optional[str] = None,
    temperature: float = 0.6,
    timeout_sec: Optional[int] = None,
) -> str:
    api_key = (getattr(Config, 'GLM_API_KEY', None) or '').strip()
    if not api_key:
        raise LlmClientError('未配置 GLM_API_KEY')

    base = (getattr(Config, 'GLM_API_BASE', None) or 'https://open.bigmodel.cn/api/paas/v4').rstrip('/')
    url = f'{base}/chat/completions'
    model_name = model or getattr(Config, 'GLM_MODEL', 'glm-4.5-air')
    timeout = timeout_sec or int(getattr(Config, 'GLM_REQUEST_TIMEOUT_SEC', 60))

    payload = {
        'model': model_name,
        'messages': messages,
        'temperature': temperature,
    }
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=body,
        method='POST',
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8')
    except urllib.error.HTTPError as exc:
        detail = ''
        try:
            detail = exc.read().decode('utf-8', errors='replace')
        except Exception:
            pass
        logger.warning('GLM HTTP error %s: %s', exc.code, detail[:500])
        raise LlmClientError(f'GLM API 请求失败 ({exc.code})') from exc
    except urllib.error.URLError as exc:
        logger.warning('GLM network error: %s', exc)
        raise LlmClientError('GLM API 网络不可达') from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LlmClientError('GLM API 返回非 JSON') from exc

    choices = data.get('choices') or []
    if not choices:
        raise LlmClientError('GLM API 未返回 choices')
    message = choices[0].get('message') or {}
    content = message.get('content')
    if not content or not str(content).strip():
        raise LlmClientError('GLM API 返回空内容')
    return str(content).strip()
