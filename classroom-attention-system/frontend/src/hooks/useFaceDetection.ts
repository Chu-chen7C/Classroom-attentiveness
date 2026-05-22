import { useState, useRef, useCallback, useEffect } from 'react';
import { message } from 'antd';
import { api } from '../services/api';

export interface FaceDetectionResult {
  faceDetected: boolean;
  boundingBox: { x: number; y: number; width: number; height: number } | null;
  score: number;
}

interface UseFaceDetectionOptions {
  onFaceDetected?: (result: FaceDetectionResult) => void;
  onError?: (error: Error) => void;
}

// 检测间隔（毫秒）
const DETECTION_INTERVAL = 300;

export function useFaceDetection(options: UseFaceDetectionOptions = {}) {
  const [isLoading, setIsLoading] = useState(false);
  const [isDetecting, setIsDetecting] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [lastResult, setLastResult] = useState<FaceDetectionResult>({
    faceDetected: false,
    boundingBox: null,
    score: 0,
  });

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const detectTimerRef = useRef<number | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const isProcessingRef = useRef(false);

  // 调用后端检测接口
  const detectFaceFromVideo = useCallback(async (): Promise<FaceDetectionResult> => {
    const video = videoRef.current;
    if (!video || video.readyState < 2) {
      return { faceDetected: false, boundingBox: null, score: 0 };
    }

    try {
      // 从视频帧捕获图像
      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d');
      if (!ctx) return { faceDetected: false, boundingBox: null, score: 0 };

      // 使用较小尺寸以提高性能
      const scale = Math.min(1, 320 / video.videoWidth);
      canvas.width = video.videoWidth * scale;
      canvas.height = video.videoHeight * scale;
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

      const imageDataUrl = canvas.toDataURL('image/jpeg', 0.7);

      const data = await api.post<any>('/face/detect', { image: imageDataUrl });

      if (data.faces && data.faces.length > 0) {
        const face = data.faces[0];
        // 后端返回的是“发送给后端的图片像素坐标”，这里统一转换成 0-1 的相对坐标（相对于原始视频帧）。
        // 这样前端绘制时只需要按当前显示区域映射（并处理 objectFit=contain 的 letterbox）。
        const w = Math.max(1, canvas.width);
        const h = Math.max(1, canvas.height);
        return {
          faceDetected: true,
          boundingBox: {
            x: Number(face.x) / w,
            y: Number(face.y) / h,
            width: Number(face.width) / w,
            height: Number(face.height) / h,
          },
          score: face.confidence || 0.9,
        };
      }

      return { faceDetected: false, boundingBox: null, score: 0 };

    } catch (err) {
      console.warn('[FaceDetection] 检测请求异常:', err);
      return { faceDetected: false, boundingBox: null, score: 0 };
    }
  }, []);

  // 启动检测循环
  const startDetection = useCallback(async (videoElement: HTMLVideoElement) => {
    videoRef.current = videoElement;

    abortControllerRef.current?.abort();
    abortControllerRef.current = new AbortController();

    setIsDetecting(true);

    const detectLoop = async () => {
      if (abortControllerRef.current?.signal.aborted) return;
      if (isProcessingRef.current) {
        detectTimerRef.current = window.setTimeout(detectLoop, DETECTION_INTERVAL);
        return;
      }

      isProcessingRef.current = true;

      try {
        const result = await detectFaceFromVideo();
        if (!abortControllerRef.current?.signal.aborted) {
          setLastResult(result);
          options.onFaceDetected?.(result);
        }
      } catch (e) {
        // ignore
      } finally {
        isProcessingRef.current = false;
      }

      if (!abortControllerRef.current?.signal.aborted) {
        detectTimerRef.current = window.setTimeout(detectLoop, DETECTION_INTERVAL);
      }
    };

    detectLoop();

  }, [detectFaceFromVideo, options]);

  // 停止检测
  const stopDetection = useCallback(() => {
    console.log('[FaceDetection] 停止检测...');
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;

    if (detectTimerRef.current) {
      clearTimeout(detectTimerRef.current);
      detectTimerRef.current = null;
    }

    setIsDetecting(false);
    setLastResult({
      faceDetected: false,
      boundingBox: null,
      score: 0,
    });
  }, []);

  // 清理资源
  const cleanup = useCallback(() => {
    stopDetection();
    videoRef.current = null;
  }, [stopDetection]);

  // 组件卸载时清理
  useEffect(() => {
    return () => {
      cleanup();
    };
  }, [cleanup]);

  return {
    isLoading,
    isDetecting,
    error,
    lastResult,
    startDetection,
    stopDetection,
    cleanup,
  };
}
