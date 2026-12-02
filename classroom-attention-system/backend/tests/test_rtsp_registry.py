"""多教室 RTSP：注册表按 classroom_id 隔离 worker。"""
from app.services import rtsp_monitor_service as svc


def _fake_start(
    self,
    rtsp_url,
    classroom_id=None,
    session_id=None,
    persist=False,
    monitor_session_id=None,
    wait_first_frame_sec=None,
):
    with self._lock:
        self._rtsp_url = rtsp_url
        self._classroom_id = classroom_id
        self._session_id = session_id
        self._persist = persist
        self._monitor_session_id = monitor_session_id
        self._state = 'running'
        self._error = ''
    return self.status()


def _registry(monkeypatch):
    monkeypatch.setattr(svc.RtspMonitorWorker, 'start', _fake_start)
    return svc.RtspMonitorRegistry()


def test_registry_isolates_classrooms(monkeypatch):
    reg = _registry(monkeypatch)
    reg.start('rtsp://cam-a', classroom_id=1, session_id='s1')
    reg.start('rtsp://cam-b', classroom_id=2, session_id='s2')

    assert reg.status(1)['classroomId'] == 1
    assert reg.status(2)['classroomId'] == 2
    assert reg.status(1)['sessionId'] == 's1'
    assert reg.status(2)['sessionId'] == 's2'
    assert reg.status(1)['state'] == 'running'
    assert reg.status(2)['state'] == 'running'


def test_stop_only_stops_target_classroom(monkeypatch):
    reg = _registry(monkeypatch)
    reg.start('rtsp://cam-a', classroom_id=1)
    reg.start('rtsp://cam-b', classroom_id=2)

    reg.stop(1)

    assert reg.status(1)['state'] == 'idle'
    assert reg.status(2)['state'] == 'running'


def test_stop_without_classroom_stops_all(monkeypatch):
    reg = _registry(monkeypatch)
    reg.start('rtsp://cam-a', classroom_id=1)
    reg.start('rtsp://cam-b', classroom_id=2)

    result = reg.stop()

    assert result['stopped'] == 2
    assert reg.status(1)['state'] == 'idle'
    assert reg.status(2)['state'] == 'idle'


def test_legacy_worker_without_classroom(monkeypatch):
    reg = _registry(monkeypatch)
    reg.start('rtsp://legacy-cam')

    assert reg.status()['state'] == 'running'
    assert reg.latest()['rtspState'] == 'running'
    assert reg.stop()['stopped'] == 1


def test_list_workers_reports_classrooms(monkeypatch):
    reg = _registry(monkeypatch)
    reg.start('rtsp://cam-a', classroom_id=1)
    reg.start('rtsp://cam-b', classroom_id=2)

    entries = reg.list_workers()
    ids = sorted(entry['classroomId'] for entry in entries)
    assert ids == [1, 2]
    assert all(entry['state'] == 'running' for entry in entries)
