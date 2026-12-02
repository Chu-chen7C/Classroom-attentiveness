/**
 * AI 助教 Agent 前端服务。
 * 普通对话走 `/api/agent/chat`，流式对话走 `/api/agent/stream`（SSE over fetch）。
 */
import { api, ensureCsrfToken, getApiUrl } from './api';

export interface AgentToolStep {
  step: number
  tool: string
  arguments?: string
  ok: boolean
  summary?: string
  evidence?: string[]
  durationMs?: number
}

export interface AgentToolInfo {
  name: string
  description: string
  parameters: Record<string, unknown>
}

export interface AgentToolsResponse {
  enabled: boolean
  model: string
  maxSteps: number
  ragEnabled: boolean
  tools: AgentToolInfo[]
}

export type AgentEvent =
  | { type: 'step'; step: number }
  | { type: 'delta'; content: string }
  | { type: 'tool_call'; name: string; arguments: string }
  | ({ type: 'tool_result' } & AgentToolStep)
  | {
      type: 'done'
      source: string
      steps: AgentToolStep[]
      model?: string
      warning?: string
      answer?: string
      elapsedMs?: number
      references?: { label: string; path: string }[]
    }
  | { type: 'error'; message: string };

export interface AgentChatResult {
  answer: string
  steps: AgentToolStep[]
  source: string
  model?: string
  warning?: string
  error?: string
  elapsedMs?: number
}

export interface AgentChatPayload {
  message: string
  classroomId?: number | null
  history?: Array<{ role: 'user' | 'assistant'; content: string }>
}

export async function getAgentTools(): Promise<AgentToolsResponse> {
  return api.get<AgentToolsResponse>('/agent/tools');
}

export async function chatWithAgent(payload: AgentChatPayload): Promise<AgentChatResult> {
  return api.post<AgentChatResult>('/agent/chat', payload, { timeoutMs: 120000 });
}

function parseSseFrame(frame: string): AgentEvent | null {
  const lines = frame.split('\n');
  const data = lines
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trim())
    .join('');
  if (!data) return null;
  try {
    return JSON.parse(data) as AgentEvent;
  } catch {
    return null;
  }
}

/**
 * 发起流式对话，逐个回调 SSE 事件。
 * 返回的 AbortController 可用于“停止生成”。
 */
export async function streamAgent(
  payload: AgentChatPayload,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const csrf = await ensureCsrfToken();
  const response = await fetch(getApiUrl('/agent/stream'), {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...(csrf ? { 'X-CSRF-Token': csrf } : {}),
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok) {
    let detail = `请求失败 (${response.status})`;
    try {
      const data = await response.json();
      detail = data?.error || detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  if (!response.body) {
    throw new Error('浏览器不支持流式响应');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
    let index = buffer.indexOf('\n\n');
    while (index >= 0) {
      const frame = buffer.slice(0, index);
      buffer = buffer.slice(index + 2);
      const event = parseSseFrame(frame);
      if (event) onEvent(event);
      index = buffer.indexOf('\n\n');
    }
  }

  const tail = parseSseFrame(buffer);
  if (tail) onEvent(tail);
}
