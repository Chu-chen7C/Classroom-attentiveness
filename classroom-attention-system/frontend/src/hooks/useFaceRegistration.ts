import { useState, useRef, useCallback, useEffect } from 'react';
import { message } from 'antd';
import { useFaceDetection, FaceDetectionResult } from './useFaceDetection';
import { registerFace } from '../services/student';

const CAPTURE_QUALITY = 0.92;
const MAX_SAMPLES = 8;
const AUTO_CAPTURE_INTERVAL = 800;
const AUTO_CAPTURE_COUNT = 6;

interface UseFaceRegistrationOptions {
  studentId: string | null;
  onSaveSuccess?: () => void;
  onError?: (error: Error) => void;
}

interface UseFaceRegistrationReturn {
  // 状态
  isCameraActive: boolean;
  isLoading: boolean;
  faceDetected: boolean;
  faceBoundingBox: { x: number; y: number; width: number; height: number } | null;
  capturedSamples: string[];
  captureProgress: number;
  isAutoCapturing: boolean;
  isSaving: boolean;

  // 方法
  videoRef: React.RefObject<HTMLVideoElement>;
  canvasRef: React.RefObject<HTMLCanvasElement>;
  overlayCanvasRef: React.RefObject<HTMLCanvasElement>;
  startCamera: () => Promise<void>;
  stopCamera: () => void;
  captureFrame: () => boolean;
  startAutoCapture: () => void;
  stopAutoCapture: () => void;
  clearSamples: () => void;
  saveSamples: () => Promise<boolean>;
}

