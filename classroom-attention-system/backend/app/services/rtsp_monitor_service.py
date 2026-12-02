"""Backend RTSP pull worker for network cameras (e.g. Ezviz)."""
from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from collections import deque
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


def is_local_source(url: str) -> bool:
    """判断地址是否为本地摄像头设备源（local:0 / device:1 / 纯数字）。

    浏览器侧 Media Foundation 采集异常时，改由后端 OpenCV DirectShow 采集，
    前端只消费后端推来的 JPEG 快照。
    """
    raw = (url or '').strip().lower()
    if not raw:
        return False
    if raw.startswith('local:'):
        return raw[6:].isdigit()
    if raw.startswith('device:'):
        return raw[7:].isdigit()
    return raw.isdigit()


def parse_local_index(url: str) -> int:
    """解析本地摄像头设备索引，如 local:0 或 device:1 或 0。"""
    raw = (url or '').strip().lower()
    if raw.startswith('local:'):
        raw = raw[6:]
    elif raw.startswith('device:'):
        raw = raw[7:]
    return int(raw)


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
        # 预览帧时间戳（滑动窗口），用于计算真实预览帧率供前端显示
        self._preview_frame_ts: deque = deque(maxlen=64)
        # 独立分析线程：人脸检测耗时长（CPU 可达秒级），若在拉流线程内同步执行，
        # grab() 会停转导致 MJPEG 缓冲积压，预览卡顿且延迟显著增大
        self._analyze_queue: "queue.Queue" = queue.Queue(maxsize=1)
        self._analyze_thread: Optional[threading.Thread] = None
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
            raise ValueError('摄像头地址为空')
        # 允许 rtsp:// 网络摄像头与 http(s):// MJPEG 网络流（如手机 IP摄像头 App），OpenCV/FFmpeg 均可拉流
        if not is_local_source(url) and not url.lower().startswith(('rtsp://', 'http://', 'https://')):
            raise ValueError('摄像头地址必须以 rtsp://、http:// 或 https:// 开头，或用 local:0 指定本地设备')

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
                name=f'RtspMonitorWorker-{self._classroom_id}',
                daemon=True,
            )
            self._thread.start()
            if self._analyze_thread is None or not self._analyze_thread.is_alive():
                self._analyze_thread = threading.Thread(
                    target=self._analyze_worker,
                    name=f'RtspMonitorAnalyze-{self._classroom_id}',
                    daemon=True,
                )
                self._analyze_thread.start()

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
        if is_local_source(url):
            tip = f'{tip}。请确认本地摄像头未被其他程序占用，然后重试。当前: {url}'
        else:
            tip = (
                f'{tip}。请确认：1) 萤石 App 已开局域网 RTSP；'
                f'2) 验证码/IP 正确；3) 电脑与摄像头同一局域网；'
                f'4) 先用 VLC 打开同一地址验证。当前: {mask_rtsp_url(url)}'
            )
        self.stop(wait=True)
        raise RuntimeError(tip)

    def stop(self, wait: bool = True) -> Dict[str, Any]:
        thread = None
        analyze_thread = None
        with self._lock:
            self._stop_event.set()
            thread = self._thread
            self._thread = None
            analyze_thread = self._analyze_thread
            self._analyze_thread = None
        if wait and thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=8.0)
        # 丢掉待分析帧并结束分析线程（stop_event 已置位，worker 会自行退出）
        try:
            while True:
                self._analyze_queue.get_nowait()
        except queue.Empty:
            pass
        if wait and analyze_thread and analyze_thread.is_alive() and analyze_thread is not threading.current_thread():
            analyze_thread.join(timeout=3.0)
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
            payload['previewFps'] = self.preview_fps()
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
        # 本地设备走 DirectShow：本机 Media Foundation 采集损坏，浏览器无法用，
        # 但 OpenCV 的 DirectShow 后端可正常出画面
        if is_local_source(url):
            index = parse_local_index(url)
            logger.info('打开本地摄像头设备: %s (DirectShow)', index)
            cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            try:
                # 不强制分辨率：集成摄像头对非原生分辨率协商会失败导致读不到帧
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            return cap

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
            self._preview_frame_ts.append(time.time())

    def preview_fps(self) -> float:
        """最近 3 秒的实际预览快照帧率（基于帧时间戳滑动窗口）。"""
        with self._lock:
            ts = list(self._preview_frame_ts)
        cutoff = time.time() - 3.0
        recent = [t for t in ts if t >= cutoff]
        if len(recent) < 2:
            return 0.0
        span = recent[-1] - recent[0]
        if span <= 0:
            return 0.0
        return round((len(recent) - 1) / span, 1)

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

    def _analyze_worker(self) -> None:
        """独立分析线程：从队列取最新帧做人脸检测/评分。

        与拉流线程解耦后，分析耗时（CPU 可达秒级）不再阻塞 grab()/retrieve()，
        MJPEG 缓冲不会积压，预览保持流畅且延迟低。
        """
        while not self._stop_event.is_set():
            try:
                frame = self._analyze_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._analyze_frame(frame)
            except Exception as e:
                logger.warning('RTSP 分析线程异常: %s', str(e)[:200])

    def _run_loop(self) -> None:
        reconnect_sec = max(1.0, float(Config.CAMERA_RTSP_RECONNECT_SEC))
        analyze_interval = max(200, int(Config.CAMERA_RTSP_ANALYZE_INTERVAL_MS)) / 1000.0
        # 预览快照更新间隔 60ms（约 16fps）：JPEG 编码 640p 仅数毫秒，可放心提速；
        # 分析已在独立线程执行，不会阻塞拉流循环
        preview_interval = 0.06
        last_preview = 0.0
        last_analyze = 0.0
        transports = ['local'] if is_local_source(self._rtsp_url) else ['tcp', 'udp']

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
                            # 投递到独立分析线程，拉流循环不被人脸检测阻塞（非阻塞替换旧帧）
                            try:
                                self._analyze_queue.put_nowait(frame)
                            except queue.Full:
                                try:
                                    self._analyze_queue.get_nowait()
                                    self._analyze_queue.put_nowait(frame)
                                except Exception:
                                    pass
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


