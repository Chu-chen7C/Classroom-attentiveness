from flask import Blueprint, request, jsonify, Response, g
from app.services.face_service import (
    detect_faces,
    extract_face_features,
    recognize_face,
    process_frame_for_monitoring,
    get_performance_stats,
    get_calibration,
    update_calibration
)
from app.database import execute_query, execute_one
from app.services.monitor_persist import persist_monitoring_frame
from app.services.runtime_metrics import record_frame, record_persist
from app.services.monitor.analyze_lock import monitor_analyze_lock
from app.services.monitor.students_cache import (
    get_cached_students_for_classroom,
    invalidate_students_cache,
)
from app.utils.auth import token_required, teacher_required
from app.utils.access import can_access_classroom
from app.config import Config
import logging
import time
from typing import Any, Dict, Optional

logger = logging.getLogger('FaceService')

face_bp = Blueprint('face', __name__)

# 兼容旧导入路径：from app.routes.face import invalidate_students_cache
__all__ = ['face_bp', 'invalidate_students_cache']


def _monitoring_busy_response():
    """上一帧仍在处理时快速返回，避免 Flask 线程堆积重推理任务。"""
    cached = getattr(process_frame_for_monitoring, 'last_result', None)
    if isinstance(cached, dict) and cached.get('faces') is not None:
        payload = dict(cached)
    else:
        payload = {
            'faces': [],
            'totalFaces': 0,
            'avgAttentionScore': 0,
            'highAttentionRate': 0,
            'mediumAttentionRate': 0,
            'lowAttentionRate': 0,
        }
    payload['serverBusy'] = True
    payload['processingTimeMs'] = 0
    payload['skippedFrame'] = True
    return jsonify(payload)


@face_bp.route('/detect', methods=['POST'])
@token_required
def detect():
    data = request.get_json()
    image_data = data.get('image')
    if not image_data:
        return jsonify({'error': '缺少图像数据', 'code': 400}), 400

    faces = detect_faces(image_data)
    return jsonify({
        'faces': faces,
        'count': len(faces)
    })


@face_bp.route('/extract-features', methods=['POST'])
@token_required
def extract_features():
    data = request.get_json()
    image_data = data.get('image')
    if not image_data:
        return jsonify({'error': '缺少图像数据', 'code': 400}), 400

    features = extract_face_features(image_data)
    if features is None:
        return jsonify({'error': '未检测到有效人脸', 'code': 400}), 400

    return jsonify({
        'features': features,
        'dimension': len(features),
        'message': '特征提取成功'
    })


@face_bp.route('/recognize', methods=['POST'])
@token_required
def recognize():
    data = request.get_json()
    image_data = data.get('image')
    student_id = data.get('studentId')

    try:
        if not image_data:
            logger.warning("人脸识别请求缺少图像数据")
            return jsonify({'error': '缺少图像数据', 'code': 400}), 400

        try:
            known_students = execute_query(
                "SELECT id, real_name, face_features FROM Students WHERE face_registered = 1"
            )
        except Exception as e:
            logger.error(f"查询已注册学生数据失败: {e}")
            return jsonify({'error': '查询学生数据失败', 'code': 500}), 500

        if not known_students or len(known_students) == 0:
            logger.warning("数据库中无已注册人脸数据")
            return jsonify({'error': '数据库中无已注册人脸数据', 'code': 404}), 404

        known_features = []
        for s in known_students:
            feat_str = s['face_features']
            if isinstance(feat_str, (bytearray, memoryview)):
                feat_str = bytes(feat_str)
            if isinstance(feat_str, bytes):
                try:
                    feat_str = feat_str.decode('utf-8')
                except UnicodeDecodeError as e:
                    logger.error(f"人脸特征数据解码失败: {e}")
                    continue
            if feat_str:
                known_features.append(feat_str)

        if not known_features:
            logger.warning("没有有效的学生人脸特征")
            return jsonify({'error': '没有有效的学生人脸特征', 'code': 404}), 404

        result = recognize_face(image_data, known_features)

        if result['matched'] and result['matchIndex'] >= 0:
            matched_student = known_students[result['matchIndex']]
            result['student'] = {
                'id': str(matched_student['id']),
                'name': matched_student['real_name']
            }
            logger.info(f"人脸识别成功，学生ID: {result['student']['id']}")
        else:
            result['student'] = None
            logger.info("人脸识别未找到匹配")

        return jsonify(result)

    except Exception as e:
        logger.error(f"人脸识别处理异常: {e}")
        return jsonify({'error': f'人脸识别处理失败: {str(e)}', 'code': 500}), 500


