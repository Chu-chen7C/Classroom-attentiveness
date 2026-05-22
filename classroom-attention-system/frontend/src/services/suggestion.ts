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
  priority?: 'high' | 'medium' | 'low' | number
  status?: string
  triggerCondition?: string
  createdAt?: string
}

function mapSuggestion(item: SuggestionApiItem): InteractionSuggestion {
  return {
    id: item.id,
    type: item.type as InteractionSuggestion['type'],
    title: item.title,
    description: item.description,
    duration: item.durationMinutes,
    materials: item.materials,
    priority: item.priority,
    triggerCondition: item.triggerCondition,
    createdAt: item.createdAt,
  };
}

export async function getSuggestions(classroomId: string, status = 'pending'): Promise<InteractionSuggestion[]> {
  const params = new URLSearchParams({ classroomId, status });
  const res = await api.get<SuggestionApiItem[]>(`/suggestions?${params.toString()}`);
  return (res || []).map(mapSuggestion);
}

export async function generateSuggestions(classroomId: string, sessionId?: string): Promise<InteractionSuggestion[]> {
  const payload: Record<string, unknown> = { classroomId };
  if (sessionId) payload.sessionId = sessionId;
  const res = await api.post<{ suggestions: SuggestionApiItem[] }>('/suggestions/generate', payload);
  return (res?.suggestions || []).map(mapSuggestion);
}

export async function executeSuggestion(suggestionId: string): Promise<{ message: string }> {
  return api.post(`/suggestions/${suggestionId}/execute`, {});
}

export async function dismissSuggestion(suggestionId: string): Promise<{ message: string }> {
  return api.post(`/suggestions/${suggestionId}/dismiss`, {});
}