class RtspMonitorRegistry:
    """按教室管理多路 RTSP worker：一个 classroom_id 对应一路流。

    - 同一个教室重复 start 时复用同一 worker（内部会先停旧流再重连）
    - 不传 classroom_id 的旧调用继续走 legacy worker（单路兼容）
    - stop(None) 停止全部；stop(classroom_id) 只停指定教室
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._workers: Dict[int, RtspMonitorWorker] = {}
        self._legacy: Optional[RtspMonitorWorker] = None

    @staticmethod
    def _classroom_key(classroom_id: Any) -> Optional[int]:
        if classroom_id in (None, ''):
            return None
        return int(classroom_id)

    def _idle_status(self, classroom_id: Optional[int]) -> Dict[str, Any]:
        return {
            'state': 'idle',
            'error': '',
            'configured': bool(Config.CAMERA_RTSP_URL),
            'maskedUrl': mask_rtsp_url(Config.CAMERA_RTSP_URL or ''),
            'classroomId': classroom_id,
            'sessionId': None,
            'persist': False,
            'monitorSessionId': None,
            'frameWidth': 0,
            'frameHeight': 0,
            'lastAnalyzeTs': 0,
            'startedAt': 0,
            'analyzeCount': 0,
            'hasSnapshot': False,
            'analyzeIntervalMs': int(Config.CAMERA_RTSP_ANALYZE_INTERVAL_MS),
        }

    def _get_worker(self, classroom_id: Optional[int], create: bool = False) -> Optional[RtspMonitorWorker]:
        with self._lock:
            if classroom_id is None:
                worker = self._legacy
                if worker is None and create:
                    worker = RtspMonitorWorker()
                    self._legacy = worker
                return worker
            worker = self._workers.get(int(classroom_id))
            if worker is None and create:
                worker = RtspMonitorWorker()
                self._workers[int(classroom_id)] = worker
            return worker

    def start(
        self,
        rtsp_url: str,
        classroom_id: Optional[int] = None,
        session_id: Optional[str] = None,
        persist: bool = False,
        monitor_session_id: Optional[str] = None,
        wait_first_frame_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        key = self._classroom_key(classroom_id)
        worker = self._get_worker(key, create=True)
        try:
            return worker.start(
                rtsp_url=rtsp_url,
                classroom_id=key,
                session_id=session_id,
                persist=persist,
                monitor_session_id=monitor_session_id,
                wait_first_frame_sec=wait_first_frame_sec,
            )
        except Exception:
            # 启动失败时移除该教室 worker，避免残留半初始化实例
            with self._lock:
                if key is None:
                    if self._legacy is worker:
                        self._legacy = None
                elif self._workers.get(key) is worker:
                    self._workers.pop(key, None)
            raise

    def stop(self, classroom_id: Optional[int] = None, wait: bool = True) -> Dict[str, Any]:
        key = self._classroom_key(classroom_id)
        if key is not None:
            with self._lock:
                worker = self._workers.pop(key, None)
            if worker is None:
                return self._idle_status(key)
            return worker.stop(wait=wait)

        # 未指定教室：停止全部（兼容旧接口）
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
            legacy = self._legacy
            self._legacy = None
        statuses = []
        if legacy is not None:
            statuses.append(legacy.stop(wait=wait))
        for worker in workers:
            statuses.append(worker.stop(wait=wait))
        return {'stopped': len(statuses), 'workers': statuses}

    def update(self, classroom_id: Optional[int] = None, **kwargs: Any) -> Dict[str, Any]:
        key = self._classroom_key(classroom_id)
        worker = self._get_worker(key)
        if worker is None:
            return self._idle_status(key)
        worker.update_runtime(**kwargs)
        return worker.status()

    def status(self, classroom_id: Optional[int] = None) -> Dict[str, Any]:
        key = self._classroom_key(classroom_id)
        if key is not None:
            worker = self._get_worker(key)
            return worker.status() if worker is not None else self._idle_status(key)

        with self._lock:
            workers = dict(self._workers)
            legacy = self._legacy
        if legacy is not None:
            return legacy.status()
        if not workers:
            return self._idle_status(None)
        entries = []
        for cid, worker in sorted(workers.items()):
            entry = worker.status()
            entry['classroomId'] = cid
            entries.append(entry)
        return {
            'multi': True,
            'activeCount': sum(1 for entry in entries if entry.get('state') != 'idle'),
            'workers': entries,
        }

    def latest(self, classroom_id: Optional[int] = None) -> Dict[str, Any]:
        key = self._classroom_key(classroom_id)
        if key is not None:
            worker = self._get_worker(key)
            if worker is None:
                return {
                    'rtspState': 'idle',
                    'rtspError': '',
                    'faces': [],
                    'totalFaces': 0,
                    'avgAttentionScore': 0,
                    'highAttentionRate': 0,
                    'mediumAttentionRate': 0,
                    'lowAttentionRate': 0,
                }
            return worker.latest_result()

        with self._lock:
            workers = dict(self._workers)
            legacy = self._legacy
        if legacy is not None:
            return legacy.latest_result()
        if len(workers) == 1:
            return next(iter(workers.values())).latest_result()
        entries = []
        for cid, worker in sorted(workers.items()):
            entry = worker.latest_result()
            entry['classroomId'] = cid
            entries.append(entry)
        return {'multi': True, 'workers': entries}

    def snapshot(self, classroom_id: Optional[int] = None) -> Optional[bytes]:
        key = self._classroom_key(classroom_id)
        if key is not None:
            worker = self._get_worker(key)
            return worker.snapshot_jpeg() if worker is not None else None

        with self._lock:
            workers = list(self._workers.values())
            legacy = self._legacy
        if legacy is not None:
            return legacy.snapshot_jpeg()
        for worker in workers:
            jpeg = worker.snapshot_jpeg()
            if jpeg:
                return jpeg
        return None

    def list_workers(self) -> list:
        with self._lock:
            workers = dict(self._workers)
            legacy = self._legacy
        entries = []
        if legacy is not None:
            st = legacy.status()
            entries.append({
                'classroomId': None,
                'state': st.get('state'),
                'maskedUrl': st.get('maskedUrl'),
                'hasSnapshot': bool(st.get('hasSnapshot')),
                'persist': bool(st.get('persist')),
                'startedAt': st.get('startedAt'),
            })
        for cid, worker in sorted(workers.items()):
            st = worker.status()
            entries.append({
                'classroomId': cid,
                'state': st.get('state'),
                'maskedUrl': st.get('maskedUrl'),
                'hasSnapshot': bool(st.get('hasSnapshot')),
                'persist': bool(st.get('persist')),
                'startedAt': st.get('startedAt'),
            })
        return entries


rtsp_monitor_registry = RtspMonitorRegistry()
