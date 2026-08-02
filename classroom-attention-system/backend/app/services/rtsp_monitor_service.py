"""Backend RTSP pull worker for network cameras (e.g. Ezviz)."""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any, Dict, Optional
from urllib.parse import quote

import cv2
import numpy as np

from app.config import Config
from app.services.face_service import process_frame_for_monitoring
from app.services.monitor.analyze_lock import monitor_analyze_lock
from app.services.monitor.students_cache import get_cached_students_for_classroom
from app.services.monitor_persist import persist_monitoring_frame

logger = logging.getLogger('RtspMonitor')

_URL_USERINFO_RE = re.compile(
    r'^(?P<scheme>[a-zA-Z][a-zA-Z0-9+.-]*://)(?P<user>[^:@/]+)(?::(?P<password>[^@/]*))?@(?P<rest>.+)$'
)


def mask_rtsp_url(url: str) -> str:
    """Mask password in rtsp://user:pass@host/... for API responses."""
    if not url:
        return ''
    m = _URL_USERINFO_RE.match(url.strip())
    if not m:
        return url
    user = m.group('user')
    rest = m.group('rest')
    return f"{m.group('scheme')}{user}:***@{rest}"


def _encode_rtsp_url_for_opencv(url: str) -> str:
    """
    OpenCV/FFmpeg can fail on passwords with special characters.
    Percent-encode userinfo while leaving the rest of the URL intact.
    """
    raw = (url or '').strip()
    if not raw:
        return raw
    m = _URL_USERINFO_RE.match(raw)
    if not m:
        return raw
    user = quote(m.group('user') or '', safe='')
    password = m.group('password')
    if password is None:
        return f"{m.group('scheme')}{user}@{m.group('rest')}"
    return f"{m.group('scheme')}{user}:{quote(password, safe='')}@{m.group('rest')}"


def _ensure_ffmpeg_rtsp_options(transport: str = 'tcp') -> None:
    """OpenCV reads this env at VideoCapture construction time."""
    transport = (transport or 'tcp').strip().lower()
    if transport not in ('tcp', 'udp'):
        transport = 'tcp'
    # Keep options compact; nobuffer reduces latency for live classroom preview.
    os.environ['OPENCV_FFMPEG_CAPTURE_OPTIONS'] = (
        f'rtsp_transport;{transport}|fflags;nobuffer|max_delay;500000|stimeout;5000000'
    )


