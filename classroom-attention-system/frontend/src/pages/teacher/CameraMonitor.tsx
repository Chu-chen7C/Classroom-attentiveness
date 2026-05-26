/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState, useEffect, useRef, useCallback, type CSSProperties } from 'react';

// #region agent log
const DEBUG_INGEST = 'http://127.0.0.1:7477/ingest/35d9631c-f20d-4a6f-b8f5-3cb1894ce70e';
const debugLog = (
  hypothesisId: string,
  location: string,
  message: string,
  data: Record<string, unknown> = {},
) => {
  fetch(DEBUG_INGEST, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Debug-Session-Id': 'e712d7' },
    body: JSON.stringify({
      sessionId: 'e712d7',
      runId: 'camera-debug',
      hypothesisId,
      location,
      message,
      data,
      timestamp: Date.now(),
    }),
  }).catch(() => {});
};
// #endregion
import {
  Card,
  Button,
  Select,
  Space,
  Tag,
  message,
  Row,
  Col,
  Statistic,
  Badge,
  Alert,
  List,
  Avatar,
  Typography,
  Switch,
  Slider,
  Tooltip,
  Modal,
  Spin,
} from 'antd';
import {
  CameraOutlined,
  VideoCameraOutlined,
  EyeOutlined,
  TeamOutlined,
  WarningOutlined,
  CheckCircleOutlined,
  SettingOutlined,
  FullscreenOutlined,
  ReloadOutlined,
  PauseCircleOutlined,
  PlayCircleOutlined,
  ScanOutlined,
} from '@ant-design/icons';
import {
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
} from 'recharts';
import { startAttentionSession, stopAttentionSession, classifyAttentionScore } from '../../services/attention';
import { getClassrooms } from '../../services/classroom';
import { api } from '../../services/api';

const { Text } = Typography;
const ACTIVE_MONITOR_CLASSROOM_KEY = 'activeMonitorClassroomId';

interface DetectedFace {
  id: string
  studentId: string
  name: string
  attentionScore: number
  attentionLevel: 'high' | 'medium' | 'low'
  confidence: number
  position: { x: number; y: number; width: number; height: number }
  expressionType: string
  postureType: string
  stateType: string
  eyeStatus: string
  behaviorTag?: string
  headDownDurationSec?: number
  writingActive?: boolean
  handRaised?: boolean
  sleepingOnDesk?: boolean
  reidMatched?: boolean
  identityMatchSource?: 'face' | 'reid' | 'cache' | 'none'
  pitchDeg?: number | null
  yawDeg?: number | null
  rollDeg?: number | null
  personTrackId?: number | null
  personBbox?: number[] | null
  unknownReasons?: string[]
  behaviorCls?: string | null
  behaviorClsConf?: number | null
  attentionSource?: string
  headOrientation?: string
  primaryReason?: string
  writingConfirmed?: boolean
  behaviorDetections?: Array<{ class: string; confidence: number }>
}

interface MonitoringResult {
  faces: Array<{
    bbox: number[]
    landmarks?: number[]
    confidence: number
    attention_score: number
    attention_level: string
    expression_type: string
    posture_type: string
    state_type?: string
    eye_status?: string
    eye_count?: number
    behavior?: {
      behavior?: string
      headDownDurationSec?: number
      writingActive?: boolean
      handRaised?: boolean
      sleepingOnDesk?: boolean
      concentrationTag?: string
      poseFlags?: {
        handRaised?: boolean
        headDownPose?: boolean
        headUpPose?: boolean
        turningHeadPose?: boolean
      }
    }
    track_id?: number
    person_track_id?: number | null
    person_bbox?: number[] | null
    pose_keypoints?: number[][]
    pitch_deg?: number | null
    yaw_deg?: number | null
    roll_deg?: number | null
    matched_student?: {
      id: string
      name: string
      student_number: string
    }
    identity_quality?: {
      allow_match?: boolean
      face_blur?: number
      face_area_ratio?: number
      reject_reasons?: string[]
    }
    identity_match_source?: 'face' | 'reid' | 'cache' | 'none'
    behavior_cls?: string | null
    behavior_cls_conf?: number | null
    attention_source?: string
    head_orientation?: string
    primary_reason?: string
    writing_confirmed?: boolean
    score_breakdown?: {
      primary_reason?: string
      final_score?: number
      items?: Array<{ key: string; label: string; value?: number | string; detail?: string }>
    }
    behavior_detections?: Array<{ class: string; confidence: number; bbox?: number[] }>
    behavior_detect?: Record<string, unknown>
  }>
  behaviorDetector?: {
    enabled?: boolean
    ready?: boolean
    model_path?: string | null
  }
  attentionClassifier?: {
    enabled?: boolean
    ready?: boolean
    model_path?: string | null
  }
  totalFaces: number
  avgAttentionScore: number
  highAttentionRate: number
  mediumAttentionRate: number
  lowAttentionRate: number
  headDownRate?: number
  headUpRate?: number
  eyesClosedRate?: number
  turningHeadRate?: number
  processingTimeMs?: number
  cameraOccluded?: boolean
  heldFromPrevious?: boolean
  frameQuality?: {
    acceptable?: boolean
    reason?: string
    metrics?: Record<string, number>
  }
}

function formatRequestError(err: unknown): string {
  if (typeof err === 'string') return err;
  if (!err || typeof err !== 'object') return String(err ?? '未知错误');
  const e = err as Record<string, unknown>;
  if (typeof e.message === 'string' && e.message.trim()) return e.message;
  if (typeof e.error === 'string' && e.error.trim()) return e.error;
  if (e.aborted) return '请求被中断';
  const code = e.code != null ? ` (${e.code})` : '';
  try {
    const brief = { code: e.code, error: e.error, message: e.message };
    return `${JSON.stringify(brief)}${code}`;
  } catch {
    return `请求失败${code}`;
  }
}

function iou(a: { x: number; y: number; width: number; height: number }, b: { x: number; y: number; width: number; height: number }) {
  const ax2 = a.x + a.width;
  const ay2 = a.y + a.height;
  const bx2 = b.x + b.width;
  const by2 = b.y + b.height;

  const interX1 = Math.max(a.x, b.x);
  const interY1 = Math.max(a.y, b.y);
  const interX2 = Math.min(ax2, bx2);
  const interY2 = Math.min(ay2, by2);

  const interW = Math.max(0, interX2 - interX1);
  const interH = Math.max(0, interY2 - interY1);
  const interArea = interW * interH;
  if (interArea <= 0) return 0;

  const areaA = a.width * a.height;
  const areaB = b.width * b.height;
  const union = areaA + areaB - interArea;
  if (union <= 0) return 0;
  return interArea / union;
}

/** 同一学生多条检测框时去重（相对宽松） */
function geomDuplicateSamePerson(a: DetectedFace['position'], b: DetectedFace['position']): boolean {
  const iv = iou(a, b);
  if (iv > 0.25) return true;
  const cx1 = a.x + a.width / 2;
  const cy1 = a.y + a.height / 2;
  const cx2 = b.x + b.width / 2;
  const cy2 = b.y + b.height / 2;
  const dist = Math.hypot(cx1 - cx2, cy1 - cy2);
  const ref = Math.max(a.width, a.height, b.width, b.height);
  return dist < ref * 0.35;
}

/** 低头时脸区+头顶常出现上下叠框：水平重叠大、垂直距离适中 */
function geomHeadDownStackPair(a: DetectedFace['position'], b: DetectedFace['position']): boolean {
  const ax2 = a.x + a.width;
  const bx2 = b.x + b.width;
  const overlapX = Math.max(0, Math.min(ax2, bx2) - Math.max(a.x, b.x));
  const minW = Math.max(1, Math.min(a.width, b.width));
  if (overlapX / minW < 0.4) return false;
  const cy1 = a.y + a.height / 2;
  const cy2 = b.y + b.height / 2;
  const dy = Math.abs(cy1 - cy2);
  const refH = Math.max(a.height, b.height);
  return dy < refH * 1.65;
}

/** 均为未识别时：仅在高重叠下合并，避免相邻两人被合成一人 */
function geomDuplicateUnknownPair(a: DetectedFace['position'], b: DetectedFace['position']): boolean {
  const iv = iou(a, b);
  if (iv > 0.42) return true;
  if (geomHeadDownStackPair(a, b)) return true;
  const cx1 = a.x + a.width / 2;
  const cy1 = a.y + a.height / 2;
  const cx2 = b.x + b.width / 2;
  const cy2 = b.y + b.height / 2;
  const dist = Math.hypot(cx1 - cx2, cy1 - cy2);
  const ref = Math.max(a.width, a.height, b.width, b.height);
  return iv > 0.18 && dist < ref * 0.35;
}

function mergeDuplicateFaces(faces: DetectedFace[]): DetectedFace[] {
  if (faces.length <= 1) return faces;

  const sorted = [...faces].sort(
    (a, b) => (b.position.width * b.position.height) - (a.position.width * a.position.height)
  );
  const kept: DetectedFace[] = [];

  for (const face of sorted) {
    const duplicate = kept.some((k) => {
      const aSid = face.studentId || '';
      const bSid = k.studentId || '';
      if (aSid && bSid && aSid !== bSid) return false;
      if (geomHeadDownStackPair(face.position, k.position)) return true;
      if (geomDuplicateSamePerson(face.position, k.position)) return true;
      if (aSid && bSid && aSid === bSid) return true;
      return geomDuplicateUnknownPair(face.position, k.position);
    });
    if (!duplicate) kept.push(face);
  }

  return kept;
}

