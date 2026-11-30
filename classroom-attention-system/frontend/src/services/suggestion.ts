import { api } from './api';
import type { InteractionSuggestion } from '../types';

interface SuggestionApiItem {
  id: string
  sessionId?: string
  classroomId?: string
  type: string
  title?: string
  description?: string
  durationMinutes?: number
  materials?: string
  priority?: 'high' | 'medium' | 'low' | number | string
  priorityCode?: string
  status?: string
  triggerCondition?: string
  createdAt?: string
  source?: string
  effect?: string
  beforeAttentionRate?: number | null
  afterAttentionRate?: number | null
  effectDelta?: number | null
}

export interface GenerateSuggestionsResult {
  suggestions: InteractionSuggestion[]
  source?: string
  model?: string
  generatedAt?: string
  skipped?: boolean
  message?: string
  refreshIntervalMinutes?: number
}

function mapSuggestion(item: SuggestionApiItem): InteractionSuggestion {
  const priority =
    item.priority === 'high' || item.priority === 'medium' || item.priority === 'low'
      ? item.priority
      : item.priorityCode === 'P0' || item.priorityCode === 'P1'
        ? 'high'
        : item.priorityCode === 'P3'
          ? 'low'
          : 'medium';

  return {
    id: item.id,
    type: item.type as InteractionSuggestion['type'],
    title: item.title,
    description: item.description,
    duration: item.durationMinutes,
    materials: item.materials,
    priority,
    triggerCondition: item.triggerCondition,
    createdAt: item.createdAt,
    source: item.source,
    status: item.status,
    effect: item.effect,
    beforeAttentionRate: item.beforeAttentionRate ?? null,
    afterAttentionRate: item.afterAttentionRate ?? null,
    effectDelta: item.effectDelta ?? null,
  };
}

export async function getSuggestions(classroomId: string, status = 'pending'): Promise<InteractionSuggestion[]> {
  const params = new URLSearchParams({ classroomId, status });
  const res = await api.get<SuggestionApiItem[]>(`/suggestions?${params.toString()}`);
  return (res || []).map(mapSuggestion);
}

export async function generateSuggestions(
  classroomId: string,
  sessionId?: string,
  options: { force?: boolean; useAi?: boolean } = {}
): Promise<GenerateSuggestionsResult> {
  const payload: Record<string, unknown> = {
    classroomId,
    useAi: options.useAi !== false,
    force: options.force === true,
  };
  if (sessionId) payload.sessionId = sessionId;
  const res = await api.post<{
    suggestions: SuggestionApiItem[]
    source?: string
    model?: string
    generatedAt?: string
    skipped?: boolean
    message?: string
    refreshIntervalMinutes?: number
  }>('/suggestions/generate', payload, {
    // GLM 生成通常需 30～60 秒，避免 30s 默认超时导致「加载失败」
    timeoutMs: 120000,
  });
  return {
    suggestions: (res?.suggestions || []).map(mapSuggestion),
    source: res?.source,
    model: res?.model,
    generatedAt: res?.generatedAt,
    skipped: res?.skipped,
    message: res?.message,
    refreshIntervalMinutes: res?.refreshIntervalMinutes,
  };
}

export async function executeSuggestion(suggestionId: string): Promise<{ message: string }> {
  return api.post(`/suggestions/${suggestionId}/execute`, {});
}

export async function dismissSuggestion(suggestionId: string): Promise<{ message: string }> {
  return api.post(`/suggestions/${suggestionId}/dismiss`, {});
}
