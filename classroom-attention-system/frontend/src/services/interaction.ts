import { api } from './api';

export type QuestionType = 'choice' | 'blank' | 'poll';

export interface QuestionOption {
  key: string;
  text: string;
}

export interface InteractionQuestion {
  id: string;
  order: number;
  type: QuestionType;
  stem: string;
  options: QuestionOption[];
  correctAnswer: string;
  points: number;
  weight: number;
  attempts: number;
  correctCount: number;
  votes: { key: string; text: string; count: number }[];
}

export interface InteractionStudent {
  id: string;
  studentNumber: string;
  name: string;
  score: number;
  answered: number;
  correct: number;
}

export interface InteractionSummary {
  id: string;
  title: string;
  date: string | null;
  scheduleId: string | null;
  courseName: string;
  weekday: number | null;
  sectionStart: number | null;
  sectionEnd: number | null;
  classroomId: string;
  classroomName: string;
  questionCount?: number;
  responseCount?: number;
  participantCount?: number;
  totalScore?: number;
}

export interface InteractionResponseRow {
  id: string;
  questionId: string;
  questionOrder: number;
  stem: string;
  studentId: string;
  studentName: string;
  answer: string;
  isCorrect: boolean;
  score: number;
  respondedAt: string | null;
}

export interface InteractionDetail {
  interaction: InteractionSummary;
  questions: InteractionQuestion[];
  students: InteractionStudent[];
  responses: InteractionResponseRow[];
}

export interface QuestionPayload {
  type: QuestionType;
  stem: string;
  options?: string[];
  correctAnswer?: string;
  points: number;
  weight: number;
}

export interface CreateInteractionPayload {
  scheduleId: string;
  title: string;
  date?: string;
  questions: QuestionPayload[];
}

export interface StudentInteractionHistory {
  student: {
    id: string;
    studentNumber: string;
    name: string;
    classroomId: string;
    classroomName: string;
  };
  totalScore: number;
  totalAnswered: number;
  totalCorrect: number;
  accuracy: number;
  items: {
    interactionId: string;
    title: string;
    date: string | null;
    courseName: string;
    classroomName: string;
    answered: number;
    correct: number;
    score: number;
  }[];
  recent: {
    responseId: string;
    title: string;
    date: string | null;
    stem: string;
    type: QuestionType;
    answer: string;
    isCorrect: boolean;
    score: number;
    respondedAt: string | null;
  }[];
}

export const listInteractions = (scheduleId?: string) =>
  api.get<InteractionSummary[]>(
    scheduleId ? `/interactions?scheduleId=${encodeURIComponent(scheduleId)}` : '/interactions',
  );

export const createInteraction = (payload: CreateInteractionPayload) =>
  api.post<{ message: string; interaction: InteractionSummary }>('/interactions', payload);

export const getInteraction = (id: string) => api.get<InteractionDetail>(`/interactions/${id}`);

export const deleteInteraction = (id: string) =>
  api.delete<{ message: string }>(`/interactions/${id}`);

export const addInteractionResponse = (
  id: string,
  payload: { questionId: string; studentId: string; answer?: string; isCorrect: boolean },
) =>
  api.post<{
    message: string;
    responseId: string;
    score: number;
    isCorrect: boolean;
    studentTotal: number;
    studentAnswered: number;
  }>(`/interactions/${id}/responses`, payload);

export const getStudentInteractions = (studentId: string) =>
  api.get<StudentInteractionHistory>(`/interactions/students/${studentId}`);