@face_bp.route('/monitoring/analyze', methods=['POST'])
@token_required
def monitoring_analyze():
    if not monitor_analyze_lock.acquire(blocking=False):
        logger.debug('监控分析跳过：上一帧仍在处理')
        record_frame(busy=True)
        return _monitoring_busy_response()

    started_at = time.perf_counter()

    # binary-only: accept multipart/form-data (file field "image")
    # or raw bytes with Content-Type: image/*.
    image_payload = None
    classroom_id = None
    persist = False
    session_id = None
    persist_no_throttle = False
    monitor_session_id = None

    if request.files and 'image' in request.files:
        f = request.files.get('image')
        if f:
            image_payload = f.read()
        classroom_id = request.form.get('classroomId') or request.form.get('classroom_id')
        persist = str(request.form.get('persist', '')).lower() in ('1', 'true', 'yes', 'on')
        session_id = request.form.get('sessionId') or request.form.get('session_id')
        persist_no_throttle = str(request.form.get('persistNoThrottle', '')).lower() in ('1', 'true', 'yes', 'on')
        monitor_session_id = request.form.get('monitorSessionId') or request.form.get('monitor_session_id')
    else:
        content_type = (request.content_type or '').lower()
        if content_type.startswith('image/') or content_type.startswith('application/octet-stream'):
            image_payload = request.get_data()
            classroom_id = request.args.get('classroomId') or request.args.get('classroom_id')
            persist = str(request.args.get('persist', '')).lower() in ('1', 'true', 'yes', 'on')
            session_id = request.args.get('sessionId') or request.args.get('session_id')
            persist_no_throttle = str(request.args.get('persistNoThrottle', '')).lower() in ('1', 'true', 'yes', 'on')
            monitor_session_id = request.args.get('monitorSessionId') or request.args.get('monitor_session_id')

    try:
        if not image_payload:
            logger.warning("监控分析请求缺少图像数据")
            return jsonify({'error': '缺少图像数据', 'code': 400}), 400

        if classroom_id:
            try:
                students_data = get_cached_students_for_classroom(int(classroom_id))
            except (ValueError, TypeError) as e:
                logger.error(f"班级ID转换失败: {e}")
                return jsonify({'error': '班级ID格式错误', 'code': 400}), 400
            except Exception as e:
                logger.error(f"查询学生数据失败: {e}")
                return jsonify({'error': '查询学生数据失败', 'code': 500}), 500

        if not classroom_id:
            students_data = []
        result = process_frame_for_monitoring(
            image_payload,
            students_data,
            monitor_session_id=monitor_session_id,
        )

        if persist and classroom_id:
            try:
                result['persistStats'] = persist_monitoring_frame(
                    int(classroom_id),
                    session_id if session_id else None,
                    result.get('faces') or [],
                    require_session=False,
                    apply_throttle=not persist_no_throttle,
                )
                logger.info(f"监控数据持久化成功，班级ID: {classroom_id}")
                record_persist(result.get('persistStats'))
            except Exception as e:
                logger.error(f"监控数据持久化失败: {e}")
                result['persistStats'] = {'errors': [str(e)[:200]], 'behaviorRows': 0, 'attentionRows': 0}

        record_frame((time.perf_counter() - started_at) * 1000)
        logger.info("监控分析处理成功")
        return jsonify(result)

    except Exception as e:
        record_frame((time.perf_counter() - started_at) * 1000, error=str(e))
        logger.error(f"监控分析处理异常: {e}")
        return jsonify({'error': f'监控分析处理失败: {str(e)}', 'code': 500}), 500
    finally:
        monitor_analyze_lock.release()


def _parse_bool(value, default=False) -> bool:
    if value is None:
        return bool(default)
    return str(value).lower() in ('1', 'true', 'yes', 'on')


def _rtsp_classroom_from(value: Any) -> Optional[int]:
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError('班级ID格式错误')