export function useFaceRegistration(options: UseFaceRegistrationOptions): UseFaceRegistrationReturn {
  const { studentId, onSaveSuccess, onError } = options;

  // Refs
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const autoCaptureTimerRef = useRef<number | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const isCapturingRef = useRef(false);
  const lastResultRef = useRef<FaceDetectionResult>({
    faceDetected: false,
    boundingBox: null,
    score: 0,
  });

  // 状态
  const [isCameraActive, setIsCameraActive] = useState(false);
  const [capturedSamples, setCapturedSamples] = useState<string[]>([]);
  const [captureProgress, setCaptureProgress] = useState(0);
  const [isAutoCapturing, setIsAutoCapturing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  // 使用人脸检测Hook（后端检测）
  const {
    isLoading: isDetectionLoading,
    isDetecting,
    startDetection,
    stopDetection,
    lastResult,
  } = useFaceDetection({
    onFaceDetected: (result) => {
      // 同步更新 ref，避免闭包问题
      lastResultRef.current = result;
    },
    onError: (error) => {
      console.warn('人脸检测警告:', error.message);
    },
  });

  // 绘制检测框或提示信息
  const drawOverlay = useCallback((result: FaceDetectionResult) => {
    const canvas = overlayCanvasRef.current;
    const video = videoRef.current;
    if (!canvas || !video) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // 让 overlay canvas 像素尺寸匹配“显示尺寸 * DPR”，避免缩放导致的坐标误差/模糊。
    const displayWidth = video.clientWidth || 640;
    const displayHeight = video.clientHeight || 480;
    const dpr = window.devicePixelRatio || 1;
    const pxW = Math.max(1, Math.round(displayWidth * dpr));
    const pxH = Math.max(1, Math.round(displayHeight * dpr));
    if (canvas.width !== pxW || canvas.height !== pxH) {
      canvas.width = pxW;
      canvas.height = pxH;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // 清空画布
    ctx.clearRect(0, 0, displayWidth, displayHeight);

    if (!isDetecting && isCameraActive) {
      // 正在初始化检测
      ctx.font = '14px sans-serif';
      ctx.fillStyle = '#1890ff';
      ctx.fillText('正在连接人脸检测服务...', 10, 30);
      return;
    }

    if (result.faceDetected && result.boundingBox) {
      const { x, y, width, height } = result.boundingBox;

      // 将“相对视频帧(0-1)”的 bbox 映射到当前显示区域。
      // 注意：video 用 objectFit=contain，实际内容可能 letterbox，需要按内容区域计算偏移。
      const vw = video.videoWidth || 640;
      const vh = video.videoHeight || 480;
      const scale = Math.min(displayWidth / vw, displayHeight / vh);
      const contentW = vw * scale;
      const contentH = vh * scale;
      const offsetX = (displayWidth - contentW) / 2;
      const offsetY = (displayHeight - contentH) / 2;

      const rx = offsetX + x * contentW;
      const ry = offsetY + y * contentH;
      const rw = width * contentW;
      const rh = height * contentH;
      const mirroredX = offsetX + (contentW - (rx - offsetX) - rw);

      // 绘制检测框
      ctx.strokeStyle = '#52c41a';
      ctx.lineWidth = 3;
      ctx.setLineDash([6, 3]);
      // 视频元素在页面上做了镜像（scaleX(-1)），叠加层为了保证文字正常显示不做镜像。
      // 因此这里需要对 x 坐标做一次镜像换算，让检测框与视频画面对齐。
      ctx.strokeRect(mirroredX, ry, rw, rh);

      // 填充背景
      ctx.fillStyle = 'rgba(82, 196, 26, 0.15)';
      ctx.fillRect(mirroredX, ry, rw, rh);

      // 绘制标签
      ctx.setLineDash([]);
      ctx.font = 'bold 14px sans-serif';
      ctx.fillStyle = '#52c41a';
      ctx.fillText(`人脸已检测 (${(result.score * 100).toFixed(0)}%)`, mirroredX + 4, ry - 8);
    } else if (isDetecting) {
      // 有检测但未检测到人脸
      ctx.font = '14px sans-serif';
      ctx.fillStyle = '#faad14';
      ctx.fillText('未检测到人脸，请正对摄像头', 10, 30);
    }
  }, [isDetecting, isCameraActive]);

  // 监听检测结果并绘制
  useEffect(() => {
    if (isCameraActive) {
      drawOverlay(lastResult);
    }
  }, [lastResult, drawOverlay, isCameraActive]);

  // 启动摄像头
  const startCamera = useCallback(async () => {
    if (!studentId) {
      message.warning('请先选择学生');
      return;
    }
    if (isCameraActive) return;

    abortControllerRef.current?.abort();
    abortControllerRef.current = new AbortController();

    try {
      const constraints = {
        video: {
          width: { ideal: 1280, min: 640 },
          height: { ideal: 720, min: 480 },
          facingMode: 'user',
          frameRate: { ideal: 30, min: 15 },
        },
      };

      const mediaStream = await navigator.mediaDevices.getUserMedia(constraints);

      if (abortControllerRef.current?.signal.aborted) {
        mediaStream.getTracks().forEach((track) => track.stop());
        return;
      }

      streamRef.current = mediaStream;

      // 关键：先把 isCameraActive 置为 true，确保 <video ref={videoRef} /> 被渲染出来
      // 否则会出现摄像头已打开但页面没有画面的“死锁”状态。
      setIsCameraActive(true);
      setCapturedSamples([]);
      setCaptureProgress(0);

      // 等待下一帧让 React 完成渲染，videoRef.current 可用
      const waitForVideoEl = async () => {
        for (let i = 0; i < 30; i++) {
          if (abortControllerRef.current?.signal.aborted) return null;
          if (videoRef.current) return videoRef.current;
          await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        }
        return null;
      };

      const videoEl = await waitForVideoEl();
      if (!videoEl) {
        // video 元素未就绪，直接停止流避免摄像头“亮着但无画面”
        mediaStream.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
        setIsCameraActive(false);
        message.error('页面初始化视频组件失败，请刷新后重试');
        return;
      }

      videoEl.srcObject = mediaStream;
      await videoEl.play();

      // 启动后端人脸检测
      await startDetection(videoEl);

      // 绘制初始状态
      drawOverlay(lastResult);
    } catch (err: any) {
      console.error('启动摄像头失败:', err);
      let errMsg = '无法访问摄像头';
      if (err.name === 'NotAllowedError') {
        errMsg = '摄像头权限被拒绝，请在浏览器设置中允许';
      } else if (err.name === 'NotFoundError') {
        errMsg = '未检测到摄像头设备';
      }
      message.error(errMsg);
      // 如果已经打开了流但后续失败，确保回收资源并复位 UI
      try {
        if (streamRef.current) streamRef.current.getTracks().forEach((t) => t.stop());
      } catch {
        // ignore
      }
      streamRef.current = null;
      setIsCameraActive(false);
      onError?.(err);
    }
  }, [studentId, startDetection, drawOverlay, onError, lastResult]);

  // 停止摄像头
  const stopCamera = useCallback(() => {
    // 停止自动采集
    if (autoCaptureTimerRef.current) {
      clearInterval(autoCaptureTimerRef.current);
      autoCaptureTimerRef.current = null;
    }

    // 取消进行中的任务
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;

    // 停止人脸检测
    stopDetection();

    // 停止媒体流
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }

    // 清空视频源
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }

    // 清空画布
    const overlayCanvas = overlayCanvasRef.current;
    if (overlayCanvas) {
      const ctx = overlayCanvas.getContext('2d');
      if (ctx) {
        ctx.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);
      }
    }

    setIsCameraActive(false);
    setIsAutoCapturing(false);
    setCaptureProgress(0);
  }, [stopDetection]);

  // 采集单帧
  const captureFrame = useCallback((): boolean => {
    if (isCapturingRef.current) return false;

    // 使用 ref 获取最新检测结果，避免闭包问题
    if (!lastResultRef.current.faceDetected) {
      message.warning('未检测到人脸，请调整位置后重试');
      return false;
    }

    isCapturingRef.current = true;

    try {
      const video = videoRef.current;
      const canvas = canvasRef.current;
      if (!video || !canvas) return false;

      const ctx = canvas.getContext('2d');
      if (!ctx) return false;

      const vw = video.videoWidth || 640;
      const vh = video.videoHeight || 480;
      const targetWidth = Math.min(vw, 800);
      const scale = targetWidth / vw;

      canvas.width = targetWidth;
      canvas.height = Math.round(vh * scale);
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

      const imageDataUrl = canvas.toDataURL('image/jpeg', CAPTURE_QUALITY);

      setCapturedSamples((prev) => {
        if (prev.length >= MAX_SAMPLES) return prev;
        return [...prev, imageDataUrl];
      });

      return true;
    } finally {
      isCapturingRef.current = false;
    }
  }, []);

  // 停止自动采集
  const stopAutoCapture = useCallback(() => {
    if (autoCaptureTimerRef.current) {
      clearInterval(autoCaptureTimerRef.current);
      autoCaptureTimerRef.current = null;
    }
    setIsAutoCapturing(false);
    setCaptureProgress(0);
  }, []);

  // 开始自动采集
  const startAutoCapture = useCallback(() => {
    if (isAutoCapturing) return;

    // 使用 ref 获取最新检测结果
    if (!lastResultRef.current.faceDetected) {
      message.warning('请先正对摄像头，确保人脸可见后再采集');
      return;
    }

    setIsAutoCapturing(true);
    setCapturedSamples([]);
    setCaptureProgress(0);

    let captured = 0;
    let skipCount = 0;

    autoCaptureTimerRef.current = window.setInterval(() => {
      // 使用 ref 获取最新检测结果
      if (!lastResultRef.current.faceDetected) {
        skipCount++;
        if (skipCount > 20) {
          message.warning('长时间未检测到人脸，自动采集已停止');
          stopAutoCapture();
        }
        return;
      }

      skipCount = 0;

      if (captureFrame()) {
        captured++;
        setCaptureProgress(Math.round((captured / AUTO_CAPTURE_COUNT) * 100));

        if (captured >= AUTO_CAPTURE_COUNT) {
          message.success(`自动采集完成，共采集 ${captured} 张样本`);
          stopAutoCapture();
        }
      }
    }, AUTO_CAPTURE_INTERVAL);
  }, [isAutoCapturing, captureFrame, stopAutoCapture]);

  // 清空样本
  const clearSamples = useCallback(() => {
    setCapturedSamples([]);
    setCaptureProgress(0);
  }, []);

  // 保存样本
  const saveSamples = useCallback(async (): Promise<boolean> => {
    if (!studentId) {
      message.warning('请先选择学生');
      return false;
    }
    if (capturedSamples.length === 0) {
      message.warning('请先采集人脸样本');
      return false;
    }

    setIsSaving(true);

    try {
      await registerFace(studentId, capturedSamples, { timeoutMs: 120000 });
      message.success('人脸录入成功');
      setCapturedSamples([]);
      onSaveSuccess?.();
      return true;
    } catch (err: any) {
      message.error(err?.error || err?.message || '网络错误，请稍后重试');
      onError?.(err);
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [studentId, capturedSamples, onSaveSuccess, onError]);

  // 组件卸载时清理
  useEffect(() => {
    return () => {
      stopCamera();
    };
  }, [stopCamera]);

  return {
    // 状态
    isCameraActive,
    isLoading: isDetectionLoading,
    faceDetected: lastResult.faceDetected,
    faceBoundingBox: lastResult.boundingBox,
    capturedSamples,
    captureProgress,
    isAutoCapturing,
    isSaving,

    // Refs
    videoRef,
    canvasRef,
    overlayCanvasRef,

    // 方法
    startCamera,
    stopCamera,
    captureFrame,
    startAutoCapture,
    stopAutoCapture,
    clearSamples,
    saveSamples,
  };
}
