/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState, useEffect, useRef, useCallback, type CSSProperties } from 'react';
import { useSearchParams } from 'react-router-dom';

const debugLog = (
  _hypothesisId: string,
  _location: string,
  _message: string,
  _data: Record<string, unknown> = {},
  _runId?: string,
) => {};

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
  Segmented,
  Input,
  Popover,
  Tabs,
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
  CloudServerOutlined,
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
import { api, isAbortError } from '../../services/api';
import {
  getRtspConfig,
  getRtspLatest,
  getRtspStreamUrl,
  startRtsp,
  stopRtsp,
  updateRtsp,
} from '../../services/rtspMonitor';

const { Text } = Typography;
const ACTIVE_MONITOR_CLASSROOM_KEY = 'activeMonitorClassroomId';
const PREFERRED_VIDEO_DEVICE_KEY = 'preferredVideoDeviceId';

/** 虚拟/红外摄像头通常无法输出真实课堂画面，优先选择物理摄像头 */
const isVirtualCameraLabel = (label: string): boolean =>
  /virtual|虚拟|infrared|ir camera|windows hello/i.test(label);

const breakdownRowStyle: CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  gap: 12,
  lineHeight: '20px',
};

/** 得分分解数值展示：数值带正负号，非数值原样输出 */
const formatBreakdownValue = (value?: number | string): string => {
  if (typeof value === 'number') return `${value > 0 ? '+' : ''}${value.toFixed(2)}`;
  return value == null ? '—' : String(value);
};