def _rtsp_forbidden(classroom_id: Optional[int]):
    """校验教师只能操作自己班级的摄像头；管理员放行。"""
    if classroom_id is None:
        return None
    user = getattr(g, 'current_user', None) or {}
    if user.get('role') == 'admin':
        return None
    if not can_access_classroom(int(classroom_id), user):
        return jsonify({'error': '无权访问该班级摄像头', 'code': 403}), 403
    return None


@face_bp.route('/monitoring/rtsp/config', methods=['GET'])
@token_required
def monitoring_rtsp_config():
    from app.services.rtsp_monitor_service import mask_rtsp_url

    default_url = Config.CAMERA_RTSP_URL or ''
    return jsonify({
        'configured': bool(default_url),
        'maskedUrl': mask_rtsp_url(default_url) if default_url else '',
        'analyzeIntervalMs': int(Config.CAMERA_RTSP_ANALYZE_INTERVAL_MS),
        'previewJpegQuality': int(Config.CAMERA_RTSP_PREVIEW_JPEG_QUALITY),
        'reconnectSec': float(Config.CAMERA_RTSP_RECONNECT_SEC),
        'multiClassroom': True,
    })


@face_bp.route('/monitoring/rtsp/start', methods=['POST'])
@token_required
def monitoring_rtsp_start():
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    data = request.get_json(silent=True) or {}
    override_url = (data.get('rtspUrl') or data.get('rtsp_url') or '').strip()
    rtsp_url = override_url or (Config.CAMERA_RTSP_URL or '').strip()
    if not rtsp_url:
        return jsonify({
            'error': '未配置 RTSP 地址：请在 .env 设置 CAMERA_RTSP_URL，或在请求中传 rtspUrl',
            'code': 400,
        }), 400

    try:
        classroom_id = _rtsp_classroom_from(
            data.get('classroomId') if 'classroomId' in data else data.get('classroom_id')
        )
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400

    forbidden = _rtsp_forbidden(classroom_id)
    if forbidden:
        return forbidden

    session_id = data.get('sessionId') or data.get('session_id')
    persist = _parse_bool(data.get('persist'), False)
    monitor_session_id = data.get('monitorSessionId') or data.get('monitor_session_id')

    try:
        status = rtsp_monitor_registry.start(
            rtsp_url=rtsp_url,
            classroom_id=classroom_id,
            session_id=session_id,
            persist=persist,
            monitor_session_id=monitor_session_id,
        )
        return jsonify({'message': 'RTSP 监控已启动', 'status': status})
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400
    except RuntimeError as e:
        logger.warning('启动 RTSP 监控失败: %s', e)
        return jsonify({'error': str(e), 'code': 400}), 400
    except Exception as e:
        logger.error('启动 RTSP 监控失败: %s', e)
        return jsonify({'error': f'启动 RTSP 监控失败: {str(e)}', 'code': 500}), 500


@face_bp.route('/monitoring/rtsp/update', methods=['POST'])
@token_required
def monitoring_rtsp_update():
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    data = request.get_json(silent=True) or {}
    try:
        classroom_id = _rtsp_classroom_from(
            data.get('classroomId') if 'classroomId' in data else data.get('classroom_id')
        )
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400

    forbidden = _rtsp_forbidden(classroom_id)
    if forbidden:
        return forbidden

    kwargs: Dict[str, Any] = {}
    if classroom_id is not None:
        kwargs['classroom_id'] = classroom_id
    if 'sessionId' in data or 'session_id' in data:
        kwargs['session_id'] = data.get('sessionId') or data.get('session_id') or ''
    if 'persist' in data:
        kwargs['persist'] = _parse_bool(data.get('persist'), False)
    if 'monitorSessionId' in data or 'monitor_session_id' in data:
        kwargs['monitor_session_id'] = data.get('monitorSessionId') or data.get('monitor_session_id')

    status = rtsp_monitor_registry.update(classroom_id=classroom_id, **kwargs)
    return jsonify({'message': 'RTSP 运行参数已更新', 'status': status})


@face_bp.route('/monitoring/rtsp/stop', methods=['POST'])
@token_required
def monitoring_rtsp_stop():
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    data = request.get_json(silent=True) or {}
    try:
        classroom_id = _rtsp_classroom_from(
            data.get('classroomId') if 'classroomId' in data else data.get('classroom_id')
        )
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400

    forbidden = _rtsp_forbidden(classroom_id)
    if forbidden:
        return forbidden

    status = rtsp_monitor_registry.stop(classroom_id=classroom_id, wait=True)
    return jsonify({'message': 'RTSP 监控已停止', 'status': status})