const CameraMonitor = () => {
  const [isMonitoring, setIsMonitoring] = useState(false);
  const [selectedClassId, setSelectedClassId] = useState<string>('');
  const [classes, setClasses] = useState<{ id: string; name: string }[]>([]);
  const [detectedFaces, setDetectedFaces] = useState<DetectedFace[]>([]);
  const [attentionData, setAttentionData] = useState<any[]>([]);
  const [showSettings, setShowSettings] = useState(false);
  const [detectionInterval, setDetectionInterval] = useState(600);
  const [autoRecord, setAutoRecord] = useState(true);
  const [detecting, setDetecting] = useState(false);
  const [fps, setFps] = useState(0);
  const [useLocalDetection, setUseLocalDetection] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [lastError, setLastError] = useState<string>('');
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [detectionStats, setDetectionStats] = useState<{ total: number; success: number; failed: number }>({ total: 0, success: 0, failed: 0 });
  const [cameraFrameWarning, setCameraFrameWarning] = useState('');
  const [isCameraReady, setIsCameraReady] = useState(false);
  const [isStartingCamera, setIsStartingCamera] = useState(false);
  const [lastPersistStats, setLastPersistStats] = useState<{
    behaviorRows: number;
    attentionRows: number;
    skippedThrottle: number;
    errors: string[];
  } | null>(null);

  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement>(null);
  const overlaySizeRef = useRef<{ cssW: number; cssH: number; dpr: number }>({ cssW: 0, cssH: 0, dpr: 0 });
  const monitorContainerRef = useRef<HTMLDivElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const fpsTimerRef = useRef<number | null>(null);
  const frameCountRef = useRef(0);
  const isMonitoringRef = useRef(isMonitoring);
  const isCameraReadyRef = useRef(isCameraReady);
  const detectionIntervalRef = useRef(detectionInterval);
  const requestInFlightRef = useRef(false);
  const pendingSendRef = useRef(false);
  const requestStartedAtRef = useRef<number | null>(null);
  const latencyEmaRef = useRef<number>(0);
  const autoTuneTsRef = useRef<number>(0);
  const statusStreakRef = useRef({ ok: 0, fail: 0 });
  const fpsEmaRef = useRef(0);
  const monitorSessionRef = useRef(0);
  const monitorBootstrapUntilRef = useRef(0);
  const FAST_MONITOR_INTERVAL_MS = 500;
  const MONITOR_BOOTSTRAP_MS = 3500;
  const MIN_MONITOR_INTERVAL_MS = 500;
  const MAX_MONITOR_INTERVAL_MS = 2000;
  const attentionSessionIdRef = useRef<string | null>(null);
  const requestAbortRef = useRef<AbortController | null>(null);
  const lastStatusChangeRef = useRef(0);
  const lastTickAtRef = useRef<number | null>(null);
  const captureSizeRef = useRef<{ width: number; height: number }>({ width: 640, height: 480 });
  const localModeWarnedRef = useRef(false);
  const lastAnalyzeErrorToastRef = useRef(0);
  const lastNonemptyFacesAtRef = useRef(0);
  const mountGenerationRef = useRef(0);
  const cameraStartAbortRef = useRef<AbortController | null>(null);
  const cameraStartInFlightRef = useRef(false);
  const cameraRestartTimerRef = useRef<number | null>(null);
  const cameraSkipLoggedRef = useRef(false);
  const startCameraRef = useRef<() => Promise<boolean>>(async () => false);
  const stopCameraRef = useRef<() => void>(() => {});
  const scheduleCameraRestartRef = useRef<(reason: string) => void>(() => {});

  const scheduleCameraRestart = useCallback((reason: string) => {
    // #region agent log
    debugLog('H7', 'CameraMonitor:scheduleRestart', 'schedule restart', {
      reason,
      monitoring: isMonitoringRef.current,
      cameraReady: isCameraReadyRef.current,
      trackLive: streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live') ?? false,
    });
    // #endregion
    if (!isMonitoringRef.current) return;
    if (cameraRestartTimerRef.current) {
      window.clearTimeout(cameraRestartTimerRef.current);
    }
    cameraRestartTimerRef.current = window.setTimeout(async () => {
      cameraRestartTimerRef.current = null;
      if (!isMonitoringRef.current || cameraStartInFlightRef.current) return;
      const trackLive = streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live');
      const hasFrame = Boolean(videoRef.current && videoRef.current.videoWidth > 0);
      if (trackLive && hasFrame) {
        if (!isCameraReadyRef.current) {
          isCameraReadyRef.current = true;
          setIsCameraReady(true);
          setLastError('');
        }
        return;
      }
      console.warn('[CameraMonitor] 自动重连摄像头:', reason);
      setIsStartingCamera(true);
      const ok = await startCameraRef.current();
      setIsStartingCamera(false);
      if (ok) {
        setLastError('');
      }
    }, 600);
  }, []);
  scheduleCameraRestartRef.current = scheduleCameraRestart;

  useEffect(() => {
    isMonitoringRef.current = isMonitoring;
  }, [isMonitoring]);

  useEffect(() => {
    isCameraReadyRef.current = isCameraReady;
  }, [isCameraReady]);

  useEffect(() => {
    detectionIntervalRef.current = detectionInterval;
    if (isMonitoring && timerRef.current) {
      clearInterval(timerRef.current);
      lastTickAtRef.current = null;
      timerRef.current = window.setInterval(() => {
        sendFrameToBackend();
      }, detectionInterval);
      message.success(`检测间隔已调整为 ${(detectionInterval / 1000).toFixed(2)} 秒`);
    }
  }, [detectionInterval]);

  useEffect(() => {
    if (!isMonitoring) return;
    let cancelled = false;
    const syncSqlSession = async () => {
      if (autoRecord && selectedClassId && !attentionSessionIdRef.current) {
        try {
          const r = await startAttentionSession(Number(selectedClassId));
          if (cancelled) return;
          attentionSessionIdRef.current = r.sessionId;
        } catch (e: any) {
          if (cancelled || e?.name === 'AbortError') return;
          console.warn('[CameraMonitor] startAttentionSession failed', e);
          message.warning('未能创建课堂 SQL 会话，监控继续但不写入数据库');
        }
      }
      if (!autoRecord && attentionSessionIdRef.current) {
        const sid = attentionSessionIdRef.current;
        attentionSessionIdRef.current = null;
        try {
          await stopAttentionSession(sid);
        } catch {
          /* ignore */
        }
      }
    };
    syncSqlSession();
    return () => {
      cancelled = true;
    };
  }, [autoRecord, isMonitoring, selectedClassId]);

  useEffect(() => {
    if (!isMonitoring) return;
    if (timerRef.current) {
      clearInterval(timerRef.current);
    }
    lastTickAtRef.current = null;
    timerRef.current = window.setInterval(() => {
      sendFrameToBackend();
    }, detectionInterval);

    return () => {
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [isMonitoring, autoRecord, selectedClassId]);

  useEffect(() => {
    const onFullscreenChange = () => {
      const active = document.fullscreenElement === monitorContainerRef.current;
      setIsFullscreen(active);
    };
    document.addEventListener('fullscreenchange', onFullscreenChange);
    return () => {
      document.removeEventListener('fullscreenchange', onFullscreenChange);
    };
  }, []);

  useEffect(() => {
    const onVisibilityChange = () => {
      if (document.visibilityState !== 'visible') return;
      if (!isMonitoringRef.current) return;
      const trackLive = streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live');
      const hasFrame = Boolean(videoRef.current && videoRef.current.videoWidth > 0);
      if (!trackLive || !hasFrame) {
        scheduleCameraRestartRef.current('page-visible');
      }
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => document.removeEventListener('visibilitychange', onVisibilityChange);
  }, []);

  const cleanup = useCallback(() => {
    const sid = attentionSessionIdRef.current;
    attentionSessionIdRef.current = null;
    if (sid && isMonitoringRef.current) {
      stopAttentionSession(sid).catch(() => {});
      isMonitoringRef.current = false;
    }
    if (cameraRestartTimerRef.current) {
      window.clearTimeout(cameraRestartTimerRef.current);
      cameraRestartTimerRef.current = null;
    }
    if (timerRef.current) clearInterval(timerRef.current);
    if (fpsTimerRef.current) cancelAnimationFrame(fpsTimerRef.current);
    if (requestAbortRef.current) {
      try {
        requestAbortRef.current.abort();
      } catch (e: any) {
        if (e?.name !== 'AbortError') {
          console.warn('[CameraMonitor] abort error:', e);
        }
      }
      requestAbortRef.current = null;
    }
    stopCameraRef.current();
  }, []);

  useEffect(() => {
    const mountGeneration = ++mountGenerationRef.current;
    loadClasses();
    initChart();
    checkBackendHealth();
    return () => {
      // 仅在本轮 mount 真正卸载时清理，避免 StrictMode 二次挂载误杀摄像头
      setTimeout(() => {
        if (mountGenerationRef.current === mountGeneration) {
          cleanup();
        }
      }, 0);
    };
  }, []);

  const loadClasses = async () => {
    try {
      const data = await getClassrooms();
      const mapped = data.map((c: any) => ({ id: c.id, name: c.name }));
      setClasses(mapped);
      if (mapped.length > 0) {
        const savedClassId = localStorage.getItem(ACTIVE_MONITOR_CLASSROOM_KEY) || '';
        const preferred = mapped.find((c) => c.id === savedClassId)?.id || mapped[0].id;
        setSelectedClassId((prev) => prev || preferred);
      }
      console.log('[CameraMonitor] 加载班级列表成功:', data.length);
    } catch (err) {
      console.error('[CameraMonitor] 获取班级列表失败:', err);
    }
  };

  useEffect(() => {
    if (selectedClassId) {
      localStorage.setItem(ACTIVE_MONITOR_CLASSROOM_KEY, selectedClassId);
    }
  }, [selectedClassId]);

  const checkBackendHealth = async () => {
    setBackendStatus('checking');
    statusStreakRef.current = { ok: 0, fail: 0 };
    try {
      const health = await api.get<any>('/face/health');
      console.log('[CameraMonitor] 后端健康检查通过:', health);
      setBackendStatus('online');
      setUseLocalDetection(false);
    } catch (err) {
      console.warn('[CameraMonitor] 后端不可达，将使用本地检测模式:', err);
      setBackendStatus('offline');
      setUseLocalDetection(true);
      if (!localModeWarnedRef.current) {
        localModeWarnedRef.current = true;
        message.warning('后端不可用，已切换离线检测：仅框选目标与专注度，不进行姓名识别');
      }
    }
  };

  const performLocalDetection = (): DetectedFace[] => {
    if (!videoRef.current || !overlayCanvasRef.current) return [];

    const video = videoRef.current;
    const canvas = overlayCanvasRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx || !video.videoWidth) return [];

    // Stabilize overlay canvas sizing to avoid jitter (canvas resize clears buffer and can trigger layout thrash).
    const rect = (monitorContainerRef.current || video).getBoundingClientRect();
    const cssW = Math.max(1, Math.round(rect.width || video.clientWidth || video.videoWidth || 640));
    const cssH = Math.max(1, Math.round(rect.height || video.clientHeight || video.videoHeight || 480));
    const dpr = Math.max(1, Math.min(2, Math.round((window.devicePixelRatio || 1) * 100) / 100));
    const prev = overlaySizeRef.current;
    if (prev.cssW !== cssW || prev.cssH !== cssH || prev.dpr !== dpr) {
      overlaySizeRef.current = { cssW, cssH, dpr };
      canvas.width = Math.floor(cssW * dpr);
      canvas.height = Math.floor(cssH * dpr);
      // Map drawing units to CSS pixels
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    } else {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    ctx.clearRect(0, 0, cssW, cssH);

    const tempCanvas = document.createElement('canvas');
    tempCanvas.width = 320;
    tempCanvas.height = 240;
    const tempCtx = tempCanvas.getContext('2d');
    if (!tempCtx) return [];

    tempCtx.drawImage(video, 0, 0, 320, 240);
    const imageData = tempCtx.getImageData(0, 0, 320, 240);
    const data = imageData.data;

    const faces: DetectedFace[] = [];
    const scaleX = cssW / 320;
    const scaleY = cssH / 240;

    for (let y = 20; y < 220; y += 30) {
      for (let x = 20; x < 300; x += 30) {
        const idx = (y * 320 + x) * 4;
        const r = data[idx];
        const g = data[idx + 1];
        const b = data[idx + 2];

        const isSkinTone = (
          r > 95 && g > 40 && b > 20 &&
          r > g && r > b &&
          Math.abs(r - g) > 15 &&
          r - g > 15
        );

        if (isSkinTone) {
          let regionSize = 0;
          let minX = x, maxX = x, minY = y, maxY = y;

          for (let dy = -20; dy <= 20; dy += 2) {
            for (let dx = -20; dx <= 20; dx += 2) {
              const checkX = x + dx;
              const checkY = y + dy;
              if (checkX >= 0 && checkX < 320 && checkY >= 0 && checkY < 240) {
                const cIdx = (checkY * 320 + checkX) * 4;
                const cr = data[cIdx];
                const cg = data[cIdx + 1];
                const cb = data[cIdx + 2];
                if (cr > 95 && cg > 40 && cb > 20 && cr > cg && cr > cb) {
                  regionSize++;
                  minX = Math.min(minX, checkX);
                  maxX = Math.max(maxX, checkX);
                  minY = Math.min(minY, checkY);
                  maxY = Math.max(maxY, checkY);
                }
              }
            }
          }

          if (regionSize > 150) {
            const width = (maxX - minX) * scaleX;
            const height = (maxY - minY) * scaleY;
            const posX = minX * scaleX;
            const posY = minY * scaleY;

            if (width > 40 && height > 50 && width < cssW * 0.5 && height < cssH * 0.5) {
              const isDuplicate = faces.some(f =>
                Math.abs(f.position.x - posX) < width * 0.5 &&
                Math.abs(f.position.y - posY) < height * 0.5
              );

              if (!isDuplicate) {
                const attentionScore = 4 + Math.random() * 5; // keep consistent with backend (0~10 scale)
                const attentionLevel = classifyAttentionScore(attentionScore);
                const face: DetectedFace = {
                  id: `local-${faces.length}`,
                  studentId: '',
                  name: '检测目标(离线)',
                  attentionScore,
                  attentionLevel,
                  confidence: 0.7 + Math.random() * 0.25,
                  position: { x: posX, y: posY, width, height },
                  expressionType: 'neutral',
                  postureType: 'sitting_upright',
                  stateType: 'looking_forward',
                  eyeStatus: 'open',
                };
                faces.push(face);
              }
            }
          }
          break;
        }
      }
    }

    faces.forEach((face) => {
      const { x, y, width: w, height: h } = face.position;
      const color = face.attentionLevel === 'high' ? '#00e676' :
        face.attentionLevel === 'low' ? '#ff5252' : '#faad14';

      ctx.strokeStyle = color;
      ctx.lineWidth = 3;
      ctx.strokeRect(x, y, w, h);

      ctx.fillStyle = color;
      ctx.fillRect(x, y - 24, Math.max(100, w * 0.6), 24);
      ctx.fillStyle = '#fff';
      ctx.font = 'bold 14px sans-serif';
      ctx.fillText(`${face.name} (${(face.confidence * 100).toFixed(0)}%)`, x + 6, y - 6);
    });

    return faces;
  };

  const initChart = () => {
    const initialData = [];
    for (let i = 0; i < 12; i++) {
      initialData.push({
        time: `${8 + Math.floor(i / 12)}:${String((i * 5) % 60).padStart(2, '0')}`,
        attention: 0,
        faces: 0,
      });
    }
    setAttentionData(initialData);
  };

  const isVideoContainerVisible = (): boolean => {
    const container = monitorContainerRef.current;
    if (!container) return false;
    const rect = container.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const waitForVideoElement = async (): Promise<HTMLVideoElement | null> => {
    for (let i = 0; i < 60; i++) {
      if (videoRef.current) return videoRef.current;
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    }
    return null;
  };

  const waitForVideoFrame = (video: HTMLVideoElement, timeoutMs = 6000): Promise<boolean> => {
    if (video.videoWidth > 0 && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
      return Promise.resolve(true);
    }
    return new Promise((resolve) => {
      const timer = window.setTimeout(() => {
        video.removeEventListener('loadeddata', onReady);
        video.removeEventListener('canplay', onReady);
        resolve(video.videoWidth > 0);
      }, timeoutMs);
      const onReady = () => {
        if (video.videoWidth > 0) {
          window.clearTimeout(timer);
          video.removeEventListener('loadeddata', onReady);
          video.removeEventListener('canplay', onReady);
          resolve(true);
        }
      };
      video.addEventListener('loadeddata', onReady);
      video.addEventListener('canplay', onReady);
    });
  };

  const releaseStream = () => {
    // #region agent log
    debugLog('H7', 'CameraMonitor:releaseStream', 'releasing stream', {
      hadStream: Boolean(streamRef.current),
      monitoring: isMonitoringRef.current,
    });
    // #endregion
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        track.onended = null;
        track.stop();
      });
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    isCameraReadyRef.current = false;
    setIsCameraReady(false);
  };

  const startCamera = async (): Promise<boolean> => {
    const containerRect = monitorContainerRef.current?.getBoundingClientRect();
    // #region agent log
    debugLog('H2', 'CameraMonitor:startCamera:entry', 'startCamera called', {
      inFlight: cameraStartInFlightRef.current,
      containerW: containerRect?.width ?? 0,
      containerH: containerRect?.height ?? 0,
      visible: isVideoContainerVisible(),
      hasMediaDevices: Boolean(navigator.mediaDevices?.getUserMedia),
    });
    // #endregion
    if (cameraStartInFlightRef.current) {
      // #region agent log
      debugLog('H4', 'CameraMonitor:startCamera:blocked', 'blocked by inFlight', {});
      // #endregion
      return false;
    }
    cameraStartInFlightRef.current = true;
    cameraStartAbortRef.current?.abort();
    const abortController = new AbortController();
    cameraStartAbortRef.current = abortController;

    const finishStart = (ok: boolean) => {
      cameraStartInFlightRef.current = false;
      return ok;
    };

    if (!navigator.mediaDevices?.getUserMedia) {
      message.error('当前浏览器不支持摄像头访问');
      return finishStart(false);
    }

    if (!isVideoContainerVisible()) {
      // #region agent log
      debugLog('H2', 'CameraMonitor:startCamera:notVisible', 'container not visible', {
        containerW: containerRect?.width ?? 0,
        containerH: containerRect?.height ?? 0,
      });
      // #endregion
      message.error('摄像头区域不可见，请确保在「摄像头监控」页面再启动');
      return finishStart(false);
    }

    const existingTrack = streamRef.current?.getVideoTracks()[0];
    const existingVideo = videoRef.current;
    if (
      existingTrack?.readyState === 'live' &&
      existingVideo &&
      existingVideo.videoWidth > 0 &&
      existingVideo.srcObject === streamRef.current
    ) {
      isCameraReadyRef.current = true;
      setIsCameraReady(true);
      // #region agent log
      debugLog('H7', 'CameraMonitor:startCamera:reuse', 'reuse live stream', {
        videoWidth: existingVideo.videoWidth,
        videoHeight: existingVideo.videoHeight,
      });
      // #endregion
      return finishStart(true);
    }

    releaseStream();

    const constraintCandidates: MediaStreamConstraints[] = [
      { video: true, audio: false },
      { video: { facingMode: 'user' }, audio: false },
      {
        video: {
          width: { ideal: 1280 },
          height: { ideal: 720 },
          facingMode: 'user',
          frameRate: { ideal: 30 },
        },
        audio: false,
      },
    ];

    let stream: MediaStream | null = null;
    let lastErr: unknown = null;
    for (const constraints of constraintCandidates) {
      if (abortController.signal.aborted) {
        return finishStart(false);
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia(constraints);
        // #region agent log
        debugLog('H1', 'CameraMonitor:startCamera:gumOk', 'getUserMedia success', {
          trackCount: stream?.getVideoTracks().length ?? 0,
          trackState: stream?.getVideoTracks()[0]?.readyState ?? 'none',
        });
        // #endregion
        break;
      } catch (err) {
        lastErr = err;
        // #region agent log
        debugLog('H1', 'CameraMonitor:startCamera:gumFail', 'getUserMedia failed', {
          errorName: (err as { name?: string })?.name ?? 'unknown',
        });
        // #endregion
      }
    }

    if (abortController.signal.aborted) {
      stream?.getTracks().forEach((track) => track.stop());
      return finishStart(false);
    }

    if (!stream) {
      const err = lastErr as { name?: string } | null;
      // #region agent log
      debugLog('H1', 'CameraMonitor:startCamera:noStream', 'all constraints failed', {
        errorName: err?.name ?? 'unknown',
        aborted: abortController.signal.aborted,
      });
      // #endregion
      console.error('Camera error:', err);
      let errMsg = '无法访问摄像头';
      if (err?.name === 'NotAllowedError' || err?.name === 'PermissionDeniedError') {
        errMsg = '摄像头权限被拒绝，请在浏览器设置中允许摄像头访问';
      } else if (err?.name === 'NotFoundError' || err?.name === 'DevicesNotFoundError') {
        errMsg = '未检测到摄像头设备';
      } else if (err?.name === 'NotReadableError' || err?.name === 'TrackStartError') {
        errMsg = '摄像头被其他程序占用，请关闭后重试';
      } else if (err?.name === 'OverconstrainedError') {
        errMsg = '摄像头不支持当前分辨率，请刷新后重试';
      }
      message.error(errMsg);
      setIsCameraReady(false);
      return finishStart(false);
    }

    streamRef.current = stream;
    const videoTrack = stream.getVideoTracks()[0];
    if (videoTrack) {
      videoTrack.onended = () => {
        // #region agent log
        debugLog('H5', 'CameraMonitor:track:onended', 'video track ended', {
          trackState: videoTrack.readyState,
          monitoring: isMonitoringRef.current,
        });
        // #endregion
        isCameraReadyRef.current = false;
        setIsCameraReady(false);
        setLastError('摄像头连接已断开，正在尝试重新连接…');
        scheduleCameraRestartRef.current('track-ended');
      };
    }

    const videoEl = await waitForVideoElement();
    if (!videoEl || abortController.signal.aborted) {
      stream.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      setIsCameraReady(false);
      if (!abortController.signal.aborted) {
        message.error('视频组件未就绪，请刷新页面后重试');
      }
      return finishStart(false);
    }

    try {
      videoEl.srcObject = stream;
      videoEl.muted = true;
      videoEl.playsInline = true;
      await videoEl.play();
    } catch (playErr) {
      console.error('Camera play error:', playErr);
      releaseStream();
      message.error('摄像头画面无法播放，请检查浏览器权限或设备状态');
      return finishStart(false);
    }

    const frameReady = await waitForVideoFrame(videoEl);
    // #region agent log
    debugLog('H3', 'CameraMonitor:startCamera:afterPlay', 'play and frame check', {
      frameReady,
      aborted: abortController.signal.aborted,
      videoWidth: videoEl.videoWidth,
      videoHeight: videoEl.videoHeight,
      readyState: videoEl.readyState,
      trackState: videoTrack?.readyState ?? 'none',
    });
    // #endregion
    if (!frameReady || abortController.signal.aborted) {
      releaseStream();
      if (!abortController.signal.aborted) {
        message.error('摄像头已打开但未收到画面，请检查设备连接或权限');
      }
      return finishStart(false);
    }

    if (videoTrack && videoTrack.readyState !== 'live') {
      releaseStream();
      message.error('摄像头轨道未激活，请重试或更换设备');
      return finishStart(false);
    }

    isCameraReadyRef.current = true;
    setIsCameraReady(true);
    if (cameraStartAbortRef.current === abortController) {
      cameraStartAbortRef.current = null;
    }
    message.success('摄像头已启动');
    // #region agent log
    debugLog('H3', 'CameraMonitor:startCamera:success', 'camera ready', {
      videoWidth: videoEl.videoWidth,
      videoHeight: videoEl.videoHeight,
    });
    // #endregion
    return finishStart(true);
  };
  startCameraRef.current = startCamera;

  const stopCamera = () => {
    cameraStartAbortRef.current?.abort();
    cameraStartAbortRef.current = null;
    releaseStream();
  };
  stopCameraRef.current = stopCamera;

  const captureFrame = async (): Promise<Blob | null> => {
    if (!videoRef.current || !canvasRef.current || !videoRef.current.videoWidth) return null;

    const video = videoRef.current;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');

    if (!ctx) return null;

    // 根据检测间隔动态调整分辨率
    const interval = detectionIntervalRef.current;
    let targetWidth, quality;

    // 优化分辨率选择逻辑，考虑实际视频尺寸和性能
    const videoWidth = video.videoWidth || 640;
    const videoHeight = video.videoHeight || 480;

    if (interval <= 200) {
      // 高速模式：较低分辨率
      targetWidth = Math.min(480, videoWidth);
      quality = 0.6;
    } else if (interval <= 500) {
      // 平衡模式：中等分辨率
      targetWidth = Math.min(640, videoWidth);
      quality = 0.7;
    } else {
      // 高质量模式：较高分辨率
      targetWidth = Math.min(800, videoWidth);
      quality = 0.8;
    }

    // 确保目标宽度不超过原始视频宽度
    const scale = targetWidth / videoWidth;
    canvas.width = targetWidth;
    canvas.height = Math.round(videoHeight * scale);

    // 优化图像绘制，减少内存使用和提升性能
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';

    // 使用更高效的绘制方法
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    captureSizeRef.current = { width: canvas.width, height: canvas.height };

    const blob = await new Promise<Blob | null>((resolve) => {
      try {
        canvas.toBlob((b) => resolve(b), 'image/jpeg', quality);
      } catch {
        resolve(null);
      }
    });
    if (!blob || blob.size < 200) {
      console.warn('[CameraMonitor] 图像数据过小，可能绘制失败');
      return null;
    }
    return blob;
  };

  const drawDetectionOverlay = (faces: DetectedFace[]) => {
    const canvas = overlayCanvasRef.current;
    const video = videoRef.current;
    if (!canvas || !video || !video.videoWidth) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // Same stabilization as local detection to avoid "shaking" when clientWidth/clientHeight fluctuates.
    const rect = (monitorContainerRef.current || video).getBoundingClientRect();
    const cssW = Math.max(1, Math.round(rect.width || video.clientWidth || video.videoWidth || 640));
    const cssH = Math.max(1, Math.round(rect.height || video.clientHeight || video.videoHeight || 480));
    const dpr = Math.max(1, Math.min(2, Math.round((window.devicePixelRatio || 1) * 100) / 100));
    const prev = overlaySizeRef.current;
    if (prev.cssW !== cssW || prev.cssH !== cssH || prev.dpr !== dpr) {
      overlaySizeRef.current = { cssW, cssH, dpr };
      canvas.width = Math.floor(cssW * dpr);
      canvas.height = Math.floor(cssH * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    } else {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    ctx.clearRect(0, 0, cssW, cssH);

    const captureSize = captureSizeRef.current;
    const scaleX = cssW / captureSize.width;
    const scaleY = cssH / captureSize.height;

    faces.forEach((face) => {
      const fx = face.position.x * scaleX;
      const fy = face.position.y * scaleY;
      const fw = Math.max(face.position.width * scaleX, 60);
      const fh = Math.max(face.position.height * scaleY, 60);

      let personXRaw: number, personYRaw: number, personW: number, personH: number;

      if (face.personBbox && face.personBbox.length >= 4) {
        personXRaw = face.personBbox[0] * scaleX;
        personYRaw = face.personBbox[1] * scaleY;
        personW = Math.max(face.personBbox[2] * scaleX, 60);
        personH = Math.max(face.personBbox[3] * scaleY, 80);
      } else {
        personW = Math.min(canvas.width * 0.7, fw * 2.2);
        personH = Math.min(canvas.height * 0.95, fh * 3.4);
        personXRaw = fx + fw / 2 - personW / 2;
        personYRaw = fy - fh * 0.35;
      }

      // Video is mirrored by CSS; mirror drawing coordinates manually so text stays readable.
      const x = cssW - (personXRaw + personW);
      const y = personYRaw;
      const w = personW;
      const h = personH;
      const clampedX = Math.max(0, Math.min(x, cssW - w));
      const clampedY = Math.max(0, Math.min(y, cssH - h));

      let color = '#faad14';
      if (face.attentionLevel === 'high') {
        color = '#00e676';
      } else if (face.attentionLevel === 'low') {
        color = '#ff5252';
      }

      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.setLineDash([]);
      ctx.strokeRect(clampedX, clampedY, w, h);

      const statusText = getAttentionText(face.attentionLevel);
      const confText = `${(face.confidence * 100).toFixed(0)}%`;
      const nameText = face.name || '未知';

      const topLabel = `${nameText} ${statusText}`;
      const behaviorHint = face.handRaised ? '举手' : (face.writingActive ? '写字' : (face.sleepingOnDesk ? '疑似趴桌' : ''));
      ctx.font = 'bold 13px -apple-system, "SF Pro", "Segoe UI", sans-serif';
      const topWidth = ctx.measureText(topLabel).width + 10;
      ctx.fillStyle = color;
      ctx.fillRect(clampedX, clampedY - 22, Math.max(topWidth, w * 0.5), 22);
      ctx.fillStyle = '#fff';
      ctx.fillText(topLabel, clampedX + 5, clampedY - 6);

      if (behaviorHint) {
        ctx.font = 'bold 11px -apple-system, "SF Pro", "Segoe UI", sans-serif';
        const bWidth = ctx.measureText(behaviorHint).width + 10;
        ctx.fillStyle = 'rgba(0,0,0,0.72)';
        ctx.fillRect(clampedX, clampedY + 4, bWidth, 16);
        ctx.fillStyle = '#7CFCB2';
        ctx.fillText(behaviorHint, clampedX + 5, clampedY + 16);
      }

      const poseBits: string[] = [];
      if (face.pitchDeg != null && !Number.isNaN(face.pitchDeg)) poseBits.push(`P${face.pitchDeg.toFixed(0)}°`);
      if (face.yawDeg != null && !Number.isNaN(face.yawDeg)) poseBits.push(`Y${face.yawDeg.toFixed(0)}°`);
      if (face.personTrackId != null) poseBits.push(`T${face.personTrackId}`);
      if (poseBits.length > 0) {
        const poseLine = poseBits.join(' ');
        ctx.font = 'bold 10px -apple-system, "SF Pro", "Segoe UI", sans-serif';
        const pw = ctx.measureText(poseLine).width + 8;
        ctx.fillStyle = 'rgba(25,45,85,0.78)';
        ctx.fillRect(clampedX, clampedY + h - 34, pw, 15);
        ctx.fillStyle = '#e3f2fd';
        ctx.fillText(poseLine, clampedX + 4, clampedY + h - 22);
      }

      ctx.font = 'bold 11px -apple-system, "SF Pro", "Segoe UI", sans-serif';
      const confWidth = ctx.measureText(confText).width + 8;
      ctx.fillStyle = 'rgba(0,0,0,0.65)';
      ctx.fillRect(clampedX + w - confWidth - 4, clampedY + h - 16, confWidth, 16);
      ctx.fillStyle = color;
      ctx.fillText(confText, clampedX + w - confWidth, clampedY + h - 4);
    });
  };

  const recordDetectionAttempt = (
    faceCount: number,
    isError = false,
    opts?: { held?: boolean; occluded?: boolean }
  ) => {
    const validHit = faceCount > 0 && !opts?.held && !opts?.occluded;
    setDetectionStats((prev) => ({
      total: prev.total + 1,
      success: prev.success + (validHit ? 1 : 0),
      failed: prev.failed + (isError ? 1 : 0),
    }));
  };

  const frameQualityWarningText = (reason?: string) => {
    switch (reason) {
      case 'camera_occluded':
        return '摄像头可能被遮挡（如手挡住镜头）';
      case 'too_dark':
        return '画面过暗，请检查摄像头';
      case 'too_bright':
        return '画面过亮或强光直射';
      case 'out_of_focus':
        return '画面失焦或过于模糊';
      case 'uniform_scene':
        return '画面几乎无变化，无法分析';
      default:
        return '当前画面无法用于识别，请移开遮挡物';
    }
  };

  const sendFrameToBackend = async () => {
    // Avoid stale-closure bug: `isMonitoring` state inside interval callback
    // can be outdated. Interval is cleared in `stopMonitoring`, so we only
    // need to guard against concurrent requests via `detecting`.
    const now = Date.now();
    lastTickAtRef.current = now;
    if (!isMonitoringRef.current || detecting || !isCameraReadyRef.current) {
      // #region agent log
      if (isMonitoringRef.current && !isCameraReadyRef.current && !cameraSkipLoggedRef.current) {
        cameraSkipLoggedRef.current = true;
        debugLog('H5', 'CameraMonitor:sendFrame:skip', 'monitoring but camera not ready', {
          trackLive: streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live') ?? false,
          videoWidth: videoRef.current?.videoWidth ?? 0,
        });
      }
      // #endregion
      return;
    }
    if (requestInFlightRef.current) {
      // 上一帧仍在推理：不再排队/中止，避免后端堆积（中止 fetch 不会取消服务端 YOLO）
      return;
    }
    const sessionAtStart = monitorSessionRef.current;

    if (useLocalDetection) {
      const localFaces = performLocalDetection();
      if (!isMonitoringRef.current || sessionAtStart !== monitorSessionRef.current) return;
      recordDetectionAttempt(localFaces.length);
      if (localFaces.length > 0) {
        setDetectedFaces(localFaces);
        updateAttentionChart(localFaces);
      } else {
        setDetectedFaces([]);
      }
      frameCountRef.current++;
      return;
    }

    const imageBlob = await captureFrame();
    if (!imageBlob) {
      console.warn('[CameraMonitor] 无法捕获帧');
      return;
    }

    setDetecting(true);
    requestInFlightRef.current = true;
    requestStartedAtRef.current = now;
    setLastError('');
    frameCountRef.current++;
    let controller: AbortController | null = null;

    try {
      console.log('[CameraMonitor] 发送检测请求到后端...');
      controller = new AbortController();
      requestAbortRef.current = controller;
      const form = new FormData();
      form.append('image', imageBlob, 'frame.jpg');
      if (selectedClassId) form.append('classroomId', selectedClassId);
      form.append('monitorSessionId', String(monitorSessionRef.current));
      form.append('persist', String(!!(autoRecord && selectedClassId)));
      if (attentionSessionIdRef.current) form.append('sessionId', attentionSessionIdRef.current);

      const result: MonitoringResult = await api.post(
        '/face/monitoring/analyze',
        form,
        { timeoutMs: 45000, signal: controller.signal as any }
      );
      if ((result as any).serverBusy) {
        recordDetectionAttempt(0);
        return;
      }
      const heldFromPrevious = !!(result as any).heldFromPrevious;
      const cameraOccluded = !!(result as any).cameraOccluded;
      // 如果监控已停止或会话已切换，丢弃旧响应，避免“关摄像头后还有结果”
      if (!isMonitoringRef.current || sessionAtStart !== monitorSessionRef.current) {
        return;
      }

      const faceCount = result.totalFaces ?? result.faces?.length ?? 0;
      console.log('[CameraMonitor] 后端返回结果:', faceCount, '张人脸');
      recordDetectionAttempt(faceCount, false, { held: heldFromPrevious, occluded: cameraOccluded });
      const ps = (result as any).persistStats;
      if (autoRecord && ps) {
        setLastPersistStats({
          behaviorRows: Number(ps.behaviorRows || 0),
          attentionRows: Number(ps.attentionRows || 0),
          skippedThrottle: Number(ps.skippedThrottle || 0),
          errors: Array.isArray(ps.errors) ? ps.errors : [],
        });
      }
      processDetectionResult(result);
      setLastError('');
      statusStreakRef.current.ok += 1;
      statusStreakRef.current.fail = 0;
      const now = Date.now();
      if (
        statusStreakRef.current.ok >= 3 &&
        backendStatus !== 'online' &&
        now - lastStatusChangeRef.current > 1200
      ) {
        setBackendStatus('online');
        setUseLocalDetection(false);
        lastStatusChangeRef.current = now;
      }
    } catch (err: any) {
      const errMsg = formatRequestError(err);
      if (err?.name === 'AbortError' || /abort/i.test(errMsg)) {
        return;
      }
      if (/ERR_NETWORK_CHANGED|network changed/i.test(errMsg)) {
        // Browser network stack switched interface briefly; keep monitoring without noisy errors.
        console.warn('[CameraMonitor] transient network changed:', errMsg);
        return;
      }
      console.error('[CameraMonitor] Detection request failed:', err);
      setLastError(errMsg.includes('fetch') ? '网络连接失败' : errMsg);
      recordDetectionAttempt(0, true);
      statusStreakRef.current.fail += 1;
      statusStreakRef.current.ok = 0;
      const now = Date.now();
      
      if (err?.code === 401 || (err?.code === 403 && /csrf/i.test(errMsg))) {
        setLastError('登录已过期或CSRF失效');
        message.error('登录已过期，请重新登录');
        setIsMonitoring(false);
        stopCamera();
      } else if (
        (errMsg.includes('Failed to fetch') || errMsg.includes('NetworkError') || errMsg.includes('Network request failed')) &&
        statusStreakRef.current.fail >= 6 &&
        now - lastStatusChangeRef.current > 1200
      ) {
        console.warn('[CameraMonitor] 网络连接失败，切换到本地检测模式');
        setUseLocalDetection(true);
        setBackendStatus('offline');
        lastStatusChangeRef.current = now;
        message.error('无法连接后端服务，已切换离线检测：仅框选目标与专注度，不进行姓名识别');
      } else if (now - lastAnalyzeErrorToastRef.current > 4000) {
        lastAnalyzeErrorToastRef.current = now;
        message.error(`检测请求失败: ${errMsg}`);
      }
    } finally {
      if ((controller && requestAbortRef.current === controller) || requestAbortRef.current?.signal.aborted) {
        requestAbortRef.current = null;
      }
      requestInFlightRef.current = false;
      requestStartedAtRef.current = null;
      pendingSendRef.current = false;
      setDetecting(false);
    }
  };

  const updateAttentionChart = (faces: DetectedFace[]) => {
    setAttentionData((prev) => {
      const newData = [...prev.slice(-11)];
      const now = new Date();
      const avgScore = faces.length > 0 
        ? faces.reduce((sum, f) => sum + f.attentionScore, 0) / faces.length 
        : 0;
      newData.push({
        time: `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}:${String(now.getSeconds()).padStart(2, '0')}`,
        attention: Math.round(avgScore),
        faces: faces.length,
      });
      return newData;
    });
  };

  const processDetectionResult = (result: MonitoringResult) => {
    console.log('[CameraMonitor] 处理检测结果:', result.totalFaces, '张人脸');

    if (result.cameraOccluded) {
      const reason = result.frameQuality?.reason;
      setCameraFrameWarning(frameQualityWarningText(reason));
      setDetectedFaces([]);
      drawDetectionOverlay([]);
      updateAttentionChart([]);
      return;
    }
    setCameraFrameWarning('');

    if (result.heldFromPrevious) {
      // 仅短暂补帧，不刷新趋势/统计，避免遮挡后仍显示高专注
      if (detectedFaces.length > 0) {
        drawDetectionOverlay(detectedFaces);
      }
      return;
    }
    
    const mappedFacesRaw: DetectedFace[] = result.faces.map((face, index) => ({
      id: `face-${index}`,
      studentId: face.matched_student?.id || '',
      name: face.matched_student?.name || `未知-${index + 1}`,
      attentionScore: face.attention_score,
      attentionLevel: (face.attention_level as 'high' | 'medium' | 'low') || 'medium',
      confidence: face.confidence,
      position: {
        x: face.bbox[0],
        y: face.bbox[1],
        width: face.bbox[2],
        height: face.bbox[3],
      },
      expressionType: face.expression_type || 'eyes_open',
      postureType: face.posture_type || 'sitting_upright',
      stateType: face.state_type || 'looking_forward',
      eyeStatus: face.eye_status || 'open',
      behaviorTag: face.behavior?.concentrationTag || 'medium',
      headDownDurationSec: face.behavior?.headDownDurationSec || 0,
      writingActive: !!face.behavior?.writingActive,
      handRaised: !!face.behavior?.handRaised,
      sleepingOnDesk: !!face.behavior?.sleepingOnDesk,
      reidMatched: face.identity_match_source === 'reid',
      identityMatchSource: face.identity_match_source ?? 'none',
      pitchDeg: face.pitch_deg ?? null,
      yawDeg: face.yaw_deg ?? null,
      rollDeg: face.roll_deg ?? null,
      personTrackId: face.person_track_id ?? null,
      personBbox: face.person_bbox ?? null,
      unknownReasons: Array.isArray(face.identity_quality?.reject_reasons) ? face.identity_quality?.reject_reasons : [],
      behaviorCls: face.behavior_cls ?? null,
      behaviorClsConf: face.behavior_cls_conf ?? null,
      attentionSource: face.attention_source ?? 'heuristic',
      headOrientation: face.head_orientation || '抬头/正视',
      primaryReason: face.primary_reason || face.score_breakdown?.primary_reason,
      writingConfirmed: !!face.writing_confirmed,
      behaviorDetections: (face.behavior_detections || []).map((d) => ({
        class: d.class,
        confidence: d.confidence,
      })),
    }));
    const mappedFaces = mergeDuplicateFaces(mappedFacesRaw);

    if (mappedFaces.length === 0 && detectedFaces.length > 0) {
      if (Date.now() - lastNonemptyFacesAtRef.current < 1200) {
        drawDetectionOverlay(detectedFaces);
        return;
      }
    }
    if (mappedFaces.length > 0) {
      lastNonemptyFacesAtRef.current = Date.now();
    }

    setDetectedFaces(mappedFaces);
    // Auto-tune detection interval from backend processing latency.
    // Keep it bounded to avoid oscillation and preserve smooth interaction.
    const latency = Number(result.processingTimeMs ?? 0);
    if (Number.isFinite(latency) && latency > 0) {
      const prev = latencyEmaRef.current || latency;
      const ema = prev * 0.78 + latency * 0.22;
      latencyEmaRef.current = ema;
      const now = Date.now();
      if (now - autoTuneTsRef.current > 1200) {
        const inBootstrap = now < monitorBootstrapUntilRef.current;
        const target = inBootstrap
          ? Math.max(
              FAST_MONITOR_INTERVAL_MS,
              Math.min(800, Math.round((ema * 0.75 + 120) / 50) * 50)
            )
          : Math.max(
              MIN_MONITOR_INTERVAL_MS,
              Math.min(MAX_MONITOR_INTERVAL_MS, Math.round((ema * 1.25 + 150) / 50) * 50)
            );
        if (Math.abs(target - detectionIntervalRef.current) >= 60) {
          autoTuneTsRef.current = now;
          detectionIntervalRef.current = target;
          setDetectionInterval(target);
        }
      }
    }
    drawDetectionOverlay(mappedFaces);
    updateAttentionChart(mappedFaces);
  };

  const initializeFPS = () => {
    frameCountRef.current = 0;
    lastTickAtRef.current = performance.now();
    fpsEmaRef.current = 0;
    console.log('[CameraMonitor] FPS初始化 - 帧数:', frameCountRef.current,
      '时间戳:', lastTickAtRef.current, 'EMA:', fpsEmaRef.current);

    // 清除之前的定时器
    if (fpsTimerRef.current) {
      clearTimeout(fpsTimerRef.current);
    }

    // 设置新的定时器，每500ms更新一次FPS
    fpsTimerRef.current = window.setTimeout(() => {
      if (isMonitoringRef.current) {
        requestAnimationFrame(updateFPS);
      }
    }, 500);
  };

  const startMonitoring = async () => {
    // #region agent log
    debugLog('H4', 'CameraMonitor:startMonitoring', 'user started monitoring', {
      selectedClassId: selectedClassId || null,
      classCount: classes.length,
    });
    // #endregion
    if (!selectedClassId && classes.length > 0) {
      const fallbackClassId = classes[0].id;
      setSelectedClassId(fallbackClassId);
      localStorage.setItem(ACTIVE_MONITOR_CLASSROOM_KEY, fallbackClassId);
      message.info('已自动选择班级并开始监控');
    }

    setDetectionStats({ total: 0, success: 0, failed: 0 });
    setLastError('');
    cameraSkipLoggedRef.current = false;
    setIsStartingCamera(true);

    const ok = await startCamera();
    setIsStartingCamera(false);
    // #region agent log
    debugLog('H4', 'CameraMonitor:startMonitoring:afterCamera', 'startCamera finished', { ok });
    // #endregion
    if (!ok) return;

    isMonitoringRef.current = true;
    setIsMonitoring(true);

    const prevSid = attentionSessionIdRef.current;
    attentionSessionIdRef.current = null;
    if (prevSid) {
      stopAttentionSession(prevSid).catch(() => {});
    }
    monitorSessionRef.current += 1;
    monitorBootstrapUntilRef.current = Date.now() + MONITOR_BOOTSTRAP_MS;
    detectionIntervalRef.current = FAST_MONITOR_INTERVAL_MS;
    setDetectionInterval(FAST_MONITOR_INTERVAL_MS);
    message.success('实时监控已启动');

    window.setTimeout(() => {
      // #region agent log
      debugLog('H6', 'CameraMonitor:health3s', 'post-start health', {
        monitoring: isMonitoringRef.current,
        cameraReady: isCameraReadyRef.current,
        trackLive: streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live') ?? false,
        videoWidth: videoRef.current?.videoWidth ?? 0,
        hasSrcObject: Boolean(videoRef.current?.srcObject),
      });
      // #endregion
    }, 3000);

    void checkBackendHealth();

    initializeFPS();
    window.setTimeout(() => {
      if (isMonitoringRef.current && isCameraReadyRef.current) {
        void sendFrameToBackend();
      }
    }, 120);
  };

  const handleRefresh = async () => {
    if (!isMonitoring) return;
    if (cameraRestartTimerRef.current) {
      window.clearTimeout(cameraRestartTimerRef.current);
      cameraRestartTimerRef.current = null;
    }
    message.loading({ content: '正在重启摄像头...', key: 'refresh' });
    setIsStartingCamera(true);
    stopCamera();
    await new Promise((resolve) => setTimeout(resolve, 500));
    const ok = await startCamera();
    setIsStartingCamera(false);
    message.destroy('refresh');
    if (ok) {
      message.success('摄像头已刷新');
      setLastError('');
    }
  };

  const toggleFullscreen = async () => {
    try {
      if (!document.fullscreenElement) {
        await monitorContainerRef.current?.requestFullscreen();
      } else if (document.fullscreenElement === monitorContainerRef.current) {
        await document.exitFullscreen();
      }
    } catch (err) {
      console.warn('[CameraMonitor] fullscreen toggle failed:', err);
    }
  };

  useEffect(() => {
    if (!isMonitoring) return;
    const container = monitorContainerRef.current;
    if (!container || typeof IntersectionObserver === 'undefined') return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.some((entry) => entry.isIntersecting);
        if (!visible || !isMonitoringRef.current) return;
        const video = videoRef.current;
        const trackLive = streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live');
        if (trackLive) {
          if (video && video.videoWidth > 0 && !isCameraReadyRef.current) {
            isCameraReadyRef.current = true;
            setIsCameraReady(true);
            setLastError('');
          }
          return;
        }
        if (!isCameraReadyRef.current && !isStartingCamera && !cameraStartInFlightRef.current) {
          scheduleCameraRestartRef.current('intersection-visible');
        }
      },
      { threshold: 0.2 }
    );
    observer.observe(container);
    return () => observer.disconnect();
  }, [isMonitoring, isStartingCamera]);

  const stopMonitoring = () => {
    try {
      monitorSessionRef.current += 1;
      const sid = attentionSessionIdRef.current;
      attentionSessionIdRef.current = null;
      if (sid) {
        stopAttentionSession(sid).catch((e) => {
          if (e?.aborted || e?.code === 499) return;
          console.warn('[CameraMonitor] stopAttentionSession error:', e);
        });
      }
      isMonitoringRef.current = false;
      setIsMonitoring(false);
      setIsStartingCamera(false);
      setDetectedFaces([]);
      setDetectionStats({ total: 0, success: 0, failed: 0 });
      setDetecting(false);
      requestInFlightRef.current = false;
      pendingSendRef.current = false;
      setLastError('');
      if (requestAbortRef.current) {
        try {
          requestAbortRef.current.abort();
        } catch (e: any) {
          // 忽略 AbortError，这是预期的行为
          if (e?.name !== 'AbortError' && !e?.message?.includes('abort')) {
            console.warn('[CameraMonitor] abort error in stopMonitoring:', e);
          }
        }
        requestAbortRef.current = null;
      }

      if (fpsTimerRef.current) {
        cancelAnimationFrame(fpsTimerRef.current);
        fpsTimerRef.current = null;
      }
      frameCountRef.current = 0;
      lastTickAtRef.current = 0;
      fpsEmaRef.current = 0;
      setFps(0);

      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }

      stopCamera();

      const overlay = overlayCanvasRef.current;
      if (overlay) {
        const ctx = overlay.getContext('2d');
        if (ctx) ctx.clearRect(0, 0, overlay.width, overlay.height);
      }

      message.info('监控已停止');
    } catch (err) {
      console.warn('[CameraMonitor] stopMonitoring error:', err);
      setIsMonitoring(false);
      stopCamera();
    }
  };

  const updateFPS = () => {
    if (!isMonitoringRef.current) return;

    const now = performance.now();
    const elapsed = now - (lastTickAtRef.current || now);

    // 仅在时间间隔合理时计算FPS（至少100ms）
    if (elapsed > 100) {
      const instantFPS = elapsed > 0 ? (frameCountRef.current / (elapsed / 1000)) : 0;

      // 使用EMA（指数移动平均）平滑FPS值，减少波动
      fpsEmaRef.current = fpsEmaRef.current === 0
        ? instantFPS
        : (fpsEmaRef.current * 0.7 + instantFPS * 0.3);

      // 确保FPS值在合理范围内
      const smoothedFPS = Math.round(fpsEmaRef.current);
      setFps(smoothedFPS);
    }

    // 重置帧计数器
    frameCountRef.current = 0;
    lastTickAtRef.current = now;

    // 设置下一个定时器
    fpsTimerRef.current = window.setTimeout(() => {
      if (isMonitoringRef.current) {
        requestAnimationFrame(updateFPS);
      }
    }, 500);
  };

  const stats = {
    totalFaces: detectedFaces.length,
    highAttention: detectedFaces.filter((f) => f.attentionLevel === 'high').length,
    mediumAttention: detectedFaces.filter((f) => f.attentionLevel === 'medium').length,
    lowAttention: detectedFaces.filter((f) => f.attentionLevel === 'low').length,
    avgAttention: detectedFaces.length
      ? (
        detectedFaces.reduce((sum, f) => sum + f.attentionScore, 0) / detectedFaces.length
      ).toFixed(1)
      : '0',
  };

  const getAttentionColor = (level: string) => {
    switch (level) {
    case 'high': return '#52c41a';
    case 'medium': return '#faad14';
    case 'low': return '#f5222d';
    default: return '#999';
    }
  };

  const getAttentionText = (level: string) => {
    switch (level) {
    case 'high': return '高专注';
    case 'medium': return '中专注';
    case 'low': return '低专注';
    default: return '未知';
    }
  };

  const getEyeStatusText = (type: string) => {
    const map: Record<string, string> = {
      eyes_open: '睁眼',
      eyes_closed: '闭眼',
      eyes_partial: '部分闭眼',
      open: '睁眼',
      both_closed: '闭眼',
      single_closed: '部分闭眼',
      eyes_closed_both: '闭眼',
      eyes_closed_single: '部分闭眼',
      looking: '睁眼',
      sleepy: '闭眼',
      neutral: '睁眼',
    };
    return map[type] || type;
  };

  const getPostureText = (type: string) => {
    const map: Record<string, string> = {
      sitting_upright: '坐姿端正', leaning_forward: '前倾',
      leaning_back: '后仰', lying_on_desk: '趴桌',
      turning_head: '转头',
      slouching: '低头',
    };
    return map[type] || type;
  };

  const getUnknownReasonText = (reason: string) => {
    const map: Record<string, string> = {
      template_missing: '无可用模板',
      low_blur: '清晰度不足',
      small_face: '人脸太小',
      distance_too_far: '人脸相似度不足',
      margin_too_small: '区分度不足(可重录人脸或调低阈值)',
      feature_version_mismatch: '人脸库与当前模型不一致，请重新录入',
      low_confidence: '匹配置信度偏低',
      reid_conflict: '跨帧身份冲突',
      unknown: '原因未归类',
    };
    return map[reason] || reason;
  };

  const getStateText = (type: string) => {
    const map: Record<string, string> = {
      looking_forward: '抬头/正视',
      head_up: '抬头',
      looking_left: '左转头',
      looking_right: '右转头',
      head_down: '低头',
      eyes_closed_both: '双眼闭合',
      eyes_closed_single: '单眼闭合',
    };
    return map[type] || type;
  };

  const glassCardStyle: CSSProperties = {
    borderRadius: 16,
    border: '1px solid rgba(255,255,255,0.24)',
    background: 'linear-gradient(135deg, rgba(255,255,255,0.22), rgba(255,255,255,0.08))',
    backdropFilter: 'blur(12px)',
    boxShadow: '0 10px 34px rgba(13, 37, 80, 0.18)',
  };

  const glassBodyStyle: CSSProperties = {
    background: 'transparent',
  };

  const primaryButtonStyle: CSSProperties = {
    border: 'none',
    color: '#fff',
    background: 'linear-gradient(135deg, #3f8cff, #7a5cff)',
    boxShadow: '0 8px 18px rgba(63,140,255,0.35)',
  };

  const dangerButtonStyle: CSSProperties = {
    border: 'none',
    color: '#fff',
    background: 'linear-gradient(135deg, #ff4d6d, #ff7a45)',
    boxShadow: '0 8px 18px rgba(255,77,109,0.32)',
  };

  const neutralButtonStyle: CSSProperties = {
    border: '1px solid rgba(255,255,255,0.35)',
    color: '#1f2a44',
    background: 'linear-gradient(135deg, rgba(255,255,255,0.9), rgba(235,242,255,0.82))',
    boxShadow: '0 6px 14px rgba(31,42,68,0.12)',
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        padding: 20,
        background:
          'radial-gradient(circle at 8% 12%, rgba(93,168,255,0.42), transparent 30%), radial-gradient(circle at 88% 20%, rgba(150,115,255,0.36), transparent 34%), radial-gradient(circle at 22% 85%, rgba(87,229,191,0.28), transparent 36%), linear-gradient(135deg, #eef5ff 0%, #f6f3ff 45%, #ecfff8 100%)',
      }}
    >
      <Card style={{ marginBottom: 24, ...glassCardStyle }} styles={{ body: glassBodyStyle }}>
        <Row align="middle" justify="space-between">
          <Col>
            <Space size={16} wrap>
              <Select
                placeholder="选择班级（可选）"
                style={{ width: 200 }}
                value={selectedClassId}
                onChange={setSelectedClassId}
                allowClear
                options={classes.map((c) => ({ value: c.id, label: c.name }))}
              />
              {!isMonitoring ? (
                <Button type="primary" icon={<PlayCircleOutlined />} onClick={startMonitoring} style={primaryButtonStyle}>
                  开始监控
                </Button>
              ) : (
                <Button type="primary" danger icon={<PauseCircleOutlined />} onClick={stopMonitoring} style={dangerButtonStyle}>
                  停止监控
                </Button>
              )}
              <Button icon={<SettingOutlined />} onClick={() => setShowSettings(true)} style={neutralButtonStyle}>
                设置
              </Button>
            </Space>
          </Col>
          <Col>
            <Space size={12} wrap>
              {isMonitoring && (
                <>
                  <Badge 
                    status={backendStatus === 'online' ? 'success' : backendStatus === 'offline' ? 'error' : 'processing'} 
                    text={backendStatus === 'online' ? '后端在线(可识别姓名)' : backendStatus === 'offline' ? '离线检测(不识别姓名)' : '检查中'}
                  />
                  {useLocalDetection && (
                    <Tag color="orange" icon={<WarningOutlined />}>离线检测(仅框选)</Tag>
                  )}
                  <Tag color="blue">{fps} FPS</Tag>
                  {fps > 0 && (
                    <Tag color={fps >= 15 ? 'green' : fps >= 10 ? 'orange' : 'red'}>
                      {fps >= 15 ? '流畅' : fps >= 10 ? '正常' : '卡顿'}
                    </Tag>
                  )}
                  {detecting && <Tag icon={<ScanOutlined />} color="cyan">检测中...</Tag>}
                </>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      <Row gutter={16}>
        <Col span={16}>
          <Card
            style={glassCardStyle}
            styles={{ body: glassBodyStyle }}
            title={
              <Space>
                <VideoCameraOutlined />
                <span>实时摄像头画面</span>
                {isMonitoring && <Tag color="red" icon={<ScanOutlined />}>AI 检测中</Tag>}
              </Space>
            }
          >
            <div
              ref={monitorContainerRef}
              style={{
                position: 'relative',
                width: '100%',
                height: isFullscreen ? '100vh' : 500,
                backgroundColor: '#000',
                borderRadius: isFullscreen ? 0 : 8,
                overflow: 'hidden',
              }}
            >
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                style={{
                  width: '100%',
                  height: '100%',
                  objectFit: 'cover',
                  transform: 'scaleX(-1)',
                }}
              />

              {!isMonitoring && !isStartingCamera && !isCameraReady && (
                <div
                  style={{
                    position: 'absolute',
                    top: 0,
                    left: 0,
                    width: '100%',
                    height: '100%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    backgroundColor: '#1a1a2e',
                    flexDirection: 'column',
                    gap: 12,
                  }}
                >
                  <CameraOutlined style={{ fontSize: 64, color: '#4a4a6a' }} />
                  <Text style={{ color: '#888', fontSize: 15 }}>点击「开始监控」启动摄像头</Text>
                  <Text type="secondary" style={{ fontSize: 13 }}>支持实时人脸检测与专注度分析</Text>
                </div>
              )}

              {isStartingCamera && (
                <div
                  style={{
                    position: 'absolute',
                    top: 0,
                    left: 0,
                    width: '100%',
                    height: '100%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    backgroundColor: 'rgba(26,26,46,0.88)',
                    flexDirection: 'column',
                    gap: 12,
                    zIndex: 5,
                  }}
                >
                  <Spin size="large" />
                  <Text style={{ color: '#aaa', fontSize: 15 }}>正在启动摄像头...</Text>
                  <Text type="secondary" style={{ fontSize: 13, color: '#888' }}>
                    请在浏览器弹窗中允许摄像头权限
                  </Text>
                </div>
              )}

              {isMonitoring && !isCameraReady && !isStartingCamera && (
                <div
                  style={{
                    position: 'absolute',
                    top: 0,
                    left: 0,
                    width: '100%',
                    height: '100%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    backgroundColor: 'rgba(26,26,46,0.92)',
                    flexDirection: 'column',
                    gap: 12,
                    zIndex: 5,
                  }}
                >
                  <VideoCameraOutlined style={{ fontSize: 64, color: '#ff7875' }} />
                  <Text style={{ color: '#ffccc7', fontSize: 15 }}>摄像头未就绪</Text>
                  <Text type="secondary" style={{ fontSize: 13, color: '#aaa' }}>
                    请检查设备连接与浏览器权限，或点击下方按钮重新连接
                  </Text>
                  <Button type="primary" icon={<ReloadOutlined />} onClick={handleRefresh}>
                    重新连接摄像头
                  </Button>
                </div>
              )}

              <canvas ref={overlayCanvasRef} style={{
                position: 'absolute',
                top: 0,
                left: 0,
                width: '100%',
                height: '100%',
                pointerEvents: 'none',
              }} />

              {detecting && (
                <div style={{
                  position: 'absolute',
                  top: 10,
                  right: 10,
                  background: 'rgba(0,0,0,0.7)',
                  padding: '6px 14px',
                  borderRadius: 20,
                  color: '#00e5ff',
                  fontSize: 13,
                  fontWeight: 600,
                }}>
                  <Spin size="small" style={{ marginRight: 8 }} />
                  AI 分析中...
                </div>
              )}

              {cameraFrameWarning && isMonitoring && (
                <div style={{
                  position: 'absolute',
                  bottom: 10,
                  left: '50%',
                  transform: 'translateX(-50%)',
                  background: 'rgba(250,140,22,0.92)',
                  padding: '8px 20px',
                  borderRadius: 20,
                  color: '#fff',
                  fontSize: 13,
                  fontWeight: 500,
                  maxWidth: '85%',
                  textAlign: 'center',
                  zIndex: 12,
                }}>
                  ⚠️ {cameraFrameWarning}
                </div>
              )}

              {lastError && !detecting && !cameraFrameWarning && (
                <div style={{
                  position: 'absolute',
                  bottom: 10,
                  left: '50%',
                  transform: 'translateX(-50%)',
                  background: 'rgba(255,77,79,0.9)',
                  padding: '8px 20px',
                  borderRadius: 20,
                  color: '#fff',
                  fontSize: 13,
                  fontWeight: 500,
                  maxWidth: '80%',
                  textAlign: 'center',
                }}>
                  ⚠️ {lastError}
                </div>
              )}

              {isMonitoring && useLocalDetection && (
                <div style={{
                  position: 'absolute',
                  top: 10,
                  left: 10,
                  background: 'rgba(255,152,0,0.85)',
                  padding: '6px 14px',
                  borderRadius: 20,
                  color: '#fff',
                  fontSize: 12,
                  fontWeight: 600,
                }}>
                  📷 离线检测模式：仅框选目标与基础专注度，不支持姓名识别
                </div>
              )}

              <canvas ref={canvasRef} style={{ display: 'none' }} />

              {isMonitoring && (
                <div
                  style={{
                    position: 'absolute',
                    right: 12,
                    bottom: 12,
                    display: 'flex',
                    gap: 8,
                    zIndex: 10,
                  }}
                >
                  <Tooltip title="刷新摄像头">
                    <Button
                      icon={<ReloadOutlined />}
                      size="small"
                      shape="circle"
                      onClick={handleRefresh}
                      style={{ background: 'linear-gradient(135deg, rgba(35,47,76,0.85), rgba(63,140,255,0.85))', borderColor: 'rgba(255,255,255,0.35)', color: '#fff' }}
                    />
                  </Tooltip>
                  <Tooltip title={isFullscreen ? '退出全屏' : '全屏'}>
                    <Button
                      icon={isFullscreen ? <FullscreenOutlined /> : <FullscreenOutlined />}
                      size="small"
                      shape="circle"
                      onClick={toggleFullscreen}
                      style={{ background: 'linear-gradient(135deg, rgba(35,47,76,0.85), rgba(122,92,255,0.85))', borderColor: 'rgba(255,255,255,0.35)', color: '#fff' }}
                    />
                  </Tooltip>
                </div>
              )}
            </div>

            {isMonitoring && (
              <div style={{ marginTop: 16 }}>
                <Row gutter={16}>
                  <Col span={6}>
                    <Card size="small" style={glassCardStyle} styles={{ body: glassBodyStyle }}>
                      <Statistic title="检测人数" value={stats.totalFaces} prefix={<TeamOutlined />} />
                    </Card>
                  </Col>
                  <Col span={6}>
                    <Card size="small" style={glassCardStyle} styles={{ body: glassBodyStyle }}>
                      <Statistic
                        title="高专注"
                        value={stats.highAttention}
                        valueStyle={{ color: '#52c41a' }}
                        prefix={<CheckCircleOutlined />}
                      />
                    </Card>
                  </Col>
                  <Col span={6}>
                    <Card size="small" style={glassCardStyle} styles={{ body: glassBodyStyle }}>
                      <Statistic
                        title="中专注"
                        value={stats.mediumAttention}
                        valueStyle={{ color: '#faad14' }}
                        prefix={<EyeOutlined />}
                      />
                    </Card>
                  </Col>
                  <Col span={6}>
                    <Card size="small" style={glassCardStyle} styles={{ body: glassBodyStyle }}>
                      <Statistic
                        title="低专注"
                        value={stats.lowAttention}
                        valueStyle={{ color: '#f5222d' }}
                        prefix={<WarningOutlined />}
                      />
                    </Card>
                  </Col>
                </Row>

                {detectionStats.total > 0 && (
                  <div style={{ marginTop: 12, padding: '8px 16px', background: '#f5f5f5', borderRadius: 6, fontSize: 13, color: '#666' }}>
                    <Space size={16}>
                      <span>📊 检测统计: 总计 <strong>{detectionStats.total}</strong> 次</span>
                      <span style={{ color: '#52c41a' }}>✅ 检出 <strong>{detectionStats.success}</strong></span>
                      {detectionStats.failed > 0 && (
                        <span style={{ color: '#f5222d' }}>❌ 失败 <strong>{detectionStats.failed}</strong></span>
                      )}
                      <span>检出率: <strong>{detectionStats.total > 0 ? ((detectionStats.success / detectionStats.total) * 100).toFixed(1) : '0.0'}%</strong></span>
                      {useLocalDetection && <Tag color="orange">本地模式</Tag>}
                    </Space>
                  </div>
                )}
              </div>
            )}
          </Card>
        </Col>

        <Col span={8}>
          <Card title="专注度趋势" size="small" style={{ marginBottom: 16, ...glassCardStyle }} styles={{ body: glassBodyStyle }}>
            <div style={{ height: 180 }}>
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={attentionData}>
                  <defs>
                    <linearGradient id="colorAttn" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#1890ff" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#1890ff" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" tick={{ fontSize: 9 }} interval={2} />
                  <YAxis domain={[0, 10]} tick={{ fontSize: 10 }} />
                  <RechartsTooltip />
                  <Area type="monotone" dataKey="attention" stroke="#1890ff" fillOpacity={1} fill="url(#colorAttn)" strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card
            title={`检测结果 (${stats.totalFaces})`}
            size="small"
            style={glassCardStyle}
            styles={{ body: { maxHeight: 360, overflowY: 'auto', padding: 8 } }}
          >
            {detectedFaces.length > 0 ? (
              <List
                size="small"
                dataSource={detectedFaces}
                renderItem={(face) => (
                  <List.Item style={{ padding: '8px 4px' }}>
                    <List.Item.Meta
                      avatar={
                        <Avatar
                          style={{ backgroundColor: getAttentionColor(face.attentionLevel), fontSize: 14 }}
                          size={36}
                        >
                          {face.name.charAt(0)}
                        </Avatar>
                      }
                      title={
                        <Space size={4}>
                          <span style={{ fontWeight: 600 }}>{face.name}</span>
                          <Tag color={getAttentionColor(face.attentionLevel)} style={{ margin: 0, fontSize: 11 }}>
                            {getAttentionText(face.attentionLevel)}
                          </Tag>
                        </Space>
                      }
                      description={
                        <Space direction="vertical" size={2} style={{ fontSize: 11 }}>
                          <Text type="secondary">
                            行为: {face.behaviorCls || '—'}
                            {face.behaviorClsConf != null ? ` (${(face.behaviorClsConf * 100).toFixed(0)}%)` : ''}
                            {' '}| 头部: {face.headOrientation || getStateText(face.stateType)}
                            {' '}| 眼部: {getEyeStatusText(face.eyeStatus || face.expressionType)}
                            {' '}| 姿态: {getPostureText(face.postureType)}
                          </Text>
                          <Text type="secondary">
                            置信度: {(face.confidence * 100).toFixed(0)}% | 分数: {face.attentionScore.toFixed(1)}
                            {face.primaryReason ? ` | 主因: ${face.primaryReason}` : ''}
                          </Text>
                          <Text type="secondary">
                            低头时长: {(face.headDownDurationSec || 0).toFixed(1)}s
                            | {face.writingConfirmed ? '写字确认' : face.writingActive ? '书写中' : '非书写'}
                            | 举手: {face.handRaised ? '是' : '否'}
                            {face.sleepingOnDesk ? ' | 疑似趴桌' : ''}
                          </Text>
                          {face.behaviorDetections && face.behaviorDetections.length > 0 && (
                            <Text type="secondary">
                              检测: {face.behaviorDetections.map((d) => `${d.class}(${(d.confidence * 100).toFixed(0)}%)`).join(', ')}
                            </Text>
                          )}
                          {!face.studentId && face.unknownReasons && face.unknownReasons.length > 0 && (
                            <Text type="secondary">未识别原因: {face.unknownReasons.map(getUnknownReasonText).join(' / ')}</Text>
                          )}
                        </Space>
                      }
                    />
                  </List.Item>
                )}
              />
            ) : isMonitoring ? (
              <div style={{ textAlign: 'center', padding: 32, color: '#aaa' }}>
                <ScanOutlined style={{ fontSize: 36, marginBottom: 8, opacity: 0.5 }} />
                <div>等待检测到人脸...</div>
              </div>
            ) : (
              <div style={{ textAlign: 'center', padding: 32, color: '#999' }}>
                <VideoCameraOutlined style={{ fontSize: 36, marginBottom: 8, opacity: 0.3 }} />
                <div>请先启动监控</div>
              </div>
            )}
          </Card>
        </Col>
      </Row>

      <Modal
        title="监控设置"
        open={showSettings}
        onCancel={() => setShowSettings(false)}
        styles={{
          content: {
            borderRadius: 16,
            border: '1px solid rgba(255,255,255,0.26)',
            background: 'linear-gradient(135deg, rgba(255,255,255,0.92), rgba(236,244,255,0.92))',
            backdropFilter: 'blur(10px)',
          },
        }}
        footer={[
          <Button key="close" onClick={() => setShowSettings(false)} style={neutralButtonStyle}>关闭</Button>,
        ]}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={20}>
          <div>
            <Text strong>检测间隔</Text>
            <Slider
              min={500}
              max={2000}
              step={50}
              value={detectionInterval}
              onChange={(v) => setDetectionInterval(v)}
              marks={{ 500: '快(0.5s)', 800: '正常(0.8s)', 1200: '稳(1.2s)', 2000: '省资源(2s)' }}
            />
            <Text type="secondary">当前: {(detectionInterval / 1000).toFixed(1)}秒/次</Text>
          </div>

          <div>
            <Text strong>自动记录</Text>
            <div style={{ marginTop: 8 }}>
              <Tooltip title="关闭时摄像头仍可识别，但「实时监控数据」页不会写入数据库">
                <Switch checked={autoRecord} onChange={setAutoRecord} checkedChildren="开" unCheckedChildren="关" />
              </Tooltip>
            </div>
            <Text type="secondary">
              开启后写入监控库；「实时监控数据」页按已录入学生展示近 30 分钟最新记录
            </Text>
            {autoRecord && lastPersistStats && (
              <Text type="secondary" style={{ display: 'block', marginTop: 4 }}>
                最近写入：行为 {lastPersistStats.behaviorRows} 条 / 专注 {lastPersistStats.attentionRows} 条
                {lastPersistStats.errors.length > 0 ? `（错误: ${lastPersistStats.errors[0]}）` : ''}
              </Text>
            )}
          </div>

          <Alert
            message="提示"
            description="检测间隔越短越流畅，但会消耗更多计算资源。建议在性能较好的电脑上使用较快模式。"
            type="info"
            showIcon
          />
        </Space>
      </Modal>
    </div>
  );
};

export default CameraMonitor;