class RtspMonitorWorker:
    def __init__(self):
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cap: Optional[cv2.VideoCapture] = None

        self._state = 'idle'  # idle|connecting|running|error
        self._error = ''
        self._rtsp_url = ''
        self._classroom_id: Optional[int] = None
        self._session_id: Optional[str] = None
        self._persist = False
        self._monitor_session_id: Optional[str] = None

        self._frame_w = 0
        self._frame_h = 0
        self._last_analyze_ts = 0.0
        self._started_at = 0.0
        self._analyze_count = 0

        self._snapshot_jpeg: Optional[bytes] = None
        self._latest_result: Dict[str, Any] = {
            'faces': [],
            'totalFaces': 0,
            'avgAttentionScore': 0,
            'highAttentionRate': 0,
            'mediumAttentionRate': 0,
            'lowAttentionRate': 0,
        }

    def start(
        self,
        rtsp_url: str,
        classroom_id: Optional[int] = None,
        session_id: Optional[str] = None,
        persist: bool = False,
        monitor_session_id: Optional[str] = None,
        wait_first_frame_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        url = (rtsp_url or '').strip()
        if not url:
            raise ValueError('RTSP 地址为空')
        if not url.lower().startswith('rtsp://'):
            raise ValueError('RTSP 地址必须以 rtsp:// 开头')

        self.stop(wait=True)

        with self._lock:
            self._stop_event.clear()
            self._rtsp_url = url
            self._classroom_id = int(classroom_id) if classroom_id is not None else None
            self._session_id = session_id or None
            self._persist = bool(persist)
            self._monitor_session_id = (
                str(monitor_session_id) if monitor_session_id is not None else None
            )
            self._state = 'connecting'
            self._error = ''
            self._frame_w = 0
            self._frame_h = 0
            self._last_analyze_ts = 0.0
            self._started_at = time.time()
            self._analyze_count = 0
            self._snapshot_jpeg = None
            self._latest_result = {
                'faces': [],
                'totalFaces': 0,
                'avgAttentionScore': 0,
                'highAttentionRate': 0,
                'mediumAttentionRate': 0,
                'lowAttentionRate': 0,
            }
            self._thread = threading.Thread(
                target=self._run_loop,
                name='RtspMonitorWorker',
                daemon=True,
            )
            self._thread.start()

        timeout = wait_first_frame_sec
        if timeout is None:
            timeout = float(getattr(Config, 'CAMERA_RTSP_CONNECT_TIMEOUT_SEC', 12) or 12)
        timeout = max(3.0, float(timeout))
        deadline = time.time() + timeout
        last_error = ''
        while time.time() < deadline and not self._stop_event.is_set():
            st = self.status()
            if st.get('hasSnapshot') and st.get('state') == 'running':
                return st
            if st.get('error'):
                last_error = str(st.get('error') or '')
            time.sleep(0.25)

        st = self.status()
        if st.get('hasSnapshot'):
            return st

        tip = (
            last_error
            or st.get('error')
            or '连接超时：未能读取到画面'
        )
        tip = (
            f'{tip}。请确认：1) 萤石 App 已开局域网 RTSP；'
            f'2) 验证码/IP 正确；3) 电脑与摄像头同一局域网；'
            f'4) 先用 VLC 打开同一地址验证。当前: {mask_rtsp_url(url)}'
        )
        self.stop(wait=True)
        raise RuntimeError(tip)

    def stop(self, wait: bool = True) -> Dict[str, Any]:
        thread = None
        with self._lock:
            self._stop_event.set()
            thread = self._thread
            self._thread = None
        if wait and thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=8.0)
        with self._lock:
            self._release_capture()
            if self._state != 'idle':
                self._state = 'idle'
            # keep last error for UI when stop due to start failure; clear on normal stop
            if wait:
                pass
        return self.status()

    def update_runtime(
        self,
        *,
        classroom_id: Optional[int] = None,
        session_id: Optional[str] = None,
        persist: Optional[bool] = None,
        monitor_session_id: Optional[str] = None,
    ) -> None:
        with self._lock:
            if classroom_id is not None:
                self._classroom_id = int(classroom_id)
            if session_id is not None:
                self._session_id = session_id or None
            if persist is not None:
                self._persist = bool(persist)
            if monitor_session_id is not None:
                self._monitor_session_id = str(monitor_session_id)

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'state': self._state,
                'error': self._error,
                'configured': bool(Config.CAMERA_RTSP_URL),
                'maskedUrl': mask_rtsp_url(self._rtsp_url or Config.CAMERA_RTSP_URL),
                'classroomId': self._classroom_id,
                'sessionId': self._session_id,
                'persist': self._persist,
                'monitorSessionId': self._monitor_session_id,
                'frameWidth': self._frame_w,
                'frameHeight': self._frame_h,
                'lastAnalyzeTs': self._last_analyze_ts,
                'startedAt': self._started_at,
                'analyzeCount': self._analyze_count,
                'hasSnapshot': bool(self._snapshot_jpeg),
                'analyzeIntervalMs': int(Config.CAMERA_RTSP_ANALYZE_INTERVAL_MS),
            }

    def latest_result(self) -> Dict[str, Any]:
        with self._lock:
            payload = dict(self._latest_result)
            payload['rtspState'] = self._state
            payload['rtspError'] = self._error
            payload['frameWidth'] = self._frame_w
            payload['frameHeight'] = self._frame_h
            return payload

    def snapshot_jpeg(self) -> Optional[bytes]:
        with self._lock:
            return self._snapshot_jpeg

    def _release_capture(self) -> None:
        cap = self._cap
        self._cap = None
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass

    def _open_capture(self, url: str, transport: str = 'tcp') -> cv2.VideoCapture:
        open_url = _encode_rtsp_url_for_opencv(url)
        _ensure_ffmpeg_rtsp_options(transport)
        logger.info('打开 RTSP (%s): %s', transport, mask_rtsp_url(url))
        try:
            cap = cv2.VideoCapture(open_url, cv2.CAP_FFMPEG)
        except Exception:
            cap = cv2.VideoCapture(open_url)
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        try:
            if hasattr(cv2, 'CAP_PROP_OPEN_TIMEOUT_MSEC'):
                cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000)
            if hasattr(cv2, 'CAP_PROP_READ_TIMEOUT_MSEC'):
                cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 8000)
        except Exception:
            pass
        return cap

    def _read_first_frame(self, cap: cv2.VideoCapture, timeout_sec: float = 8.0):
        """isOpened() 对 RTSP 不可靠，必须以读到首帧为准。"""
        deadline = time.time() + max(2.0, timeout_sec)
        while time.time() < deadline and not self._stop_event.is_set():
            ok = False
            frame = None
            try:
                ok, frame = cap.read()
            except Exception:
                ok = False
            if ok and frame is not None and getattr(frame, 'size', 0) > 0:
                return frame
            time.sleep(0.05)
        return None

    def _set_state(self, state: str, error: str = '') -> None:
        with self._lock:
            self._state = state
            self._error = error or ''

    def _store_snapshot(self, frame_bgr: np.ndarray) -> None:
        quality = max(30, min(95, int(Config.CAMERA_RTSP_PREVIEW_JPEG_QUALITY)))
        ok, buf = cv2.imencode('.jpg', frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            return
        jpeg = buf.tobytes()
        h, w = frame_bgr.shape[:2]
        with self._lock:
            self._snapshot_jpeg = jpeg
            self._frame_w = int(w)
            self._frame_h = int(h)

    def _analyze_frame(self, frame_bgr: np.ndarray) -> None:
        if not monitor_analyze_lock.acquire(blocking=False):
            return
        try:
            with self._lock:
                classroom_id = self._classroom_id
                session_id = self._session_id
                persist = self._persist
                monitor_session_id = self._monitor_session_id

            students_data = []
            if classroom_id is not None:
                try:
                    students_data = get_cached_students_for_classroom(int(classroom_id))
                except Exception as e:
                    logger.warning('RTSP 加载学生模板失败: %s', e)
                    students_data = []

            ok, buf = cv2.imencode(
                '.jpg',
                frame_bgr,
                [int(cv2.IMWRITE_JPEG_QUALITY), 85],
            )
            if not ok:
                return
            image_payload = buf.tobytes()
            result = process_frame_for_monitoring(
                image_payload,
                students_data,
                monitor_session_id=monitor_session_id,
            )

            if persist and classroom_id is not None:
                try:
                    result['persistStats'] = persist_monitoring_frame(
                        int(classroom_id),
                        session_id if session_id else None,
                        result.get('faces') or [],
                        require_session=False,
                        apply_throttle=True,
                    )
                except Exception as e:
                    logger.error('RTSP 监控入库失败: %s', e)
                    result['persistStats'] = {
                        'errors': [str(e)[:200]],
                        'behaviorRows': 0,
                        'attentionRows': 0,
                    }

            with self._lock:
                self._latest_result = result
                self._last_analyze_ts = time.time()
                self._analyze_count += 1
        except Exception as e:
            logger.error('RTSP 帧分析失败: %s', e)
            with self._lock:
                self._error = f'分析失败: {str(e)[:180]}'
        finally:
            monitor_analyze_lock.release()

    def _run_loop(self) -> None:
        reconnect_sec = max(1.0, float(Config.CAMERA_RTSP_RECONNECT_SEC))
        analyze_interval = max(200, int(Config.CAMERA_RTSP_ANALYZE_INTERVAL_MS)) / 1000.0
        preview_interval = min(0.25, max(0.08, analyze_interval / 2.0))
        last_preview = 0.0
        last_analyze = 0.0
        transports = ['tcp', 'udp']

        while not self._stop_event.is_set():
            with self._lock:
                url = self._rtsp_url
            self._set_state('connecting')
            opened = False

            for transport in transports:
                if self._stop_event.is_set():
                    break
                cap = None
                try:
                    cap = self._open_capture(url, transport=transport)
                    if not cap.isOpened():
                        raise RuntimeError(f'VideoCapture 打开失败 ({transport})')
                    first = self._read_first_frame(cap, timeout_sec=8.0)
                    if first is None:
                        raise RuntimeError(f'已连接但读不到画面 ({transport})，可能验证码错误或未开 RTSP')
                    with self._lock:
                        self._cap = cap
                    self._store_snapshot(first)
                    self._set_state('running')
                    logger.info('RTSP 拉流已连接(%s): %s', transport, mask_rtsp_url(url))
                    opened = True

                    fail_reads = 0
                    while not self._stop_event.is_set():
                        grabbed = False
                        try:
                            grabbed = bool(cap.grab())
                        except Exception:
                            grabbed = False
                        if not grabbed:
                            fail_reads += 1
                            if fail_reads >= 40:
                                raise RuntimeError('RTSP 读帧连续失败，准备重连')
                            time.sleep(0.05)
                            continue
                        fail_reads = 0

                        now = time.time()
                        need_preview = (now - last_preview) >= preview_interval
                        need_analyze = (now - last_analyze) >= analyze_interval
                        if not (need_preview or need_analyze):
                            continue

                        ok, frame = cap.retrieve()
                        if not ok or frame is None:
                            fail_reads += 1
                            continue

                        if need_preview:
                            self._store_snapshot(frame)
                            last_preview = now
                        if need_analyze:
                            self._analyze_frame(frame)
                            last_analyze = now
                    break
                except Exception as e:
                    msg = str(e)[:220]
                    logger.warning('RTSP 拉流异常(%s): %s', transport, msg)
                    self._set_state('error', msg)
                    with self._lock:
                        if self._cap is cap:
                            self._release_capture()
                        elif cap is not None:
                            try:
                                cap.release()
                            except Exception:
                                pass
                    continue

            if self._stop_event.is_set():
                break
            if not opened:
                self._set_state(
                    'error',
                    '无法打开 RTSP 流：请检查地址、验证码、局域网，并用 VLC 验证',
                )
            end = time.time() + reconnect_sec
            while not self._stop_event.is_set() and time.time() < end:
                time.sleep(0.1)

        self._set_state('idle')
        logger.info('RTSP 拉流线程已退出')


rtsp_monitor_worker = RtspMonitorWorker()