interface DetectedFace {
  id: string
  studentId: string
  name: string
  attentionScore: number
  attentionLevel: 'high' | 'medium' | 'low'
  confidence: number
  position: { x: number; y: number; width: number; height: number }
  postureType: string
  stateType: string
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
  scoreBreakdown?: {
    baseScore?: number
    finalScore?: number
    primaryReason?: string
    items: Array<{ key: string; label: string; value?: number | string; detail?: string }>
    caps: Array<{ key: string; label: string; value?: number; before?: number; mode?: 'cap' | 'floor' }>
  }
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
      base_score?: number
      final_score?: number
      items?: Array<{ key: string; label: string; value?: number | string; detail?: string }>
      caps?: Array<{ key: string; label: string; value?: number; before?: number; mode?: 'cap' | 'floor' }>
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
  turningHeadRate?: number
  processingTimeMs?: number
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
  const [searchParams] = useSearchParams();
  const boundScheduleId = Number(searchParams.get('scheduleId') || 0) || undefined;
  const boundCourseDate = searchParams.get('courseDate') || undefined;
  const boundCourseName = searchParams.get('courseName') || '';
  const boundClassroomId = searchParams.get('classroomId') || '';
  const [isMonitoring, setIsMonitoring] = useState(false);
  const [selectedClassId, setSelectedClassId] = useState<string>('');
  const [classes, setClasses] = useState<{ id: string; name: string }[]>([]);
  const [detectedFaces, setDetectedFaces] = useState<DetectedFace[]>([]);
  const [attentionData, setAttentionData] = useState<any[]>([]);
  const [showSettings, setShowSettings] = useState(false);
  const [sideTab, setSideTab] = useState<'results' | 'trend'>('results');
  const [detectionInterval, setDetectionInterval] = useState(800);
  const [autoRecord, setAutoRecord] = useState(true);
  const [detecting, setDetecting] = useState(false);
  const [fps, setFps] = useState(0);
  // 帧率显示开关（默认隐藏，点击"帧率"标签切换）
  const [showFps, setShowFps] = useState(false);
  const [useLocalDetection, setUseLocalDetection] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [lastError, setLastError] = useState<string>('');
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [detectionStats, setDetectionStats] = useState<{ total: number; success: number; failed: number }>({ total: 0, success: 0, failed: 0 });
  const [isCameraReady, setIsCameraReady] = useState(false);
  const [videoTrackLive, setVideoTrackLive] = useState(false);
  const [isStartingCamera, setIsStartingCamera] = useState(false);
  const [lastPersistStats, setLastPersistStats] = useState<{
    behaviorRows: number;
    attentionRows: number;
    skippedThrottle: number;
    errors: string[];
  } | null>(null);
  const [sourceMode, setSourceMode] = useState<'local' | 'rtsp'>('local');
  const [videoDevices, setVideoDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>(
    () => localStorage.getItem(PREFERRED_VIDEO_DEVICE_KEY) || ''
  );
  const [rtspUrlInput, setRtspUrlInput] = useState('');
  const [rtspMaskedDefault, setRtspMaskedDefault] = useState('');
  const [rtspConfigured, setRtspConfigured] = useState(false);
  const [rtspStreamSrc, setRtspStreamSrc] = useState('');
  const [rtspStateLabel, setRtspStateLabel] = useState('');

  const videoRef = useRef<HTMLVideoElement>(null);
  const rtspImgRef = useRef<HTMLImageElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement>(null);
  const overlaySizeRef = useRef<{ cssW: number; cssH: number; dpr: number }>({ cssW: 0, cssH: 0, dpr: 0 });
  const monitorContainerRef = useRef<HTMLDivElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const sourceModeRef = useRef<'local' | 'rtsp'>('local');
  const videoFpsRafRef = useRef<number | null>(null);
  const detectedFacesRef = useRef<DetectedFace[]>([]);
  const isMonitoringRef = useRef(isMonitoring);
  const isCameraReadyRef = useRef(isCameraReady);
  const detectionIntervalRef = useRef(detectionInterval);
  const requestInFlightRef = useRef(false);
  const pendingSendRef = useRef(false);
  const requestStartedAtRef = useRef<number | null>(null);
  const statusStreakRef = useRef({ ok: 0, fail: 0 });
  const monitorSessionRef = useRef(0);
  // 摄像头自动重连次数上限：超过后停止自动重试，等待用户手动重连或设备重新插回
  const MAX_AUTO_CAMERA_RESTARTS = 3;
  const attentionSessionIdRef = useRef<string | null>(null);
  const requestAbortRef = useRef<AbortController | null>(null);
  const lastStatusChangeRef = useRef(0);
  const captureSizeRef = useRef<{ width: number; height: number }>({ width: 640, height: 480 });
  const localModeWarnedRef = useRef(false);
  const lastAnalyzeErrorToastRef = useRef(0);
  const selectedClassIdRef = useRef(selectedClassId);
  const prevRtspClassRef = useRef('');
  const lastNonemptyFacesAtRef = useRef(0);
  const mountGenerationRef = useRef(0);
  const isComponentActiveRef = useRef(true);
  const cameraStartAbortRef = useRef<AbortController | null>(null);
  const cameraStartInFlightRef = useRef(false);
  const cameraRestartTimerRef = useRef<number | null>(null);
  const cameraSoftRetryCountRef = useRef(0);
  const cameraSkipLoggedRef = useRef(false);
  const cameraLastFailReasonRef = useRef('ok');
  const selectedDeviceIdRef = useRef(selectedDeviceId);
  const virtualCamWarnedRef = useRef(false);
  const deviceManuallySelectedRef = useRef(false);
  const lastVideoFrameAtRef = useRef(0);
  const cameraReconnectAttemptsRef = useRef(0);
  const cameraAutoRestartRef = useRef(false);
  const startCameraRef = useRef<() => Promise<boolean>>(async () => false);
  const stopCameraRef = useRef<() => void>(() => {});
  const scheduleCameraRestartRef = useRef<(reason: string, delayMs?: number) => void>(() => {});
  const drawDetectionOverlayRef = useRef<(faces: DetectedFace[]) => void>(() => {});

  const scheduleCameraRestart = useCallback((reason: string, delayMs = 1200) => {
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
      // 达到自动重连上限后不再自动尝试，等待用户手动重连或设备插回（device-change 会重置计数）
      if (cameraReconnectAttemptsRef.current >= MAX_AUTO_CAMERA_RESTARTS) return;
      const video = videoRef.current;
      const track = streamRef.current?.getVideoTracks()[0];
      const trackLive = track?.readyState === 'live';
      const hasFrame = Boolean(video && video.videoWidth > 0);

      if (trackLive && video) {
        if (!video.srcObject && streamRef.current) {
          video.srcObject = streamRef.current;
          await video.play().catch(() => {});
        }
        if (!hasFrame) {
          const recovered = await waitForVideoFrame(video, 5000);
          if (recovered && track?.readyState === 'live') {
            cameraSoftRetryCountRef.current = 0;
            isCameraReadyRef.current = true;
            setIsCameraReady(true);
            setLastError('');
            return;
          }
        } else {
          cameraSoftRetryCountRef.current = 0;
          if (!isCameraReadyRef.current) {
            isCameraReadyRef.current = true;
            setIsCameraReady(true);
            setLastError('');
          }
          return;
        }
      }

      if (trackLive && cameraSoftRetryCountRef.current < 6) {
        cameraSoftRetryCountRef.current += 1;
        scheduleCameraRestartRef.current(`${reason}-soft-retry`);
        return;
      }
      cameraSoftRetryCountRef.current = 0;

      console.warn('[CameraMonitor] 自动重连摄像头:', reason);
      setIsStartingCamera(true);
      cameraAutoRestartRef.current = true;
      const ok = await startCameraRef.current();
      cameraAutoRestartRef.current = false;
      setIsStartingCamera(false);
      if (ok) {
        cameraReconnectAttemptsRef.current = 0;
        setLastError('');
        message.success('摄像头已重新连接');
      } else if (cameraLastFailReasonRef.current === 'device-unavailable'
        && cameraReconnectAttemptsRef.current >= 2) {
        // 设备被其他程序占用时重试无意义，停止重连并保留明确提示，等用户手动处理
        setLastError('所选摄像头持续无法打开，请关闭占用它的程序后点击「重新连接摄像头」');
        setIsCameraReady(false);
      } else if (isMonitoringRef.current) {
        cameraReconnectAttemptsRef.current += 1;
        if (cameraReconnectAttemptsRef.current >= MAX_AUTO_CAMERA_RESTARTS) {
          // 多次自动重连仍失败：停止自动重试，保留明确提示，等用户手动重连或设备重新插回
          setLastError('摄像头多次自动重连失败，已停止自动重试；请检查设备连接后点击「刷新」，或重新插回摄像头');
          setIsCameraReady(false);
          return;
        }
        setLastError('摄像头连接已断开，正在重试…');
        const retryDelay = Math.min(10000, 1500 * cameraReconnectAttemptsRef.current);
        scheduleCameraRestartRef.current(`retry-${cameraReconnectAttemptsRef.current}`, retryDelay);
      }
    }, delayMs);
  }, []);
  scheduleCameraRestartRef.current = scheduleCameraRestart;

  useEffect(() => {
    isMonitoringRef.current = isMonitoring;
  }, [isMonitoring]);

  useEffect(() => {
    sourceModeRef.current = sourceMode;
  }, [sourceMode]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const cfg = await getRtspConfig();
        if (cancelled) return;
        setRtspConfigured(!!cfg.configured);
        setRtspMaskedDefault(cfg.maskedUrl || '');
      } catch {
        /* ignore — RTSP optional until used */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    detectedFacesRef.current = detectedFaces;
  }, [detectedFaces]);

  useEffect(() => {
    if (!isMonitoring || !isCameraReady) return;
    drawDetectionOverlayRef.current(detectedFaces);
  }, [detectedFaces, isMonitoring, isCameraReady]);

  // 预览帧率：优先用 requestVideoFrameCallback 统计真实视频帧，并记录最后一帧时间
  useEffect(() => {
    if (!isMonitoring) {
      setFps(0);
      lastVideoFrameAtRef.current = 0;
      return;
    }
    const video = videoRef.current;
    let stopped = false;
    let frames = 0;
    let t0 = performance.now();
    const onTick = () => {
      frames += 1;
      lastVideoFrameAtRef.current = Date.now();
      const t1 = performance.now();
      if (t1 - t0 >= 500) {
        setFps(Math.round(frames / ((t1 - t0) / 1000)));
        frames = 0;
        t0 = t1;
      }
    };
    const requestFrameCb = (video as (HTMLVideoElement & {
      requestVideoFrameCallback?: (cb: () => void) => number;
    }) | null)?.requestVideoFrameCallback;
    if (video && typeof requestFrameCb === 'function') {
      const onFrame = () => {
        if (stopped) return;
        onTick();
        (video as unknown as { requestVideoFrameCallback: (cb: () => void) => number })
          .requestVideoFrameCallback(onFrame);
      };
      (video as unknown as { requestVideoFrameCallback: (cb: () => void) => number })
        .requestVideoFrameCallback(onFrame);
      return () => {
        stopped = true;
      };
    }
    // 兼容不支持 rVFC 的浏览器
    const loop = () => {
      if (stopped || !isMonitoringRef.current) return;
      if ((videoRef.current?.videoWidth ?? 0) > 0) onTick();
      videoFpsRafRef.current = requestAnimationFrame(loop);
    };
    videoFpsRafRef.current = requestAnimationFrame(loop);
    return () => {
      stopped = true;
      if (videoFpsRafRef.current) cancelAnimationFrame(videoFpsRafRef.current);
      videoFpsRafRef.current = null;
    };
  }, [isMonitoring]);

  // 断流看门狗：部分 USB 摄像头断联只表现为画面冻结（ended/mute 不触发），
  // 连续 5 秒无新视频帧即判定断联并自动重连
  useEffect(() => {
    if (!isMonitoring) return;
    const timer = window.setInterval(() => {
      if (!isMonitoringRef.current || !isCameraReadyRef.current) return;
      const video = videoRef.current;
      if (!video || typeof (video as { requestVideoFrameCallback?: unknown })
        .requestVideoFrameCallback !== 'function') return;
      const last = lastVideoFrameAtRef.current;
      if (!last || Date.now() - last <= 5000) return;
      lastVideoFrameAtRef.current = Date.now();
      isCameraReadyRef.current = false;
      setIsCameraReady(false);
      setLastError('摄像头画面已中断，正在重新连接…');
      scheduleCameraRestartRef.current('frame-stale');
    }, 2000);
    return () => window.clearInterval(timer);
  }, [isMonitoring]);

  // 容器尺寸变化时重绘跟踪框（含从 display:none 切回可见）
  useEffect(() => {
    const el = monitorContainerRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => {
      if (!isMonitoringRef.current) return;
      const rect = el.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) return;
      drawDetectionOverlayRef.current(detectedFacesRef.current);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    isCameraReadyRef.current = isCameraReady;
  }, [isCameraReady]);

  useEffect(() => {
    selectedClassIdRef.current = selectedClassId;
  }, [selectedClassId]);

  useEffect(() => {
    detectionIntervalRef.current = detectionInterval;
    if (isMonitoring && timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = window.setInterval(() => {
        sendFrameToBackend();
      }, detectionInterval);
    }
  }, [detectionInterval]);

  useEffect(() => {
    if (!isMonitoring) return;
    let cancelled = false;
    const syncSqlSession = async () => {
      if (autoRecord && selectedClassId && !attentionSessionIdRef.current) {
        try {
          const r = await startAttentionSession(Number(selectedClassId), {
            scheduleId: boundScheduleId,
            courseDate: boundCourseDate,
          });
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
      if (sourceModeRef.current === 'rtsp' && isMonitoringRef.current) {
        const currentClass = selectedClassId || '';
        const prevClass = prevRtspClassRef.current;
        try {
          if (prevClass !== currentClass) {
            // 切换班级：停掉旧班级的 RTSP worker，再为当前班级重新拉流
            if (prevClass) {
              await stopRtsp(prevClass);
            }
            if (currentClass) {
              await startRtsp({
                classroomId: currentClass,
                sessionId: attentionSessionIdRef.current,
                persist: !!(autoRecord && currentClass),
                monitorSessionId: monitorSessionRef.current,
                rtspUrl: rtspUrlInput.trim() || undefined,
              });
              setRtspStreamSrc(getRtspStreamUrl(currentClass, Date.now()));
            }
            prevRtspClassRef.current = currentClass;
          } else {
            await updateRtsp({
              classroomId: currentClass || null,
              sessionId: attentionSessionIdRef.current,
              persist: !!(autoRecord && currentClass),
              monitorSessionId: monitorSessionRef.current,
            });
          }
        } catch (e) {
          console.warn('[CameraMonitor] RTSP 同步失败', e);
        }
      }
    };
    syncSqlSession();
    return () => {
      cancelled = true;
    };
  }, [autoRecord, isMonitoring, selectedClassId, boundScheduleId, boundCourseDate, rtspUrlInput]);

  // 从课表「开始上课」进入时，强制切换到对应班级（即使之前选过其他班）
  useEffect(() => {
    if (!boundClassroomId) return;
    if (classes.some((item) => item.id === boundClassroomId)) {
      setSelectedClassId(boundClassroomId);
    }
  }, [boundClassroomId, classes]);

  // MJPEG 流直通：监控中把 <img> 指向后端流式端点，一次连接持续收帧（约 8fps），
  // 取代旧的"快照轮询"——逐帧建连开销大且轮询过快会打断加载，帧率上不去。
  useEffect(() => {
    if (!isMonitoring || sourceMode !== 'rtsp') {
      setRtspStreamSrc('');
      return;
    }
    setRtspStreamSrc(getRtspStreamUrl(selectedClassId || undefined, Date.now()));
    // <img> 对 multipart 流的 onLoad 触发时机不定，3 秒兜底标记画面就绪
    const readyTimer = window.setTimeout(() => {
      if (!isMonitoringRef.current || sourceModeRef.current !== 'rtsp') return;
      if (!isCameraReadyRef.current) {
        isCameraReadyRef.current = true;
        setIsCameraReady(true);
      }
    }, 3000);
    return () => {
      window.clearTimeout(readyTimer);
      setRtspStreamSrc('');
    };
  }, [isMonitoring, sourceMode, selectedClassId]);

  useEffect(() => {
    if (!isMonitoring) return;
    if (timerRef.current) {
      clearInterval(timerRef.current);
    }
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
    // #region agent log
    debugLog('H3', 'CameraMonitor:cleanup', 'cleanup invoked', {
      monitoring: isMonitoringRef.current,
      hadStream: Boolean(streamRef.current),
      mountGen: mountGenerationRef.current,
    });
    // #endregion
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
    if (videoFpsRafRef.current) cancelAnimationFrame(videoFpsRafRef.current);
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
    isComponentActiveRef.current = true;
    const mountGeneration = ++mountGenerationRef.current;
    loadClasses();
    initChart();
    checkBackendHealth();
    return () => {
      isComponentActiveRef.current = false;
      cameraStartAbortRef.current?.abort();
      // 仅在本轮 mount 真正卸载时做完整清理；StrictMode 重挂载时只释放本实例摄像头
      setTimeout(() => {
        const willCleanup = mountGenerationRef.current === mountGeneration;
        debugLog('H3', 'CameraMonitor:mountCleanup', 'unmount deferred check', {
          willCleanup,
          mountGeneration,
          currentGen: mountGenerationRef.current,
        });
        if (willCleanup) {
          cleanup();
        } else {
          stopCameraRef.current();
          cameraStartInFlightRef.current = false;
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

  /** 刷新摄像头设备列表；未手动选择时优先使用物理摄像头（避开虚拟/红外设备） */
  const refreshVideoDevices = async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const devices = (await navigator.mediaDevices.enumerateDevices())
        .filter((d) => d.kind === 'videoinput');
      setVideoDevices(devices);
      setSelectedDeviceId((prev) => {
        const physical = devices.find((d) => d.label && !isVirtualCameraLabel(d.label));
        const prevDevice = devices.find((d) => d.deviceId === prev);
        // 权限授予后设备才有名称：若之前只是默认选中了虚拟设备且用户未手动选择，则自动纠正为物理摄像头
        if (prevDevice && physical && !deviceManuallySelectedRef.current
          && isVirtualCameraLabel(prevDevice.label)) {
          return physical.deviceId;
        }
        if (prevDevice) return prev;
        if (devices.length === 0) return prev;
        // 权限未授予时所有 deviceId 均为空字符串，无法与存储值比对：保留原选择
        if (devices.every((d) => !d.deviceId)) return prev;
        // 已能枚举到真实 ID 但首选设备不在列表中（已拔出/ID 变化）：回退到物理摄像头，避免残留失效 ID
        return (physical || devices[0]).deviceId;
      });
    } catch {
      /* 设备枚举失败不阻断监控 */
    }
  };

  useEffect(() => {
    void refreshVideoDevices();
    const md = navigator.mediaDevices;
    if (!md?.addEventListener) return;
    let lastCamIds: string[] = [];
    let lastDeviceChangeRestartAt = 0;
    const syncCamIds = async (): Promise<boolean> => {
      try {
        const cams = (await md.enumerateDevices()).filter((d) => d.kind === 'videoinput');
        const ids = cams.map((d) => d.deviceId);
        const deviceAdded = ids.some((id) => id && !lastCamIds.includes(id));
        lastCamIds = ids;
        return deviceAdded;
      } catch {
        return false;
      }
    };
    void syncCamIds();
    const handler = () => {
      void refreshVideoDevices();
      if (!isMonitoringRef.current || isCameraReadyRef.current) return;
      void syncCamIds().then((deviceAdded) => {
        // 仅在视频设备“新增”（重新插回）时才立即重连并重置退避；
        // 设备移除/驱动抖动触发的 devicechange 不重置退避，避免事件风暴造成高频重连
        if (!deviceAdded) return;
        const now = Date.now();
        if (now - lastDeviceChangeRestartAt < 3000) return;
        lastDeviceChangeRestartAt = now;
        cameraReconnectAttemptsRef.current = 0;
        scheduleCameraRestartRef.current('device-change');
      });
    };
    md.addEventListener('devicechange', handler);
    return () => md.removeEventListener('devicechange', handler);
  }, []);

  useEffect(() => {
    selectedDeviceIdRef.current = selectedDeviceId;
    if (selectedDeviceId) {
      localStorage.setItem(PREFERRED_VIDEO_DEVICE_KEY, selectedDeviceId);
    }
  }, [selectedDeviceId]);

  const handleSelectDevice = (id?: string) => {
    deviceManuallySelectedRef.current = true;
    setSelectedDeviceId(id || '');
    selectedDeviceIdRef.current = id || '';
    if (!id) localStorage.removeItem(PREFERRED_VIDEO_DEVICE_KEY);
    // 监控中切换设备：立刻用新设备重连，否则会沿用旧流继续显示原画面
    if (isMonitoringRef.current) {
      void startCameraRef.current();
    }
  };

  /**
   * 解析本次要打开的设备：优先沿用已选设备；若设备已不存在（拔出/ID 变化），
   * 则重新枚举并回退到物理摄像头，避免重连时一直使用失效 deviceId 失败。
   */
  const resolvePreferredDeviceId = async (): Promise<string> => {
    const current = selectedDeviceIdRef.current;
    if (!navigator.mediaDevices?.enumerateDevices) return current;
    try {
      const cams = (await navigator.mediaDevices.enumerateDevices())
        .filter((d) => d.kind === 'videoinput');
      if (current && cams.some((d) => d.deviceId === current)) return current;
      const physical = cams.find((d) => d.label && !isVirtualCameraLabel(d.label));
      const next = physical?.deviceId || '';
      if (next && next !== current) {
        setSelectedDeviceId(next);
      }
      return next;
    } catch {
      return current;
    }
  };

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
    if (!videoRef.current) return [];

    const video = videoRef.current;
    if (!video.videoWidth) return [];

    captureSizeRef.current = { width: video.videoWidth, height: video.videoHeight };
    const scaleToVideoX = video.videoWidth / 320;
    const scaleToVideoY = video.videoHeight / 240;

    const tempCanvas = document.createElement('canvas');
    tempCanvas.width = 320;
    tempCanvas.height = 240;
    const tempCtx = tempCanvas.getContext('2d');
    if (!tempCtx) return [];

    tempCtx.drawImage(video, 0, 0, 320, 240);
    const imageData = tempCtx.getImageData(0, 0, 320, 240);
    const data = imageData.data;

    const faces: DetectedFace[] = [];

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
            const width = (maxX - minX) * scaleToVideoX;
            const height = (maxY - minY) * scaleToVideoY;
            const posX = minX * scaleToVideoX;
            const posY = minY * scaleToVideoY;

            if (width > 40 && height > 50 && width < video.videoWidth * 0.5 && height < video.videoHeight * 0.5) {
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
                  postureType: 'sitting_upright',
                  stateType: 'looking_forward',
                  headOrientation: '抬头/正视',
                };
                faces.push(face);
              }
            }
          }
          break;
        }
      }
    }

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

  // 路由切换/布局抖动瞬间容器尺寸可能为 0，短暂等待后再判定，避免误报“区域不可见”
  const waitForContainerVisible = async (timeoutMs = 800): Promise<boolean> => {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (isVideoContainerVisible()) return true;
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    }
    return isVideoContainerVisible();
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

  const syncVideoTrackLive = (live: boolean) => {
    setVideoTrackLive(live);
  };

  const tryHealCameraReady = (): boolean => {
    const video = videoRef.current;
    const track = streamRef.current?.getVideoTracks()[0];
    const trackLive = track?.readyState === 'live';
    syncVideoTrackLive(!!trackLive);
    if (!trackLive || !video) {
      return isCameraReadyRef.current;
    }
    if (video.srcObject !== streamRef.current && streamRef.current) {
      video.srcObject = streamRef.current;
      video.muted = true;
      video.playsInline = true;
      void video.play().catch(() => {});
    }
    if (video.videoWidth > 0) {
      if (!isCameraReadyRef.current) {
        debugLog('H4', 'CameraMonitor:healReady', 'restored isCameraReady from live track', {
          videoWidth: video.videoWidth,
          videoHeight: video.videoHeight,
        });
        isCameraReadyRef.current = true;
        setIsCameraReady(true);
        setLastError('');
        cameraSkipLoggedRef.current = false;
      }
      return true;
    }
    return isCameraReadyRef.current;
  };

  const releaseStream = () => {
    // #region agent log
    debugLog('H7', 'CameraMonitor:releaseStream', 'releasing stream', {
      hadStream: Boolean(streamRef.current),
      monitoring: isMonitoringRef.current,
    });
    // #endregion
    syncVideoTrackLive(false);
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
    const liveTrackNow = streamRef.current?.getVideoTracks()[0]?.readyState === 'live';
    if (cameraStartInFlightRef.current) {
      // 已有一次启动正在进行：等待其结束并复用结果，避免并发调用直接返回失败导致黑屏
      const waitMs = liveTrackNow ? 4000 : 12000;
      for (let waited = 0; waited < waitMs; waited += 100) {
        await new Promise<void>((r) => window.setTimeout(r, 100));
        if (!cameraStartInFlightRef.current) break;
      }
      if (tryHealCameraReady()) {
        return true;
      }
      debugLog('H4', 'CameraMonitor:startCamera:blocked', 'inFlight still pending', {
        videoWidth: videoRef.current?.videoWidth ?? 0,
        cameraReady: isCameraReadyRef.current,
      });
      cameraLastFailReasonRef.current = 'blocked';
      return false;
    }
    cameraStartInFlightRef.current = true;
    if (!liveTrackNow) {
      cameraStartAbortRef.current?.abort();
    }
    const abortController = new AbortController();
    cameraStartAbortRef.current = abortController;

    const isStartStillValid = () =>
      isComponentActiveRef.current && !abortController.signal.aborted;

    const finishStart = (ok: boolean, failReason = 'ok') => {
      // #region agent log
      debugLog('H4', 'CameraMonitor:startCamera:finish', failReason, {
        ok,
        trackLive: streamRef.current?.getVideoTracks()[0]?.readyState ?? 'none',
        videoWidth: videoRef.current?.videoWidth ?? 0,
        aborted: abortController.signal.aborted,
      });
      // #endregion
      cameraStartInFlightRef.current = false;
      cameraLastFailReasonRef.current = ok ? 'ok' : failReason;
      return ok;
    };

    if (!navigator.mediaDevices?.getUserMedia) {
      message.error('当前浏览器不支持摄像头访问');
      return finishStart(false);
    }

    try {
    if (!(await waitForContainerVisible())) {
      // #region agent log
      debugLog('H2', 'CameraMonitor:startCamera:notVisible', 'container not visible', {
        containerW: containerRect?.width ?? 0,
        containerH: containerRect?.height ?? 0,
      });
      // #endregion
      if (!cameraAutoRestartRef.current) {
        message.error('摄像头区域不可见，请确保在「摄像头监控」页面再启动');
      }
      return finishStart(false);
    }

    const existingTrack = streamRef.current?.getVideoTracks()[0];
    const existingVideo = videoRef.current;
    // 复用的旧流必须与当前所选设备一致，否则会一直沿用之前的虚拟摄像头画面
    const desiredDeviceId = selectedDeviceIdRef.current;
    const desiredDeviceLabel = videoDevices.find((d) => d.deviceId === desiredDeviceId)?.label || '';
    const existingDeviceId = existingTrack?.getSettings?.().deviceId || '';
    const reuseDeviceMismatch = Boolean(
      desiredDeviceId && (
        (existingDeviceId && existingDeviceId !== desiredDeviceId)
        || (!existingDeviceId && desiredDeviceLabel && existingTrack?.label
          && existingTrack.label !== desiredDeviceLabel)
      )
    );
    if (existingTrack?.readyState === 'live' && existingVideo && !reuseDeviceMismatch) {
      if (existingVideo.srcObject !== streamRef.current && streamRef.current) {
        existingVideo.srcObject = streamRef.current;
        existingVideo.muted = true;
        existingVideo.playsInline = true;
        await existingVideo.play().catch(() => {});
      }
      if (existingVideo.videoWidth === 0) {
        await waitForVideoFrame(existingVideo, 4000);
      }
      if (existingVideo.videoWidth > 0 && existingTrack.readyState === 'live') {
        syncVideoTrackLive(true);
        isCameraReadyRef.current = true;
        setIsCameraReady(true);
        debugLog('H7', 'CameraMonitor:startCamera:reuse', 'reuse live stream', {
          videoWidth: existingVideo.videoWidth,
          videoHeight: existingVideo.videoHeight,
        });
        return finishStart(true);
      }
      if (existingTrack.readyState === 'live') {
        debugLog('H4', 'CameraMonitor:startCamera:liveNoFrame', 'live track but no frame yet', {
          videoWidth: existingVideo.videoWidth,
          readyState: existingVideo.readyState,
        });
        return finishStart(false, 'live-track-no-frame');
      }
    }

    releaseStream();

    // 优先使用用户选定/自动优选的具体设备，避免 Windows 虚拟摄像头等非真实画面
    const constraintCandidates: MediaStreamConstraints[] = [];
    const preferredDeviceId = await resolvePreferredDeviceId();
    if (preferredDeviceId) {
      constraintCandidates.push({
        video: { deviceId: { exact: preferredDeviceId } },
        audio: false,
      });
    }
    constraintCandidates.push(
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
      }
    );

    let stream: MediaStream | null = null;
    let lastErr: unknown = null;
    for (const constraints of constraintCandidates) {
      if (!isStartStillValid()) {
        return finishStart(false, 'aborted');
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
        // NotFoundError=无任何设备、NotAllowedError=权限被拒：换约束也无法恢复，
        // 立即终止后续候选，避免一轮启动内连续多次无效连接
        const failName = (err as { name?: string })?.name;
        if (failName === 'NotFoundError' || failName === 'DevicesNotFoundError'
          || failName === 'NotAllowedError' || failName === 'PermissionDeniedError') {
          break;
        }
      }
    }

    if (!isStartStillValid()) {
      stream?.getTracks().forEach((track) => track.stop());
      return finishStart(false, 'aborted');
    }

    if (!stream) {
      const err = lastErr as { name?: string } | null;
      if (err?.name === 'NotReadableError' || err?.name === 'TrackStartError') {
        await new Promise<void>((r) => window.setTimeout(r, 400));
        if (isStartStillValid()) {
          try {
            stream = await navigator.mediaDevices.getUserMedia(constraintCandidates[0]);
          } catch (retryErr) {
            lastErr = retryErr;
          }
        }
      }
    }

    if (!stream) {
      const err = lastErr as { name?: string } | null;
      // #region agent log
      debugLog('H1', 'CameraMonitor:startCamera:noStream', 'all constraints failed', {
        errorName: err?.name ?? 'unknown',
        aborted: abortController.signal.aborted,
      });
      // #endregion
      console.warn('[CameraMonitor] 摄像头启动失败:', err?.name ?? err);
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
      if (!cameraAutoRestartRef.current) {
        message.error(errMsg);
      }
      setLastError(errMsg);
      setIsCameraReady(false);
      return finishStart(false, 'no-stream');
    }

    // 指定了设备就必须用它：浏览器在指定设备打不开时会静默回退到默认设备（常见是虚拟摄像头），
    // 那样虽然出帧但只是占位静态图，比直接报错更难排查，因此这里改为明确失败
    const actualDeviceId = stream.getVideoTracks()[0]?.getSettings?.().deviceId || '';
    const desiredLabel = videoDevices.find((d) => d.deviceId === preferredDeviceId)?.label || '';
    if (preferredDeviceId && actualDeviceId && actualDeviceId !== preferredDeviceId) {
      stream.getTracks().forEach((track) => track.stop());
      const actualLabel = stream.getVideoTracks()[0]?.label || '默认摄像头';
      const errMsg = `所选摄像头「${desiredLabel || preferredDeviceId}」无法打开，当前设备被回退为「${actualLabel}」，`
        + '请关闭占用摄像头的程序后点击「重新连接摄像头」';
      if (!cameraAutoRestartRef.current) {
        message.error(errMsg, 8);
      }
      setLastError(errMsg);
      setIsCameraReady(false);
      return finishStart(false, 'device-unavailable');
    }

    streamRef.current = stream;
    lastVideoFrameAtRef.current = Date.now();
    const videoTrack = stream.getVideoTracks()[0];
    syncVideoTrackLive(videoTrack?.readyState === 'live');
    // 断联可能只触发 ended（拔出）或 mute（USB 抖动/休眠），两种都要能自动重连
    const handleTrackLost = (reason: string) => {
      if (!isMonitoringRef.current) return;
      debugLog('H5', `CameraMonitor:track:${reason}`, 'video track lost', {
        trackState: streamRef.current?.getVideoTracks()[0]?.readyState ?? 'none',
        monitoring: isMonitoringRef.current,
      });
      syncVideoTrackLive(false);
      isCameraReadyRef.current = false;
      setIsCameraReady(false);
      setLastError('摄像头连接已断开，正在尝试重新连接…');
      scheduleCameraRestartRef.current(reason);
    };
    if (videoTrack) {
      videoTrack.onended = () => {
        window.setTimeout(() => {
          if (videoTrack.readyState === 'live') return;
          handleTrackLost('track-ended');
        }, 400);
      };
      videoTrack.onmute = () => {
        window.setTimeout(() => {
          if (videoTrack.muted) handleTrackLost('track-muted');
        }, 1500);
      };
    }

    const videoEl = await waitForVideoElement();
    if (!videoEl || !isStartStillValid()) {
      stream.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      setIsCameraReady(false);
      if (isStartStillValid()) {
        message.error('视频组件未就绪，请刷新页面后重试');
      }
      return finishStart(false, 'no-video-element');
    }

    try {
      videoEl.srcObject = stream;
      videoEl.muted = true;
      videoEl.playsInline = true;
      await videoEl.play();
    } catch (playErr) {
      console.error('Camera play error:', playErr);
      debugLog('H5', 'CameraMonitor:startCamera:playFail', 'video.play failed', {
        errorName: (playErr as { name?: string })?.name ?? 'unknown',
      });
      releaseStream();
      message.error('摄像头画面无法播放，请检查浏览器权限或设备状态');
      return finishStart(false, 'play-failed');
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
    if (!frameReady || !isStartStillValid()) {
      releaseStream();
      if (isStartStillValid()) {
        message.error('摄像头已打开但未收到画面，请检查设备连接或权限');
      }
      return finishStart(false, 'no-frame');
    }

    if (videoTrack && videoTrack.readyState !== 'live') {
      releaseStream();
      message.error('摄像头轨道未激活，请重试或更换设备');
      return finishStart(false);
    }

    cameraSoftRetryCountRef.current = 0;
    // 连接成功后重置自动重连计数，恢复后续断联时的自动重连资格（手动刷新/启动同样受益）
    cameraReconnectAttemptsRef.current = 0;
    syncVideoTrackLive(true);
    isCameraReadyRef.current = true;
    setIsCameraReady(true);
    if (cameraStartAbortRef.current === abortController) {
      cameraStartAbortRef.current = null;
    }
    message.success('摄像头已启动');
    setLastError('');
    void refreshVideoDevices();
    const activeDeviceLabel = videoTrack?.label || '';
    if (activeDeviceLabel && isVirtualCameraLabel(activeDeviceLabel) && !virtualCamWarnedRef.current) {
      virtualCamWarnedRef.current = true;
      const physical = videoDevices.find((d) => d.label && !isVirtualCameraLabel(d.label));
      message.warning(
        physical
          ? `当前使用的是虚拟摄像头「${activeDeviceLabel}」，画面可能不是真实镜头，请在摄像头下拉框中切换为「${physical.label}」`
          : `当前使用的是虚拟摄像头「${activeDeviceLabel}」，画面可能不是真实镜头`,
        8
      );
    }
    // #region agent log
    debugLog('H3', 'CameraMonitor:startCamera:success', 'camera ready', {
      videoWidth: videoEl.videoWidth,
      videoHeight: videoEl.videoHeight,
    });
    // #endregion
    return finishStart(true);
    } catch (err) {
      console.error('[CameraMonitor] startCamera unexpected error:', err);
      releaseStream();
      if (isStartStillValid()) {
        message.error('摄像头启动异常，请重试');
      }
      return finishStart(false, 'unexpected');
    }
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
    if (!canvas) return;

    const isRtsp = sourceModeRef.current === 'rtsp';
    const video = videoRef.current;
    const img = rtspImgRef.current;
    const mediaW = isRtsp
      ? (img?.naturalWidth || captureSizeRef.current.width || 0)
      : (video?.videoWidth || 0);
    const mediaH = isRtsp
      ? (img?.naturalHeight || captureSizeRef.current.height || 0)
      : (video?.videoHeight || 0);
    if (!mediaW || !mediaH) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const rect = (
      monitorContainerRef.current || (isRtsp ? img : video) || canvas
    ).getBoundingClientRect();
    const cssW = Math.max(1, Math.round(rect.width || mediaW || 640));
    const cssH = Math.max(1, Math.round(rect.height || mediaH || 480));
    if (cssW < 2 || cssH < 2) return;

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

    const cap = captureSizeRef.current;
    const capW = cap.width > 0 ? cap.width : mediaW;
    const capH = cap.height > 0 ? cap.height : mediaH;
    const scaleX = cssW / capW;
    const scaleY = cssH / capH;

    const mirrorX = (rawX: number, rawW: number) => cssW - (rawX + rawW);

    faces.forEach((face) => {
      const fx = face.position.x * scaleX;
      const fy = face.position.y * scaleY;
      const fw = Math.max(face.position.width * scaleX, 24);
      const fh = Math.max(face.position.height * scaleY, 24);

      let personXRaw: number;
      let personYRaw: number;
      let personW: number;
      let personH: number;

      if (face.personBbox && face.personBbox.length >= 4) {
        personXRaw = face.personBbox[0] * scaleX;
        personYRaw = face.personBbox[1] * scaleY;
        personW = Math.max(face.personBbox[2] * scaleX, 48);
        personH = Math.max(face.personBbox[3] * scaleY, 64);
      } else {
        personW = Math.min(cssW * 0.7, fw * 2.2);
        personH = Math.min(cssH * 0.95, fh * 3.4);
        personXRaw = fx + fw / 2 - personW / 2;
        personYRaw = fy - fh * 0.35;
      }

      const x = isRtsp ? personXRaw : mirrorX(personXRaw, personW);
      const y = personYRaw;
      const w = personW;
      const h = personH;
      const clampedX = Math.max(0, Math.min(x, cssW - w));
      const clampedY = Math.max(0, Math.min(y, cssH - h));

      let color = '#faad14';
      if (face.attentionLevel === 'high') color = '#00e676';
      else if (face.attentionLevel === 'low') color = '#ff5252';

      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.setLineDash([]);
      ctx.strokeRect(clampedX, clampedY, w, h);

      const statusText = getAttentionText(face.attentionLevel);
      const confText = `${(face.confidence * 100).toFixed(0)}%`;
      const nameText = face.name || '未知';
      const topLabel = `${nameText} · ${statusText} · ${face.attentionScore.toFixed(1)}分`;

      const stateParts: string[] = [];
      if (face.headOrientation) stateParts.push(face.headOrientation);
      else if (face.stateType) stateParts.push(getStateText(face.stateType));
      if (face.behaviorCls) {
        stateParts.push(
          face.behaviorClsConf != null
            ? `${face.behaviorCls} ${(face.behaviorClsConf * 100).toFixed(0)}%`
            : face.behaviorCls,
        );
      }
      if (face.primaryReason) stateParts.push(face.primaryReason);
      const stateLine = stateParts.join(' · ');

      const behaviorHint = face.handRaised
        ? '举手'
        : face.writingActive || face.writingConfirmed
          ? '写字'
          : face.sleepingOnDesk
            ? '疑似趴桌'
            : '';

      let labelY = clampedY - 22;
      ctx.font = 'bold 13px -apple-system, "Segoe UI", sans-serif';
      const topWidth = ctx.measureText(topLabel).width + 12;
      ctx.fillStyle = color;
      ctx.fillRect(clampedX, labelY, Math.max(topWidth, w * 0.55), 22);
      ctx.fillStyle = '#fff';
      ctx.fillText(topLabel, clampedX + 6, labelY + 15);
      labelY -= 4;

      if (stateLine) {
        labelY -= 18;
        ctx.font = 'bold 11px -apple-system, "Segoe UI", sans-serif';
        const stateWidth = ctx.measureText(stateLine).width + 12;
        ctx.fillStyle = 'rgba(0,0,0,0.78)';
        ctx.fillRect(clampedX, labelY, Math.max(stateWidth, w * 0.45), 18);
        ctx.fillStyle = '#e3f2fd';
        ctx.fillText(stateLine, clampedX + 6, labelY + 13);
      }

      if (behaviorHint) {
        ctx.font = 'bold 11px -apple-system, "Segoe UI", sans-serif';
        const bWidth = ctx.measureText(behaviorHint).width + 10;
        ctx.fillStyle = 'rgba(0,0,0,0.72)';
        ctx.fillRect(clampedX, clampedY + 4, bWidth, 16);
        ctx.fillStyle = '#7CFCB2';
        ctx.fillText(behaviorHint, clampedX + 5, clampedY + 16);
      }

      ctx.font = 'bold 11px -apple-system, "Segoe UI", sans-serif';
      const confWidth = ctx.measureText(confText).width + 8;
      ctx.fillStyle = 'rgba(0,0,0,0.65)';
      ctx.fillRect(clampedX + w - confWidth - 4, clampedY + h - 16, confWidth, 16);
      ctx.fillStyle = color;
      ctx.fillText(confText, clampedX + w - confWidth, clampedY + h - 4);
    });
  };
  drawDetectionOverlayRef.current = drawDetectionOverlay;

  const recordDetectionAttempt = (faceCount: number, isError = false) => {
    setDetectionStats((prev) => ({
      total: prev.total + 1,
      success: prev.success + (faceCount > 0 ? 1 : 0),
      failed: prev.failed + (isError ? 1 : 0),
    }));
  };

  const sendFrameToBackend = async () => {
    // Avoid stale-closure bug: `isMonitoring` state inside interval callback
    // can be outdated. Interval is cleared in `stopMonitoring`, so we only
    // need to guard against concurrent requests via `detecting`.
    const now = Date.now();
    if (!isMonitoringRef.current) {
      return;
    }

    if (sourceModeRef.current === 'rtsp') {
      if (requestInFlightRef.current) return;
      const sessionAtStart = monitorSessionRef.current;
      setDetecting(true);
      requestInFlightRef.current = true;
      requestStartedAtRef.current = now;
      try {
        const result: MonitoringResult = await getRtspLatest(selectedClassIdRef.current || undefined);
        if (!isMonitoringRef.current || sessionAtStart !== monitorSessionRef.current) return;
        const rtspState = String((result as any).rtspState || '');
        const rtspError = String((result as any).rtspError || '');
        setRtspStateLabel(rtspState);
        if (rtspError) setLastError(rtspError);
        // 后端基于帧时间戳统计的真实预览帧率
        const previewFps = Number((result as any).previewFps || 0);
        if (previewFps > 0) setFps(Math.round(previewFps));
        const fw = Number((result as any).frameWidth || 0);
        const fh = Number((result as any).frameHeight || 0);
        if (fw > 0 && fh > 0) {
          captureSizeRef.current = { width: fw, height: fh };
          if (!isCameraReadyRef.current) {
            isCameraReadyRef.current = true;
            setIsCameraReady(true);
          }
        }
        if ((result as any).serverBusy) {
          recordDetectionAttempt(0);
          return;
        }
        const faceCount = result.totalFaces ?? result.faces?.length ?? 0;
        recordDetectionAttempt(faceCount);
        const ps = (result as any).persistStats;
        if (autoRecord && ps) {
          setLastPersistStats({
            behaviorRows: Number(ps.behaviorRows || 0),
            attentionRows: Number(ps.attentionRows || 0),
            skippedThrottle: Number(ps.skippedThrottle || 0),
            errors: Array.isArray(ps.errors) ? ps.errors : [],
          });
        }
        if (Array.isArray(result.faces)) {
          processDetectionResult(result);
        }
        setBackendStatus('online');
        setUseLocalDetection(false);
        if (rtspState === 'running') setLastError('');
      } catch (err: any) {
        const errMsg = formatRequestError(err);
        if (isAbortError(err) || /abort/i.test(errMsg)) return;
        console.error('[CameraMonitor] RTSP latest poll failed:', err);
        setLastError(errMsg.includes('fetch') ? '网络连接失败' : errMsg);
        recordDetectionAttempt(0, true);
        if (err?.code === 401 || (err?.code === 403 && /csrf/i.test(errMsg))) {
          message.error('登录已过期，请重新登录');
          setIsMonitoring(false);
          void stopRtsp(selectedClassIdRef.current || undefined).catch(() => {});
        }
      } finally {
        requestInFlightRef.current = false;
        requestStartedAtRef.current = null;
        pendingSendRef.current = false;
        setDetecting(false);
      }
      return;
    }

    tryHealCameraReady();
    if (requestInFlightRef.current) {
      return;
    }
    if (!isCameraReadyRef.current) {
      // #region agent log
      if (!cameraSkipLoggedRef.current) {
        cameraSkipLoggedRef.current = true;
        debugLog('H5', 'CameraMonitor:sendFrame:skip', 'monitoring but camera not ready', {
          trackLive: streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live') ?? false,
          videoWidth: videoRef.current?.videoWidth ?? 0,
        });
      }
      // #endregion
      // 检测间隔最短 0.9s，若每次都重排重连定时器会导致重连永远不执行，这里只在无计划时触发
      if (!cameraRestartTimerRef.current) {
        scheduleCameraRestartRef.current('sendFrame-not-ready');
      }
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
        drawDetectionOverlay(localFaces);
      } else {
        setDetectedFaces([]);
        drawDetectionOverlay([]);
      }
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
      // 如果监控已停止或会话已切换，丢弃旧响应，避免“关摄像头后还有结果”
      if (!isMonitoringRef.current || sessionAtStart !== monitorSessionRef.current) {
        return;
      }

      const faceCount = result.totalFaces ?? result.faces?.length ?? 0;
      console.log('[CameraMonitor] 后端返回结果:', faceCount, '张人脸');
      recordDetectionAttempt(faceCount);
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
      const nowOk = Date.now();
      if (
        statusStreakRef.current.ok >= 3 &&
        backendStatus !== 'online' &&
        nowOk - lastStatusChangeRef.current > 1200
      ) {
        setBackendStatus('online');
        setUseLocalDetection(false);
        lastStatusChangeRef.current = nowOk;
      }
    } catch (err: any) {
      const errMsg = formatRequestError(err);
      if (isAbortError(err) || /abort/i.test(errMsg)) {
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
      const nowFail = Date.now();
      
      if (err?.code === 401 || (err?.code === 403 && /csrf/i.test(errMsg))) {
        setLastError('登录已过期或CSRF失效');
        message.error('登录已过期，请重新登录');
        setIsMonitoring(false);
        stopCamera();
      } else if (
        (errMsg.includes('Failed to fetch') || errMsg.includes('NetworkError') || errMsg.includes('Network request failed')) &&
        statusStreakRef.current.fail >= 6 &&
        nowFail - lastStatusChangeRef.current > 1200
      ) {
        console.warn('[CameraMonitor] 网络连接失败，切换到本地检测模式');
        setUseLocalDetection(true);
        setBackendStatus('offline');
        lastStatusChangeRef.current = nowFail;
        message.error('无法连接后端服务，已切换离线检测：仅框选目标与专注度，不进行姓名识别');
      } else if (nowFail - lastAnalyzeErrorToastRef.current > 4000) {
        lastAnalyzeErrorToastRef.current = nowFail;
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
    
    const mappedFacesRaw: DetectedFace[] = result.faces.map((face, index) => ({
      id: `face-${index}`,
      studentId: face.matched_student?.id || '',
      name: face.matched_student?.name || `未知-${index + 1}`,
      attentionScore: face.attention_score,
      attentionLevel: classifyAttentionScore(face.attention_score),
      confidence: face.confidence,
      position: {
        x: face.bbox[0],
        y: face.bbox[1],
        width: face.bbox[2],
        height: face.bbox[3],
      },
      postureType: face.posture_type || 'sitting_upright',
      stateType: face.state_type || 'looking_forward',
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
      scoreBreakdown: face.score_breakdown ? {
        baseScore: face.score_breakdown.base_score,
        finalScore: face.score_breakdown.final_score,
        primaryReason: face.score_breakdown.primary_reason,
        items: face.score_breakdown.items || [],
        caps: face.score_breakdown.caps || [],
      } : undefined,
      writingConfirmed: !!face.writing_confirmed,
      behaviorDetections: (face.behavior_detections || []).map((d) => ({
        class: d.class,
        confidence: d.confidence,
      })),
    }));
    const mappedFaces = mergeDuplicateFaces(mappedFacesRaw);

    if (mappedFaces.length === 0 && detectedFaces.length > 0) {
      if (Date.now() - lastNonemptyFacesAtRef.current < 4000) {
        drawDetectionOverlay(detectedFaces);
        return;
      }
      setDetectedFaces([]);
      drawDetectionOverlay([]);
      updateAttentionChart([]);
      return;
    }
    if (mappedFaces.length > 0) {
      lastNonemptyFacesAtRef.current = Date.now();
    }

    setDetectedFaces(mappedFaces);
    drawDetectionOverlay(mappedFaces);
    updateAttentionChart(mappedFaces);
  };

  const startMonitoring = async () => {
    // #region agent log
    debugLog('H4', 'CameraMonitor:startMonitoring', 'user started monitoring', {
      selectedClassId: selectedClassId || null,
      classCount: classes.length,
      sourceMode,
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
    setUseLocalDetection(false);

    try {
      if (sourceMode === 'rtsp') {
        stopCamera();
        const classIdForStart = selectedClassId || classes[0]?.id || '';
        const typedUrl = rtspUrlInput.trim();
        if (!typedUrl && !rtspConfigured) {
          message.error('请填写萤石 RTSP 地址，或在 backend/.env 配置 CAMERA_RTSP_URL');
          return;
        }
        try {
          await startRtsp({
            classroomId: classIdForStart || null,
            sessionId: attentionSessionIdRef.current,
            persist: !!(autoRecord && classIdForStart),
            monitorSessionId: monitorSessionRef.current + 1,
            rtspUrl: typedUrl || undefined,
          });
          setRtspStreamSrc(getRtspStreamUrl(classIdForStart || undefined, Date.now()));
          prevRtspClassRef.current = classIdForStart || '';
          if (classIdForStart && classIdForStart !== selectedClassIdRef.current) {
            setSelectedClassId(classIdForStart);
          }
          setRtspStateLabel('running');
          setBackendStatus('online');
          // Ready when first stream frame arrives (with 3s fallback in stream effect)
          isCameraReadyRef.current = false;
          setIsCameraReady(false);
        } catch (err: any) {
          const errMsg = formatRequestError(err);
          setLastError(errMsg);
          message.error(`启动 RTSP 失败: ${errMsg}`, 8);
          return;
        }
      } else {
        const ok = await startCamera();
        // #region agent log
        debugLog('H4', 'CameraMonitor:startMonitoring:afterCamera', 'startCamera finished', {
          ok,
          isCameraReady: isCameraReadyRef.current,
          trackLive: streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live') ?? false,
          videoWidth: videoRef.current?.videoWidth ?? 0,
          hasSrcObject: Boolean(videoRef.current?.srcObject),
        });
        // #endregion
        if (!ok) {
          const trackLive = streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live') ?? false;
          tryHealCameraReady();
          if (!trackLive && !(videoRef.current?.videoWidth)) {
            // startCamera 在并发/无首帧/中断时会静默返回 false，这里补一次可见提示，避免黑屏无反馈
            const reason = cameraLastFailReasonRef.current;
            const failMsg = '摄像头未能启动，请检查设备是否被其他程序占用后重试';
            setLastError(failMsg);
            if (reason === 'blocked' || reason === 'live-track-no-frame') {
              message.error(failMsg);
            }
            return;
          }
          debugLog('H4', 'CameraMonitor:startMonitoring:partial', 'startCamera failed but stream may exist', {
            trackLive,
            videoWidth: videoRef.current?.videoWidth ?? 0,
          });
          if (!isCameraReadyRef.current) {
            scheduleCameraRestartRef.current('start-partial');
          }
        }
      }
    } finally {
      setIsStartingCamera(false);
    }

    isMonitoringRef.current = true;
    setIsMonitoring(true);

    const prevSid = attentionSessionIdRef.current;
    attentionSessionIdRef.current = null;
    if (prevSid) {
      stopAttentionSession(prevSid).catch(() => {});
    }
    monitorSessionRef.current += 1;
    // 检测间隔完全由用户在「监控设置」中手动设定，启动时不做任何自动重置
    message.success(sourceMode === 'rtsp' ? 'RTSP 网络摄像头监控已启动' : '实时监控已启动');

    const logMonitorHealth = (label: string) => {
      debugLog('H6', `CameraMonitor:health:${label}`, 'monitor heartbeat', {
        monitoring: isMonitoringRef.current,
        cameraReady: isCameraReadyRef.current,
        sourceMode: sourceModeRef.current,
        trackLive: streamRef.current?.getVideoTracks().some((t) => t.readyState === 'live') ?? false,
        videoWidth: videoRef.current?.videoWidth ?? 0,
        hasSrcObject: Boolean(videoRef.current?.srcObject),
        requestInFlight: requestInFlightRef.current,
      }, 'post-fix');
    };
    window.setTimeout(() => logMonitorHealth('3s'), 3000);
    window.setTimeout(() => logMonitorHealth('15s'), 15000);

    void checkBackendHealth();

    window.setTimeout(() => {
      if (isMonitoringRef.current) {
        void sendFrameToBackend();
      }
    }, 120);
  };

  const handleRefresh = async () => {
    if (!isMonitoring) return;
    if (sourceModeRef.current === 'rtsp') {
      message.loading({ content: '正在重连 RTSP...', key: 'refresh' });
      setIsStartingCamera(true);
      try {
        const classIdForRefresh = selectedClassId || classes[0]?.id || '';
        await startRtsp({
          classroomId: classIdForRefresh || null,
          sessionId: attentionSessionIdRef.current,
          persist: !!(autoRecord && classIdForRefresh),
          monitorSessionId: monitorSessionRef.current,
          rtspUrl: rtspUrlInput.trim() || undefined,
        });
        setRtspStreamSrc(getRtspStreamUrl(classIdForRefresh || undefined, Date.now()));
        prevRtspClassRef.current = classIdForRefresh || '';
        message.success({ content: 'RTSP 已重连', key: 'refresh' });
        setLastError('');
      } catch (err: any) {
        message.error({ content: `重连失败: ${formatRequestError(err)}`, key: 'refresh' });
      } finally {
        setIsStartingCamera(false);
      }
      return;
    }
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
        if (sourceModeRef.current === 'rtsp') return;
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
      setRtspStateLabel('');
      setRtspStreamSrc('');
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

      if (videoFpsRafRef.current) {
        cancelAnimationFrame(videoFpsRafRef.current);
        videoFpsRafRef.current = null;
      }
      setFps(0);
      cameraReconnectAttemptsRef.current = 0;
      lastVideoFrameAtRef.current = 0;

      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }

      if (sourceModeRef.current === 'rtsp') {
        void stopRtsp(selectedClassIdRef.current || undefined).catch((e) => {
          console.warn('[CameraMonitor] stopRtsp error:', e);
        });
        prevRtspClassRef.current = '';
      }
      stopCamera();
      isCameraReadyRef.current = false;
      setIsCameraReady(false);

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
      void stopRtsp(selectedClassIdRef.current || undefined).catch(() => {});
    }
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
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="隐私提示"
        description="本课堂使用摄像头进行课堂专注度分析，仅保存特征值与统计结果，不保存原始图像；学生可在学生端「我的」查看说明并确认同意。"
      />
      <Card style={{ marginBottom: 24, ...glassCardStyle }} styles={{ body: glassBodyStyle }}>
        <Row align="middle" justify="space-between">
          <Col>
            <Space size={16} wrap>
              <Segmented
                disabled={isMonitoring}
                value={sourceMode}
                onChange={(v) => setSourceMode(v as 'local' | 'rtsp')}
                options={[
                  { label: '本机摄像头', value: 'local', icon: <CameraOutlined /> },
                  { label: '网络摄像头', value: 'rtsp', icon: <CloudServerOutlined /> },
                ]}
              />
              {sourceMode === 'local' && (
                <Select
                  placeholder="默认摄像头"
                  style={{ width: 240 }}
                  value={selectedDeviceId || undefined}
                  onChange={handleSelectDevice}
                  allowClear
                  options={videoDevices.map((d, i) => ({
                    value: d.deviceId,
                    label: `${d.label || `摄像头 ${i + 1}`}${isVirtualCameraLabel(d.label) ? '（虚拟）' : ''}`,
                  }))}
                />
              )}
              <Select
                placeholder="选择班级（可选）"
                style={{ width: 200 }}
                value={selectedClassId}
                onChange={setSelectedClassId}
                allowClear
                options={classes.map((c) => ({ value: c.id, label: c.name }))}
              />
              {boundCourseName && (
                <Tag color="green">
                  已绑定课表：{boundCourseName}
                  {boundCourseDate ? `（${boundCourseDate}）` : ''}
                </Tag>
              )}
              {!isMonitoring ? (
                <Button
                  type="primary"
                  icon={<PlayCircleOutlined />}
                  onClick={startMonitoring}
                  loading={isStartingCamera}
                  disabled={isStartingCamera}
                  style={primaryButtonStyle}
                >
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
            {sourceMode === 'rtsp' && (
              <div style={{ marginTop: 12, maxWidth: 720 }}>
                <Input.Password
                  disabled={isMonitoring}
                  value={rtspUrlInput}
                  onChange={(e) => setRtspUrlInput(e.target.value)}
                  placeholder={
                    rtspConfigured
                      ? `留空则使用服务器默认：${rtspMaskedDefault || '已配置'}`
                      : 'rtsp://admin:验证码@摄像头IP:554/h264/ch1/main/av_stream'
                  }
                  visibilityToggle
                />
                <Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
                  萤石需先在 App 开启局域网 RTSP；卡顿可把路径中的 main 换成 sub。
                  {rtspStateLabel ? ` 当前状态：${rtspStateLabel}` : ''}
                </Text>
              </div>
            )}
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
                  <Tag
                    style={{ cursor: 'pointer', userSelect: 'none' }}
                    color={showFps ? 'blue' : 'default'}
                    onClick={() => setShowFps((v) => !v)}
                    title="点击开启/关闭帧率显示"
                  >
                    帧率
                  </Tag>
                  {showFps && (
                    <>
                      <Tag color="blue">{fps} FPS</Tag>
                      {fps > 0 && (
                        <Tag color={fps >= 15 ? 'green' : fps >= 10 ? 'orange' : 'red'}>
                          {fps >= 15 ? '流畅' : fps >= 10 ? '正常' : '卡顿'}
                        </Tag>
                      )}
                    </>
                  )}
                  {detecting && <Tag icon={<ScanOutlined />} color="cyan">检测中...</Tag>}
                </>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      <Row gutter={16}>
        <Col xs={24} md={16}>
          <Card
            style={glassCardStyle}
            styles={{ body: glassBodyStyle }}
            title={
              <Space>
                <VideoCameraOutlined />
                <span>{sourceMode === 'rtsp' ? '网络摄像头画面' : '实时摄像头画面'}</span>
                {isMonitoring && <Tag color="red" icon={<ScanOutlined />}>AI 检测中</Tag>}
                {sourceMode === 'rtsp' && isMonitoring && rtspStateLabel && (
                  <Tag color={rtspStateLabel === 'running' ? 'green' : rtspStateLabel === 'error' ? 'red' : 'blue'}>
                    RTSP {rtspStateLabel}
                  </Tag>
                )}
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
              {sourceMode === 'rtsp' ? (
                <img
                  ref={rtspImgRef}
                  src={rtspStreamSrc || undefined}
                  alt="RTSP preview"
                  onLoad={() => {
                    const img = rtspImgRef.current;
                    if (img && img.naturalWidth > 0) {
                      captureSizeRef.current = {
                        width: img.naturalWidth,
                        height: img.naturalHeight,
                      };
                      if (!isCameraReadyRef.current) {
                        isCameraReadyRef.current = true;
                        setIsCameraReady(true);
                      }
                    }
                  }}
                  onError={() => {
                    /* stream may 404/abort on stop; ready fallback timer handles stale state */
                  }}
                  style={{
                    position: 'relative',
                    zIndex: 1,
                    width: '100%',
                    height: '100%',
                    objectFit: 'cover',
                    display: rtspStreamSrc ? 'block' : 'none',
                  }}
                />
              ) : (
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  style={{
                    position: 'relative',
                    zIndex: 1,
                    width: '100%',
                    height: '100%',
                    objectFit: 'cover',
                    transform: 'scaleX(-1)',
                  }}
                />
              )}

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
                    zIndex: 2,
                  }}
                >
                  <CameraOutlined style={{ fontSize: 64, color: lastError ? '#ff7875' : '#4a4a6a' }} />
                  <Text style={{ color: lastError ? '#ffccc7' : '#888', fontSize: 15 }}>
                    {lastError
                      ? '摄像头未就绪'
                      : sourceMode === 'rtsp'
                        ? '点击「开始监控」拉取网络摄像头画面'
                        : '点击「开始监控」启动摄像头'}
                  </Text>
                  <Text type="secondary" style={{ fontSize: 13, maxWidth: 520, textAlign: 'center' }}>
                    {lastError
                      ? lastError
                      : sourceMode === 'rtsp'
                        ? '后端拉流分析，预览为 JPEG 快照'
                        : '支持实时人脸检测与专注度分析'}
                  </Text>
                  {lastError && (
                    <Button
                      type="primary"
                      icon={<ReloadOutlined />}
                      loading={isStartingCamera}
                      onClick={() => {
                        setLastError('');
                        void startMonitoring();
                      }}
                    >
                      重试启动摄像头
                    </Button>
                  )}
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
                  <Text style={{ color: '#aaa', fontSize: 15 }}>
                    {sourceMode === 'rtsp' ? '正在连接网络摄像头...' : '正在启动摄像头...'}
                  </Text>
                  <Text type="secondary" style={{ fontSize: 13, color: '#888' }}>
                    {sourceMode === 'rtsp'
                      ? '后端正在拉流，请稍候'
                      : '请在浏览器弹窗中允许摄像头权限'}
                  </Text>
                </div>
              )}

              {isMonitoring && !isCameraReady && !isStartingCamera && (videoTrackLive || sourceMode === 'rtsp') && (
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
                    backgroundColor: 'rgba(26,26,46,0.55)',
                    flexDirection: 'column',
                    gap: 12,
                    zIndex: 5,
                  }}
                >
                  <Spin size="large" />
                  <Text style={{ color: '#ddd', fontSize: 15 }}>
                    {sourceMode === 'rtsp' ? '正在等待 RTSP 首帧…' : '正在加载摄像头画面…'}
                  </Text>
                  {sourceMode === 'rtsp' && lastError && (
                    <Text type="secondary" style={{ fontSize: 12, color: '#ffccc7' }}>{lastError}</Text>
                  )}
                </div>
              )}

              {isMonitoring && !isCameraReady && !isStartingCamera && !videoTrackLive && sourceMode !== 'rtsp' && (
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

              <canvas
                ref={overlayCanvasRef}
                style={{
                  position: 'absolute',
                  top: 0,
                  left: 0,
                  width: '100%',
                  height: '100%',
                  pointerEvents: 'none',
                  zIndex: 6,
                }}
              />

              {showFps && isMonitoring && isCameraReady && (
                <div
                  style={{
                    position: 'absolute',
                    top: 10,
                    left: 10,
                    zIndex: 7,
                    pointerEvents: 'none',
                    background: 'rgba(0,0,0,0.72)',
                    color: '#fff',
                    padding: '6px 12px',
                    borderRadius: 8,
                    fontSize: 13,
                    fontWeight: 700,
                    fontFamily: 'ui-monospace, monospace',
                  }}
                >
                  {fps} FPS
                </div>
              )}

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

              {lastError && !detecting && (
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
                  zIndex: 6,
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
                  <Col xs={12} md={6}>
                    <Card size="small" style={glassCardStyle} styles={{ body: glassBodyStyle }}>
                      <Statistic title="检测人数" value={stats.totalFaces} prefix={<TeamOutlined />} />
                    </Card>
                  </Col>
                  <Col xs={12} md={6}>
                    <Card size="small" style={glassCardStyle} styles={{ body: glassBodyStyle }}>
                      <Statistic
                        title="高专注"
                        value={stats.highAttention}
                        valueStyle={{ color: '#52c41a' }}
                        prefix={<CheckCircleOutlined />}
                      />
                    </Card>
                  </Col>
                  <Col xs={12} md={6}>
                    <Card size="small" style={glassCardStyle} styles={{ body: glassBodyStyle }}>
                      <Statistic
                        title="中专注"
                        value={stats.mediumAttention}
                        valueStyle={{ color: '#faad14' }}
                        prefix={<EyeOutlined />}
                      />
                    </Card>
                  </Col>
                  <Col xs={12} md={6}>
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

        <Col xs={24} md={8}>
          <Tabs
            activeKey={sideTab}
            onChange={(key) => setSideTab(key as 'results' | 'trend')}
            items={[
              { key: 'results', label: `检测结果 (${stats.totalFaces})` },
              { key: 'trend', label: '专注度趋势' },
            ]}
            style={{ marginBottom: 8 }}
          />

          {sideTab === 'trend' && (
          <Card title="专注度趋势" size="small" style={{ marginBottom: 16, ...glassCardStyle }} styles={{ body: glassBodyStyle }}>
            <div style={{ height: 180 }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={200} minHeight={180}>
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
          )}

          {sideTab === 'results' && (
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
                            {' '}| 姿态: {getPostureText(face.postureType)}
                          </Text>
                          <Text type="secondary">
                            置信度: {(face.confidence * 100).toFixed(0)}% | 分数: {face.attentionScore.toFixed(2)}
                            {face.primaryReason ? ` | 主因: ${face.primaryReason}` : ''}
                          </Text>
                          {face.scoreBreakdown && (
                            <Popover
                              trigger="click"
                              placement="leftTop"
                              title={`得分分解 · ${face.name}`}
                              content={
                                <div style={{ minWidth: 270, fontSize: 12 }}>
                                  <div style={breakdownRowStyle}>
                                    <span>基准分</span>
                                    <b>{(face.scoreBreakdown.baseScore ?? 0).toFixed(2)}</b>
                                  </div>
                                  {face.scoreBreakdown.items
                                    .filter((item) => item.key !== 'base')
                                    .map((item) => (
                                      <div key={item.key} style={breakdownRowStyle}>
                                        <span>
                                          {item.label}
                                          {item.detail && (
                                            <Text type="secondary" style={{ fontSize: 10, marginLeft: 4 }}>
                                              {item.detail}
                                            </Text>
                                          )}
                                        </span>
                                        <span
                                          style={{
                                            color: typeof item.value === 'number'
                                              ? (item.value < 0 ? '#ff4d4f' : item.value > 0 ? '#52c41a' : '#666')
                                              : '#666',
                                          }}
                                        >
                                          {formatBreakdownValue(item.value)}
                                        </span>
                                      </div>
                                    ))}
                                  {face.scoreBreakdown.caps.map((cap) => (
                                    <div key={cap.key} style={breakdownRowStyle}>
                                      <span>{cap.label}</span>
                                      <span style={{ color: cap.mode === 'floor' ? '#52c41a' : '#fa541c' }}>
                                        {cap.mode === 'floor' ? '≥ ' : cap.mode === 'cap' ? '≤ ' : ''}
                                        {cap.value != null ? cap.value.toFixed(2) : '—'}
                                        {cap.mode ? '' : cap.before != null ? ` (原 ${cap.before.toFixed(2)})` : ''}
                                      </span>
                                    </div>
                                  ))}
                                  <div style={{ borderTop: '1px solid #f0f0f0', margin: '6px 0' }} />
                                  <div style={breakdownRowStyle}>
                                    <b>最终得分</b>
                                    <b style={{ color: getAttentionColor(face.attentionLevel) }}>
                                      {(face.scoreBreakdown.finalScore ?? face.attentionScore).toFixed(2)}
                                    </b>
                                  </div>
                                  {face.scoreBreakdown.primaryReason && (
                                    <div style={{ color: '#8c8c8c', marginTop: 4 }}>
                                      主因：{face.scoreBreakdown.primaryReason}
                                    </div>
                                  )}
                                </div>
                              }
                            >
                              <Button
                                type="link"
                                size="small"
                                style={{ padding: 0, height: 'auto', fontSize: 11 }}
                              >
                                查看得分分解
                              </Button>
                            </Popover>
                          )}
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
          )}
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
              onChange={(v) => {
                setDetectionInterval(v);
              }}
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
