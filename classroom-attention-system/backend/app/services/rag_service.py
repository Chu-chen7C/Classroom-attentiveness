"""课堂干预策略 RAG 检索服务。

知识库为 ``backend/knowledge/*.md``，按二级标题切块。
优先调用智谱 Embedding 做语义检索；调用失败或未配置密钥时，
自动回退到字符 n-gram 余弦相似度，保证离线可用。
"""
import hashlib
import logging
import math
import os
import re
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from app.config import Config
from app.paths import resolve_under_backend
from app.services.llm_client import LlmClientError, create_embeddings

logger = logging.getLogger(__name__)

_chunk_cache: Dict[str, Any] = {'signature': None, 'chunks': []}
_embedding_cache: Dict[str, List[float]] = {}
# Embedding 失败后的冷却时间，避免余额不足时每次检索都重复请求
_embedding_cooldown_until = 0.0
_EMBEDDING_COOLDOWN_SEC = 120


def _knowledge_dir() -> str:
    configured = getattr(Config, 'RAG_KNOWLEDGE_DIR', 'knowledge') or 'knowledge'
    if os.path.isabs(configured):
        return configured
    return resolve_under_backend(configured)


def _doc_title(path: str) -> str:
    """读取 Markdown 的一级标题作为文档名。"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                if line.startswith('# '):
                    return line[2:].strip()
    except OSError:
        pass
    return os.path.splitext(os.path.basename(path))[0]


def _split_sections(text: str) -> List[Tuple[str, str]]:
    """按二级标题切分 Markdown，返回 [(section_title, content)]。"""
    sections: List[Tuple[str, str]] = []
    current_title = '概述'
    buffer: List[str] = []
    for line in text.splitlines():
        if line.startswith('## '):
            if buffer:
                sections.append((current_title, '\n'.join(buffer).strip()))
                buffer = []
            current_title = line[3:].strip()
        elif line.startswith('# '):
            continue
        else:
            buffer.append(line)
    if buffer:
        sections.append((current_title, '\n'.join(buffer).strip()))
    return [(title, body) for title, body in sections if body]


def _load_chunks() -> List[Dict[str, str]]:
    """加载并缓存知识库分块；文件有变更时自动重建。"""
    directory = _knowledge_dir()
    if not os.path.isdir(directory):
        logger.warning('RAG 知识库目录不存在: %s', directory)
        return []

    files = sorted(
        os.path.join(directory, name)
        for name in os.listdir(directory)
        if name.lower().endswith('.md')
    )
    signature = tuple((p, os.path.getmtime(p)) for p in files)
    if _chunk_cache['signature'] == signature:
        return _chunk_cache['chunks']

    chunks: List[Dict[str, str]] = []
    for path in files:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
        except OSError as exc:
            logger.warning('读取知识库失败 %s: %s', path, exc)
            continue
        doc = _doc_title(path)
        for title, body in _split_sections(content):
            chunks.append({
                'doc': doc,
                'section': title,
                'content': body,
                'source': os.path.basename(path),
            })

    _chunk_cache['signature'] = signature
    _chunk_cache['chunks'] = chunks
    return chunks


def _char_ngrams(text: str, n: int = 2) -> Counter:
    """中文友好的字符 n-gram 词袋。"""
    cleaned = re.sub(r'\s+', '', text or '')
    if len(cleaned) <= n:
        return Counter([cleaned]) if cleaned else Counter()
    return Counter(cleaned[i:i + n] for i in range(len(cleaned) - n + 1))


def _cosine(a: Counter, b: Counter) -> float:
    """稀疏词袋余弦相似度。"""
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    dot = sum(a[k] * b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _vector_cosine(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _cache_key(text: str) -> str:
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


def _embedding_search(query: str, chunks: List[Dict[str, str]], top_k: int) -> List[Dict[str, Any]]:
    """向量检索，任何异常均向上抛出以便回退。"""
    texts = [c['content'] for c in chunks]
    missing = [t for t in texts if _cache_key(t) not in _embedding_cache]
    if missing:
        vectors = create_embeddings(missing)
        for text, vector in zip(missing, vectors):
            _embedding_cache[_cache_key(text)] = vector
    query_vector = create_embeddings([query])[0]

    scored = []
    for chunk in chunks:
        vector = _embedding_cache.get(_cache_key(chunk['content']))
        score = _vector_cosine(query_vector, vector or [])
        scored.append({**chunk, 'score': round(score, 4), 'retrieval': 'embedding'})
    scored.sort(key=lambda x: x['score'], reverse=True)
    return scored[:top_k]


def _ngram_search(query: str, chunks: List[Dict[str, str]], top_k: int) -> List[Dict[str, Any]]:
    """字符 n-gram 回退检索。"""
    query_bag = _char_ngrams(query)
    scored = []
    for chunk in chunks:
        score = _cosine(query_bag, _char_ngrams(chunk['content']))
        scored.append({**chunk, 'score': round(score, 4), 'retrieval': 'ngram'})
    scored.sort(key=lambda x: x['score'], reverse=True)
    return scored[:top_k]


def search(query: str, *, top_k: Optional[int] = None) -> Dict[str, Any]:
    """检索与问题最相关的课堂干预知识。

    返回 ``{'query', 'results', 'retrieval', 'message'}``。
    """
    if not getattr(Config, 'RAG_ENABLED', True):
        return {'query': query, 'results': [], 'retrieval': 'disabled', 'message': 'RAG 已关闭'}

    query = (query or '').strip()
    chunks = _load_chunks()
    if not query or not chunks:
        return {'query': query, 'results': [], 'retrieval': 'none', 'message': '知识库为空或问题为空'}

    limit = max(1, min(int(top_k or getattr(Config, 'RAG_TOP_K', 3)), 6))
    global _embedding_cooldown_until
    if ((getattr(Config, 'GLM_API_KEY', None) or '').strip()
            and time.time() >= _embedding_cooldown_until):
        try:
            results = _embedding_search(query, chunks, limit)
            return {
                'query': query,
                'results': results,
                'retrieval': 'embedding',
                'message': f'向量检索命中 {len(results)} 条',
            }
        except (LlmClientError, ValueError, KeyError) as exc:
            _embedding_cooldown_until = time.time() + _EMBEDDING_COOLDOWN_SEC
            logger.warning('向量检索失败，回退 n-gram: %s', exc)

    results = _ngram_search(query, chunks, limit)
    return {
        'query': query,
        'results': results,
        'retrieval': 'ngram',
        'message': f'字符检索命中 {len(results)} 条',
    }
