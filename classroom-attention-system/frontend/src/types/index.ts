export interface ApiResponse<T = any> {
  code: number;
  message: string;
  data?: T;
}

export interface User {
  id: string;
  username: string;
  role: 'teacher' | 'student' | 'admin';
  real_name?: string;
  name?: string;
}

export interface Classroom {
  id: string;
  name: string;
  description: string | null;
  studentCount: number;
  courseType: string | null;
  startTime: string | null;
  endTime: string | null;
  status: string;
  createdAt: string;
  teacherId?: string;
  teacherName?: string;
}

export interface InteractionSuggestion {
  id: string;
  type: 'question' | 'encourage' | 'warn' | 'group_discussion' | 'targeted_question' | 'thinking_question' | 'break';
  title?: string;
  content?: string;
  description?: string;
  targetStudent?: string;
  timestamp?: string;
  priority?: 'high' | 'medium' | 'low' | number;
  duration?: number;
  materials?: string | string[];
  triggerCondition?: string;
  createdAt?: string;
  source?: string;
  status?: string;
  effect?: 'effective' | 'ineffective' | 'pending' | string;
  beforeAttentionRate?: number | null;
  afterAttentionRate?: number | null;
  effectDelta?: number | null;
}

export interface AttentionData {
  studentId: string;
  timestamp: string;
  attentionScore: number;
  behavior: 'focused' | 'distracted' | 'sleeping';
  attentionLevel?: 'high' | 'medium' | 'low' | string;
  studentName?: string;
  expressionType?: string;
  postureType?: string;
  stateType?: string;
}

export interface ChartData {
  time: string;
  value?: number | null;
  label?: string;
  timestamp?: string;
}