@face_bp.route('/monitoring/rtsp/status', methods=['GET'])
@token_required
def monitoring_rtsp_status():
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    try:
        classroom_id = _rtsp_classroom_from(request.args.get('classroomId'))
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400
    forbidden = _rtsp_forbidden(classroom_id)
    if forbidden:
        return forbidden
    return jsonify(rtsp_monitor_registry.status(classroom_id))


@face_bp.route('/monitoring/rtsp/latest', methods=['GET'])
@token_required
def monitoring_rtsp_latest():
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    try:
        classroom_id = _rtsp_classroom_from(request.args.get('classroomId'))
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400
    forbidden = _rtsp_forbidden(classroom_id)
    if forbidden:
        return forbidden
    return jsonify(rtsp_monitor_registry.latest(classroom_id))


@face_bp.route('/monitoring/rtsp/workers', methods=['GET'])
@token_required
def monitoring_rtsp_workers():
    """当前在拉的 RTSP 流列表；教师只看自己班级。"""
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    user = getattr(g, 'current_user', None) or {}
    entries = rtsp_monitor_registry.list_workers()
    if user.get('role') != 'admin':
        entries = [
            entry for entry in entries
            if entry.get('classroomId') is not None
            and can_access_classroom(entry.get('classroomId'), user)
        ]
    return jsonify({'workers': entries, 'count': len(entries)})


@face_bp.route('/monitoring/rtsp/snapshot', methods=['GET'])
@token_required
def monitoring_rtsp_snapshot():
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    try:
        classroom_id = _rtsp_classroom_from(request.args.get('classroomId'))
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400
    forbidden = _rtsp_forbidden(classroom_id)
    if forbidden:
        return forbidden
    jpeg = rtsp_monitor_registry.snapshot(classroom_id)
    if not jpeg:
        return jsonify({'error': '暂无预览帧', 'code': 404}), 404
    return Response(jpeg, mimetype='image/jpeg', headers={
        'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
        'Pragma': 'no-cache',
    })


@face_bp.route('/monitoring/rtsp/stream', methods=['GET'])
@token_required
def monitoring_rtsp_stream():
    """MJPEG 流直通：把指定教室拉流线程的最新快照持续推给浏览器。"""
    from app.services.rtsp_monitor_service import rtsp_monitor_registry

    try:
        classroom_id = _rtsp_classroom_from(request.args.get('classroomId'))
    except ValueError as e:
        return jsonify({'error': str(e), 'code': 400}), 400
    forbidden = _rtsp_forbidden(classroom_id)
    if forbidden:
        return forbidden

    def generate():
        while True:
            jpeg = rtsp_monitor_registry.snapshot(classroom_id)
            if jpeg:
                yield (
                    b'--frame\r\n'
                    b'Content-Type: image/jpeg\r\n'
                    b'Content-Length: ' + str(len(jpeg)).encode('ascii') + b'\r\n\r\n'
                    + jpeg + b'\r\n'
                )
            else:
                status = rtsp_monitor_registry.status(classroom_id)
                if status.get('state') == 'idle':
                    break
            time.sleep(0.05)

    return Response(generate(), content_type='multipart/x-mixed-replace; boundary=frame', headers={
        'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
    })


@face_bp.route('/compare', methods=['POST'])
@token_required
def compare_faces():
    data = request.get_json()
    image1 = data.get('image1')
    image2 = data.get('image2')

    if not image1 or not image2:
        return jsonify({'error': '需要两张图像进行比对', 'code': 400}), 400

    features1 = extract_face_features(image1)
    features2 = extract_face_features(image2)

    if features1 is None or features2 is None:
        return jsonify({'error': '其中一张图片未检测到人脸', 'code': 400}), 400

    import numpy as np
    distance = float(np.linalg.norm(np.array(features1) - np.array(features2)))
    threshold = 0.6
    is_same = distance < threshold

    return jsonify({
        'isSamePerson': is_same,
        'distance': round(distance, 4),
        'similarity': round(max(0, (threshold - distance) / threshold), 4),
        'threshold': threshold
    })


@face_bp.route('/stats', methods=['GET'])
@token_required
def get_stats():
    stats = get_performance_stats()
    return jsonify(stats)


@face_bp.route('/health', methods=['GET'])
def health_check():
    """
    健康检查端点，返回人脸服务详细的状态信息

    Returns:
        dict: 包含健康状态的JSON响应，格式如下：
            {
                'status': 'ok' | 'error',
                'debugSessionMarker': str,
                'cascade_initialized': bool,
                'cascades': {
                    'face': bool,
                    'eye': bool,
                    'profile': bool,
                    'dnn_face': bool,
                    'yolo11_pose': bool,
                    'pose': bool,
                    'yolov10': bool
                },
                'models': {
                    'yolo11_pose_loaded': bool,
                    'pose_loaded': bool,
                    'yolo_loaded': bool,
                    'dnn_loaded': bool
                }
            }
    """
    import app.services.face_service as _fs

    try:
        if not _fs._init_status:
            _fs._init_cascades()

        # 健康检查不加载 YOLO（避免 GitHub 下载阻塞 30s+ 导致前端判定后端离线）
        pose_status = _fs.get_pose_model_status()

        _fs._get_embedding_service()
        sface_ready = bool(
            getattr(_fs, '_embedding_service', None)
            and _fs._embedding_service.is_ready()
        )

        from app.services.model_manager import model_manager

        # 更新模型管理器中的模型状态
        pose_ready = bool(pose_status.get('pose_ready'))
        model_manager.set_model_ready("pose", pose_ready)
        model_manager.set_model_ready("yolo11_pose", pose_ready)
        model_manager.set_model_ready("yolo", pose_ready)  # 兼容旧客户端
        model_manager.set_model_ready("dnn", getattr(_fs, '_dnn_ready', False))
        model_manager.set_model_ready("sface", sface_ready)

        # 获取详细的模型状态
        model_status = model_manager.get_all_models_status()

        logger.info("健康检查成功完成")

        return jsonify({
            'status': 'ok',
            'debugSessionMarker': '24509c-face-route',
            'cascade_initialized': _fs._init_status,
            'face_pipeline': 'yunet_sface' if sface_ready else 'lbp_legacy',
            'cascades': {
                'face': _fs._cascade_face is not None,
                'eye': _fs._cascade_eye is not None,
                'profile': _fs._cascade_profile is not None,
                'dnn_face': getattr(_fs, '_dnn_ready', False),
                'yolo11_pose': getattr(_fs, '_pose_ready', False),
                'pose': getattr(_fs, '_pose_ready', False),
                'yolov10': getattr(_fs, '_pose_ready', False),
                'yunet_sface': sface_ready,
            },
            'models': model_status,
            'pose': pose_status,
        })

    except ImportError as e:
        logger.error(f"模型管理器导入失败: {e}")
        return jsonify({
            'status': 'error',
            'debugSessionMarker': '24509c-face-route',
            'cascade_initialized': False,
            'cascades': {
                'face': False,
                'eye': False,
                'profile': False,
                'dnn_face': False,
                'yolo11_pose': False,
                'pose': False,
                'yolov10': False,
            },
            'models': {
                'yolo11_pose_loaded': False,
                'yolo_loaded': False,
                'pose_loaded': False,
                'dnn_loaded': False
            },
            'error': f'模型管理器导入失败: {str(e)}'
        }), 500

    except Exception as e:
        logger.error(f"健康检查异常: {e}")
        return jsonify({
            'status': 'error',
            'debugSessionMarker': '24509c-face-route',
            'cascade_initialized': False,
            'cascades': {
                'face': False,
                'eye': False,
                'profile': False,
                'dnn_face': False,
                'yolo11_pose': False,
                'pose': False,
                'yolov10': False,
            },
            'models': {
                'yolo11_pose_loaded': False,
                'yolo_loaded': False,
                'pose_loaded': False,
                'dnn_loaded': False
            },
            'error': f'健康检查异常: {str(e)}'
        }), 500


@face_bp.route('/calibration', methods=['GET'])
@token_required
def get_face_calibration():
    return jsonify({'calibration': get_calibration()})


@face_bp.route('/calibration', methods=['POST'])
@teacher_required
def set_face_calibration():
    data = request.get_json() or {}
    return jsonify({'calibration': update_calibration(data)})
