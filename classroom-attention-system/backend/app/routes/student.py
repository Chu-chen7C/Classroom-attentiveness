from flask import Blueprint, request, jsonify, g, send_file
from io import BytesIO
import base64
import os
import json
import secrets
import string
from typing import Optional
import cv2
import numpy as np
from app.database import execute_query, execute_one, execute_insert, execute_update, transaction
from app.utils.auth import token_required, teacher_required
from app.utils.auth import hash_password
from app.services.audit import log_action
from app.utils.access import can_access_classroom, can_access_student, current_user_from_request

student_bp = Blueprint('student', __name__)


@student_bp.before_request
def _guard_student_scope():
    """越权保护：教师只能访问自己班级的学生（IDOR 防护）。"""
    if request.method == 'OPTIONS':
        return None
    user = current_user_from_request()
    if not user:
        return None
    view_args = request.view_args or {}
    payload = {}
    if request.method in ('POST', 'PUT', 'PATCH'):
        payload = request.get_json(silent=True) or {}

    student_id = view_args.get('student_id')
    if student_id is None:
        student_id = payload.get('studentId')
    if student_id is not None and not can_access_student(student_id, user):
        return jsonify({'error': '无权访问该学生数据', 'code': 403}), 403

    classroom_id = request.args.get('classroomId')
    if classroom_id is None:
        classroom_id = payload.get('classroomId')
    if classroom_id is not None and not can_access_classroom(classroom_id, user):
        return jsonify({'error': '无权访问该班级数据', 'code': 403}), 403
    return None

MAX_ENROLL_INPUT_IMAGES = 12
MAX_BATCH_IMAGE_FILES = 80
MAX_ENROLL_EXPANDED_IMAGES = 36
TEMPLATE_TARGET_COUNT = 10
# 批量图片导入：须检测到清晰人脸且有效特征样本足够，否则不创建/更新学生
MIN_BATCH_FACE_OK_SAMPLES = 1
MIN_BATCH_FACE_QUALITY_SCORE = 0.30
MIN_BATCH_FACE_TEMPLATES_SINGLE_IMAGE = 1
MIN_BATCH_FACE_TEMPLATES_MULTI_IMAGE = 2

def _decode_base64_image(image_b64: str):
    try:
        payload = image_b64.split(',')[1] if ',' in image_b64 else image_b64
        img_bytes = base64.b64decode(payload)
        arr = np.frombuffer(img_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        return img
    except Exception:
        return None


def _encode_base64_image(image_bgr):
    ok, buf = cv2.imencode('.jpg', image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        return None
    b64 = base64.b64encode(buf.tobytes()).decode('utf-8')
    return f"data:image/jpeg;base64,{b64}"


def _generate_augmented_images(image_b64: str, max_variants: int = 5):
    """
    Create mild variations to improve enrollment robustness under surveillance shifts:
    slight brightness/contrast/rotation/gamma changes for lighting robustness.

    Args:
        image_b64: Base64 encoded image
        max_variants: Maximum number of variants to generate (default 5 for speed)
    """
    img = _decode_base64_image(image_b64)
    if img is None or img.size == 0:
        return [image_b64]

    variants = [img]  # Always include original
    h, w = img.shape[:2]

    # 1) slight brightness/contrast shift (most important for lighting)
    light = cv2.convertScaleAbs(img, alpha=1.06, beta=8)
    variants.append(light)

    if max_variants > 2:
        dark = cv2.convertScaleAbs(img, alpha=0.94, beta=-6)
        variants.append(dark)

    # 2) gamma correction for different lighting conditions
    if max_variants > 3:
        for gamma in (0.8, 1.25):
            if len(variants) >= max_variants:
                break
            inv_g = 1.0 / gamma
            lut = np.array([((i / 255.0) ** inv_g) * 255 for i in range(256)], dtype=np.uint8)
            gamma_img = cv2.LUT(img, lut)
            variants.append(gamma_img)

    # 3) slight pose perturbation via tiny rotation (only if we have budget)
    if max_variants > 5:
        center = (w / 2.0, h / 2.0)
        for angle in (-4.0, 4.0):
            if len(variants) >= max_variants:
                break
            m = cv2.getRotationMatrix2D(center, angle, 1.0)
            rot = cv2.warpAffine(
                img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
            )
            variants.append(rot)

    # 4) mild Gaussian blur (least important, only if budget allows)
    if len(variants) < max_variants:
        blur = cv2.GaussianBlur(img, (3, 3), 0.8)
        variants.append(blur)

    outputs = []
    for v in variants:
        b64 = _encode_base64_image(v)
        if b64:
            outputs.append(b64)
    return outputs if outputs else [image_b64]


def _cosine_distance(a, b):
    va = np.array(a, dtype=np.float32)
    vb = np.array(b, dtype=np.float32)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na <= 1e-8 or nb <= 1e-8:
        return 1.0
    sim = float(np.dot(va, vb) / (na * nb))
    return 1.0 - sim


def _select_diverse_templates(samples, target_count):
    """
    Select high-quality but diverse templates (greedy max-min diversity with quality prior).
    """
    if len(samples) <= target_count:
        return samples

    ranked = sorted(samples, key=lambda s: float(s.get('quality', 0.0)), reverse=True)
    selected = [ranked[0]]
    for candidate in ranked[1:]:
        if len(selected) >= target_count:
            break
        dists = [
            _cosine_distance(candidate['features'], kept['features'])
            for kept in selected
        ]
        min_dist = min(dists) if dists else 1.0
        # Keep templates that are not near-duplicates.
        if min_dist >= 0.022:
            selected.append(candidate)

    if len(selected) < target_count:
        for candidate in ranked:
            if len(selected) >= target_count:
                break
            if candidate in selected:
                continue
            selected.append(candidate)
    return selected


def _file_storage_to_base64(file_storage):
    """将上传的图片文件转为 data URL base64。"""
    try:
        data = file_storage.read()
        if not data:
            return None
        arr = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None or getattr(img, 'size', 0) == 0:
            return None
        return _encode_base64_image(img)
    except Exception:
        return None


def _prepare_face_enrollment(images: list, strict_batch: bool = False):
    """
    提取并校验人脸特征（不写库）。
    strict_batch=True 时：无人脸/质量不足/有效模板不够则直接失败，不允许降级使用低质量样本。
    返回 (prep_dict, None) 或 (None, (error_body, status_code))。
    """
    from app.services.face_service import extract_face_features_with_meta

    if not images:
        return None, ({'error': '无有效图像数据', 'code': 400}, 400)

    input_count = len(images)
    images = images[:MAX_ENROLL_INPUT_IMAGES]
    expanded_images = []
    failed_images = []

    variants_per_image = max(3, min(6, 12 // max(len(images), 1)))
    for idx, img in enumerate(images):
        try:
            augmented = _generate_augmented_images(img, max_variants=variants_per_image)
            expanded_images.extend(augmented)
            if len(expanded_images) >= MAX_ENROLL_EXPANDED_IMAGES:
                break
        except Exception as e:
            failed_images.append({'index': idx, 'reason': f'图像增强失败: {str(e)}'})
            continue

    expanded_images = expanded_images[:MAX_ENROLL_EXPANDED_IMAGES]
    expanded_images = list(dict.fromkeys(expanded_images))

    if len(expanded_images) == 0:
        return None, ({
            'error': '所有图像处理失败，请检查图像质量',
            'failedDetails': failed_images,
            'code': 400,
        }, 400)

    samples = []
    rejected_details = []
    for idx, img in enumerate(expanded_images):
        try:
            meta = extract_face_features_with_meta(img)
            if not meta.get('features'):
                err_code = str(meta.get('error') or '未检测到人脸')
                if err_code == 'multi_face_in_photo':
                    face_cnt = int(meta.get('faceCount', 2))
                    err_code = f'照片中检测到{face_cnt}张人脸，请使用仅包含该学生一人的照片'
                rejected_details.append({
                    'index': idx,
                    'reason': err_code,
                })
                continue
            q_meta = meta.get('quality') or {}
            quality_score = float(q_meta.get('score', 0.0) if isinstance(q_meta, dict) else 0.0)
            face_ok = bool(meta.get('ok', False))
            samples.append({
                'features': meta['features'],
                'quality': quality_score,
                'ok': face_ok,
                'sourceIndex': idx,
            })
        except Exception as e:
            rejected_details.append({'index': idx, 'reason': f'特征提取异常: {str(e)}'})
            continue

    if len(samples) == 0:
        hint = '未检测到人脸，请使用正面、清晰、光线充足的照片'
        reasons = {str(r.get('reason', '')) for r in rejected_details}
        if any('多张人脸' in r for r in reasons):
            hint = '照片中检测到多张人脸，批量导入请为每位学生单独准备「仅含本人」的照片（文件名仍为学号+姓名）'
        if 'no_face_detector_model' in reasons or 'no_face_recognizer_model' in reasons:
            hint = (
                '人脸模型未就绪，请先在 backend 目录执行: python scripts/download_models.py，'
                '然后重启后端并重新录入'
            )
        return None, ({
            'error': hint,
            'rejectedCount': len(rejected_details),
            'rejectedDetails': rejected_details[:5],
            'code': 400,
        }, 400)

    samples.sort(key=lambda s: s['quality'], reverse=True)
    top_samples = samples[:min(16, len(samples))]
    valid_samples = [s for s in top_samples if s['ok']]

    if strict_batch:
        if len(valid_samples) < MIN_BATCH_FACE_OK_SAMPLES:
            return None, ({
                'error': '未检测到清晰有效的人脸，无法录入该学生',
                'rejectedCount': len(rejected_details),
                'code': 400,
            }, 400)
        min_templates = (
            MIN_BATCH_FACE_TEMPLATES_SINGLE_IMAGE
            if input_count < 2
            else MIN_BATCH_FACE_TEMPLATES_MULTI_IMAGE
        )
        valid_samples = _select_diverse_templates(valid_samples, TEMPLATE_TARGET_COUNT)
        if len(valid_samples) < min_templates:
            return None, ({
                'error': (
                    f'有效人脸特征不足（需至少 {min_templates} 个合格样本'
                    f'{"，建议上传多张清晰正面照" if input_count < 2 else ""}）'
                ),
                'code': 400,
            }, 400)
        best_quality = max(float(s.get('quality', 0.0)) for s in valid_samples)
        if best_quality < MIN_BATCH_FACE_QUALITY_SCORE:
            return None, ({
                'error': (
                    f'人脸质量过低（{best_quality:.2f}），请更换更清晰、正面的照片'
                ),
                'code': 400,
            }, 400)
    else:
        if len(valid_samples) == 0:
            valid_samples = top_samples[:min(4, len(top_samples))]
        valid_samples = _select_diverse_templates(valid_samples, TEMPLATE_TARGET_COUNT)

    feat_arr = np.array([s['features'] for s in valid_samples], dtype=np.float32)
    features = np.mean(feat_arr, axis=0).tolist()
    norm = float(np.linalg.norm(np.array(features)))
    if norm > 1e-8:
        features = (np.array(features) / norm).tolist()

    rejected_count = len(rejected_details)
    template_payload = {
        'version': 3,
        'method': 'yunet_sface_multi_template',
        'prototype': [round(float(x), 6) for x in features],
        'templates': [
            {
                'vector': [round(float(v), 6) for v in s['features']],
                'quality': round(float(s.get('quality', 0.0)), 4),
            }
            for s in valid_samples
        ],
        'quality': {
            'sampleCount': len(valid_samples),
            'rejectedSamples': rejected_count,
            'inputImageCount': input_count,
            'expandedImageCount': len(expanded_images),
            'avgSampleQuality': round(float(np.mean([s.get('quality', 0.0) for s in valid_samples])), 4),
            'bestSampleQuality': round(float(max([s.get('quality', 0.0) for s in valid_samples])), 4),
        },
    }

    return {
        'features_bytes': json.dumps(template_payload, ensure_ascii=False).encode('utf-8'),
        'features': features,
        'valid_samples': valid_samples,
        'rejected_count': rejected_count,
        'input_image_count': input_count,
        'source_image_b64': images[0],
    }, None


def _persist_face_enrollment(student_id: int, classroom_id: int, prep: dict):
    """将已通过校验的人脸特征写入数据库（仅保存特征值，不保存原始图像）。"""
    with transaction() as cursor:
        cursor.execute(
            """UPDATE Students
               SET face_registered = 1, face_features = ?, updated_at = GETDATE()
               WHERE id = ?""",
            (prep['features_bytes'], int(student_id)),
        )
    from app.services.monitor.students_cache import invalidate_students_cache
    invalidate_students_cache(classroom_id)


def _enroll_face_for_student(student_id: int, classroom_id: int, images: list, strict_batch: bool = False):
    """录入人脸特征，返回 (success_dict, error_response_tuple)。"""
    prep, err_tuple = _prepare_face_enrollment(images, strict_batch=strict_batch)
    if err_tuple:
        return None, err_tuple

    try:
        _persist_face_enrollment(student_id, classroom_id, prep)
    except Exception as e:
        return None, ({'error': f'人脸注册失败: {str(e)}', 'code': 500}, 500)

    valid_samples = prep['valid_samples']
    return {
        'message': '人脸录入成功',
        'features': prep['features'][:10],
        'featureCount': len(prep['features']),
        'sampleCount': len(valid_samples),
        'rejectedSamples': prep['rejected_count'],
        'templateCount': len(valid_samples),
        'inputImageCount': prep['input_image_count'],
    }, None


@student_bp.route('', methods=['GET'])
@token_required
def list_students():
    classroom_id = request.args.get('classroomId')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId 参数', 'code': 400}), 400

    students = execute_query(
        """SELECT s.id, s.student_number, s.real_name, s.seat_row, s.seat_col,
                  s.face_registered, s.join_time, c.name as class_name
           FROM Students s
           JOIN Classrooms c ON s.classroom_id = c.id
           WHERE s.classroom_id = ?
           ORDER BY s.real_name""",
        (int(classroom_id),)
    )

    result = []
    for s in students:
        result.append({
            'id': str(s['id']),
            'studentId': s['student_number'],
            'name': s['real_name'],
            'classId': classroom_id,
            'className': s['class_name'],
            'seatRow': s['seat_row'],
            'seatCol': s['seat_col'],
            'faceRegistered': bool(s['face_registered']),
            'joinTime': _format_dt(s['join_time'])
        })

    return jsonify(result)


@student_bp.route('', methods=['POST'])
@teacher_required
def add_student():
    data = request.get_json()
    required = ['studentId', 'name', 'classroomId']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} 不能为空', 'code': 400}), 400

    classroom = execute_one("SELECT id FROM Classrooms WHERE id = ?", (int(data['classroomId']),))
    if not classroom:
        return jsonify({'error': '班级不存在', 'code': 404}), 404

    existing = execute_one(
        "SELECT id FROM Students WHERE student_number = ? AND classroom_id = ?",
        (data['studentId'].strip(), int(data['classroomId']))
    )
    if existing:
        return jsonify({'error': '该学号在此班级中已存在', 'code': 409}), 409

    student_id = execute_insert(
        """INSERT INTO Students (classroom_id, student_number, real_name, seat_row, seat_col)
           VALUES (?, ?, ?, ?, ?)""",
        (
            int(data['classroomId']),
            data['studentId'].strip(),
            data['name'].strip(),
            data.get('seatRow'),
            data.get('seatCol')
        )
    )

    execute_update(
        "UPDATE Classrooms SET student_count = student_count + 1 WHERE id = ?",
        (int(data['classroomId']),)
    )

    return jsonify({'id': str(student_id), 'message': '学生添加成功'}), 201


@student_bp.route('/import', methods=['POST'])
@teacher_required
def import_students():
    """
    批量导入学生（XLSX）。
    仅当文件中所有行均为「学号+姓名」（数字+中文/字母）时才写入；否则整批拒绝。
    """
    classroom_id = request.form.get('classroomId')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId 参数', 'code': 400}), 400

    try:
        classroom_id_int = int(classroom_id)
    except (ValueError, TypeError):
        return jsonify({'error': 'classroomId 格式无效', 'code': 400}), 400

    classroom = execute_one("SELECT id FROM Classrooms WHERE id = ?", (classroom_id_int,))
    if not classroom:
        return jsonify({'error': '班级不存在', 'code': 404}), 404

    upload = request.files.get('file')
    if not upload or not upload.filename:
        return jsonify({'error': '请上传 Excel 文件', 'code': 400}), 400

    file_bytes = upload.read()
    if not file_bytes:
        return jsonify({'error': '文件为空', 'code': 400}), 400

    # 用原始文件名判断扩展名（secure_filename 会去掉中文，导致「学生名单.xlsx」变成「xlsx」）
    raw_ext = os.path.splitext(upload.filename)[1].lower()
    is_xlsx_ext = raw_ext in ('.xlsx', '.xlsm')
    is_xlsx_zip = len(file_bytes) >= 4 and file_bytes[:4] == b'PK\x03\x04'
    if not is_xlsx_ext and not is_xlsx_zip:
        return jsonify({
            'error': '仅支持 .xlsx 格式文件（请用 Excel 另存为「Excel 工作簿 (*.xlsx)」）',
            'code': 400,
        }), 400

    from app.utils.student_import import parse_students_from_xlsx

    students, errors = parse_students_from_xlsx(file_bytes)
    if errors:
        return jsonify({
            'error': '导入失败：文件中存在不符合「学号+姓名」格式的数据',
            'code': 400,
            'details': errors[:50],
            'errorCount': len(errors),
        }), 400

    if not students:
        return jsonify({'error': '未找到可导入的学生数据', 'code': 400}), 400

    existing_rows = execute_query(
        "SELECT student_number FROM Students WHERE classroom_id = ?",
        (classroom_id_int,),
    )
    existing_numbers = {r['student_number'] for r in existing_rows}

    duplicate_in_class = []
    for s in students:
        if s['studentId'] in existing_numbers:
            duplicate_in_class.append(s['studentId'])
    if duplicate_in_class:
        return jsonify({
            'error': '导入失败：以下学号在班级中已存在',
            'code': 409,
            'details': duplicate_in_class[:20],
        }), 409

    try:
        with transaction() as cursor:
            for s in students:
                cursor.execute(
                    """INSERT INTO Students (classroom_id, student_number, real_name)
                       VALUES (?, ?, ?)""",
                    (classroom_id_int, s['studentId'], s['name']),
                )
            cursor.execute(
                "UPDATE Classrooms SET student_count = student_count + ? WHERE id = ?",
                (len(students), classroom_id_int),
            )
        from app.services.monitor.students_cache import invalidate_students_cache
        invalidate_students_cache(classroom_id_int)
    except Exception as e:
        print(f"[ImportStudents] 事务失败: {e}")
        return jsonify({'error': f'批量导入失败: {str(e)}', 'code': 500}), 500

    return jsonify({
        'message': f'成功导入 {len(students)} 名学生',
        'importedCount': len(students),
    }), 201


@student_bp.route('/import/images', methods=['POST'])
@teacher_required
def import_students_from_images():
    """
    按图片文件名批量导入学生并录入人脸。
    文件名须为「学号+姓名」（数字+中文），同一学号+姓名的多张图合并为一名学生。
    不符合命名规则的图片跳过，不影响其它有效图片。
    """
    from collections import defaultdict
    from app.utils.student_import import IMAGE_EXTENSIONS, parse_id_name_from_stem

    classroom_id = request.form.get('classroomId')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId 参数', 'code': 400}), 400

    try:
        classroom_id_int = int(classroom_id)
    except (ValueError, TypeError):
        return jsonify({'error': 'classroomId 格式无效', 'code': 400}), 400

    classroom = execute_one("SELECT id FROM Classrooms WHERE id = ?", (classroom_id_int,))
    if not classroom:
        return jsonify({'error': '班级不存在', 'code': 404}), 404

    uploads = request.files.getlist('images')
    if not uploads:
        single = request.files.get('file')
        uploads = [single] if single and single.filename else []

    if not uploads:
        return jsonify({'error': '请上传图片文件', 'code': 400}), 400

    if len(uploads) > MAX_BATCH_IMAGE_FILES:
        return jsonify({
            'error': f'单次最多上传 {MAX_BATCH_IMAGE_FILES} 张图片',
            'code': 400,
        }), 400

    grouped = defaultdict(list)
    skipped = []
    id_name_conflicts = {}

    for f in uploads:
        if not f or not f.filename:
            continue
        fname = f.filename
        ext = os.path.splitext(fname)[1].lower()
        if ext not in IMAGE_EXTENSIONS:
            skipped.append(f'{fname}：不支持的图片格式')
            continue

        stem = os.path.splitext(fname)[0]
        parsed, err = parse_id_name_from_stem(stem)
        if err:
            skipped.append(f'{fname}：{err}')
            continue

        b64 = _file_storage_to_base64(f)
        if not b64:
            skipped.append(f'{fname}：无法读取图片或图片损坏')
            continue

        sid = parsed['studentId']
        name = parsed['name']
        key = (sid, name)
        if sid in id_name_conflicts and id_name_conflicts[sid] != name:
            skipped.append(f'{fname}：学号 {sid} 对应多个不同姓名，已跳过')
            continue
        id_name_conflicts[sid] = name
        grouped[key].append(b64)

    if not grouped:
        return jsonify({
            'error': '没有可导入的有效图片（文件名须为学号+姓名，如 20210001张三.jpg）',
            'code': 400,
            'skipped': skipped[:50],
            'skippedCount': len(skipped),
        }), 400

    existing_rows = execute_query(
        """SELECT id, student_number, real_name FROM Students WHERE classroom_id = ?""",
        (classroom_id_int,),
    )
    by_number = {r['student_number']: r for r in existing_rows}

    processed_students = 0
    processed_images = 0
    face_failures = []
    new_student_count = 0

    for (sid, name), images in grouped.items():
        row = by_number.get(sid)
        if row and row['real_name'] != name:
            skipped.append(f'学号 {sid}：班级中已存在姓名「{row["real_name"]}」，与文件名「{name}」不一致')
            continue

        # 先校验人脸：未通过则不创建学生、不写入库
        prep, err_tuple = _prepare_face_enrollment(images, strict_batch=True)
        if err_tuple:
            err_body, _status = err_tuple
            face_failures.append(f'学号 {sid}（{name}）：{err_body.get("error", "人脸录入失败")}')
            continue

        try:
            created_new = False
            with transaction() as cursor:
                if row:
                    db_id = int(row['id'])
                else:
                    cursor.execute(
                        """INSERT INTO Students (classroom_id, student_number, real_name)
                           OUTPUT INSERTED.id VALUES (?, ?, ?)""",
                        (classroom_id_int, sid, name),
                    )
                    inserted = cursor.fetchone()
                    db_id = int(inserted[0])
                    by_number[sid] = {'id': db_id, 'student_number': sid, 'real_name': name}
                    created_new = True

                cursor.execute(
                    """UPDATE Students
                       SET face_registered = 1, face_features = ?, updated_at = GETDATE()
                       WHERE id = ?""",
                    (prep['features_bytes'], db_id),
                )

            if created_new:
                new_student_count += 1
            processed_students += 1
            processed_images += len(images)
        except Exception as e:
            face_failures.append(f'学号 {sid}（{name}）：保存失败 {e}')
            continue

    if new_student_count > 0:
        execute_update(
            "UPDATE Classrooms SET student_count = student_count + ? WHERE id = ?",
            (new_student_count, classroom_id_int),
        )

    if processed_students > 0:
        from app.services.monitor.students_cache import invalidate_students_cache
        invalidate_students_cache(classroom_id_int)

    if processed_students == 0:
        return jsonify({
            'error': '未能成功导入任何学生',
            'code': 400,
            'skipped': (skipped + face_failures)[:50],
            'skippedCount': len(skipped) + len(face_failures),
        }), 400

    return jsonify({
        'message': f'成功导入 {processed_students} 名学生，录入 {processed_images} 张人脸图片',
        'importedCount': processed_students,
        'imageCount': processed_images,
        'newStudentCount': new_student_count,
        'skipped': (skipped + face_failures)[:50],
        'skippedCount': len(skipped) + len(face_failures),
    }), 201


@student_bp.route('/export', methods=['GET'])
@teacher_required
def export_students():
    """导出班级学生名单为 Excel（文件名：班级名称+学生名单.xlsx）。"""
    classroom_id = request.args.get('classroomId')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId 参数', 'code': 400}), 400

    try:
        classroom_id_int = int(classroom_id)
    except (ValueError, TypeError):
        return jsonify({'error': 'classroomId 格式无效', 'code': 400}), 400

    classroom = execute_one(
        "SELECT id, name, teacher_id FROM Classrooms WHERE id = ?",
        (classroom_id_int,),
    )
    if not classroom:
        return jsonify({'error': '班级不存在', 'code': 404}), 404

    if classroom['teacher_id'] != g.current_user['user_id']:
        return jsonify({'error': '无权限导出该班级学生名单', 'code': 403}), 403

    students = execute_query(
        """SELECT student_number, real_name, face_registered, join_time
           FROM Students
           WHERE classroom_id = ?
           ORDER BY student_number""",
        (classroom_id_int,),
    )

    from app.utils.student_export import build_students_xlsx

    content, filename = build_students_xlsx(classroom['name'], students)
    file_buffer = BytesIO(content)
    file_buffer.seek(0)

    return send_file(
        file_buffer,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename,
    )


@student_bp.route('/<int:student_id>', methods=['PUT'])
@teacher_required
def update_student(student_id):
    data = request.get_json()
    student = execute_one("SELECT * FROM Students WHERE id = ?", (student_id,))
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404

    updates = []
    params = []
    fields_map = {
        'studentId': 'student_number',
        'name': 'real_name',
        'seatRow': 'seat_row',
        'seatCol': 'seat_col'
    }
    for key, col in fields_map.items():
        if key in data:
            updates.append(f"{col} = ?")
            params.append(data[key])

    if updates:
        params.append(student_id)
        execute_update(
            f"UPDATE Students SET {', '.join(updates)}, updated_at = GETDATE() WHERE id = ?",
            tuple(params)
        )

    return jsonify({'message': '学生信息更新成功'})


def _delete_student_related_rows(cursor, student_id: int) -> dict:
    """按外键依赖顺序删除学生关联数据，返回各表删除行数。"""
    counts = {}
    tables = (
        ('BehaviorDetail', 'DELETE FROM BehaviorDetail WHERE student_id = ?'),
        ('AttentionDataArchive', 'DELETE FROM AttentionDataArchive WHERE student_id = ?'),
        ('FocusStatDaily', 'DELETE FROM FocusStatDaily WHERE student_id = ?'),
        ('AttentionStateTimeline', 'DELETE FROM AttentionStateTimeline WHERE student_id = ?'),
    )
    for name, sql in tables:
        cursor.execute(sql, (student_id,))
        counts[name] = cursor.rowcount
    return counts


@student_bp.route('/<int:student_id>', methods=['DELETE'])
@teacher_required
def delete_student(student_id):
    student = execute_one("SELECT * FROM Students WHERE id = ?", (student_id,))
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404

    try:
        with transaction() as cursor:
            deleted_counts = _delete_student_related_rows(cursor, student_id)
            cursor.execute("DELETE FROM Students WHERE id = ?", (student_id,))
            deleted_counts['Students'] = cursor.rowcount
            cursor.execute(
                "UPDATE Classrooms SET student_count = GREATEST(student_count - 1, 0) WHERE id = ?",
                (student['classroom_id'],)
            )
        from app.services.monitor.students_cache import invalidate_students_cache
        invalidate_students_cache(int(student['classroom_id']))
        return jsonify({'message': '学生已删除'})
    except Exception as e:
        print(f"[DeleteStudent] 事务失败: {e}")
        return jsonify({'error': f'删除学生失败: {str(e)}', 'code': 500}), 500


@student_bp.route('/<int:student_id>/account', methods=['GET'])
@teacher_required
def get_student_account(student_id):
    """查询学生登录账号状态。"""
    student = execute_one(
        'SELECT id, student_number, real_name, user_id FROM Students WHERE id = ?',
        (student_id,),
    )
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404
    if not student['user_id']:
        return jsonify({
            'bound': False,
            'studentNumber': student['student_number'],
            'suggestedUsername': student['student_number'],
        })
    account = execute_one(
        'SELECT id, username, last_login, is_active FROM Users WHERE id = ?',
        (int(student['user_id']),),
    )
    return jsonify({
        'bound': True,
        'username': account['username'] if account else '',
        'lastLogin': account['last_login'].isoformat(timespec='seconds') if account and account['last_login'] else None,
        'active': bool(account['is_active']) if account else False,
    })


def _account_password_error(password) -> Optional[str]:
    if not isinstance(password, str) or len(password) < 8:
        return '密码长度至少 8 位'
    if len(password) > 64:
        return '密码过长'
    return None


def _random_password(length: int = 10) -> str:
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))


@student_bp.route('/accounts', methods=['GET'])
@teacher_required
def list_student_accounts():
    """班级学生账号状态列表。"""
    classroom_id = request.args.get('classroomId', type=int)
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId', 'code': 400}), 400
    rows = execute_query(
        """SELECT s.id, s.student_number, s.real_name, s.user_id,
                  u.username, u.last_login, u.is_active, u.must_change_password
           FROM Students s
           LEFT JOIN Users u ON u.id = s.user_id
           WHERE s.classroom_id = ?
           ORDER BY s.student_number""",
        (classroom_id,),
    ) or []
    return jsonify([{
        'studentId': str(row['id']),
        'studentNumber': row['student_number'],
        'name': row['real_name'],
        'bound': row['user_id'] is not None,
        'username': row['username'],
        'lastLogin': row['last_login'].isoformat(timespec='seconds') if row['last_login'] else None,
        'active': bool(row['is_active']) if row['user_id'] is not None else None,
        'mustChangePassword': bool(row['must_change_password']) if row['user_id'] is not None else None,
    } for row in rows])


@student_bp.route('/accounts/batch', methods=['POST'])
@teacher_required
def batch_create_student_accounts():
    """批量为班级内未开通账号的学生开通，返回一次性初始密码。"""
    data = request.get_json(silent=True) or {}
    classroom_id = data.get('classroomId')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId', 'code': 400}), 400
    requested_ids = data.get('studentIds') or []
    requested = {int(value) for value in requested_ids if str(value).isdigit()}

    students = execute_query(
        """SELECT id, student_number, real_name FROM Students
           WHERE classroom_id = ? AND user_id IS NULL
           ORDER BY student_number""",
        (int(classroom_id),),
    ) or []
    if requested:
        students = [row for row in students if int(row['id']) in requested]

    created = []
    skipped = []
    for student in students:
        username = str(student['student_number'] or '').strip()
        if not username:
            skipped.append({'studentId': str(student['id']), 'name': student['real_name'], 'reason': '学号为空'})
            continue
        existing = execute_one('SELECT id FROM Users WHERE username = ?', (username,))
        if existing:
            skipped.append({'studentId': str(student['id']), 'name': student['real_name'], 'reason': '用户名已被占用'})
            continue
        password = _random_password()
        user_id = execute_insert(
            """INSERT INTO Users (username, password_hash, real_name, role, student_id, must_change_password)
               VALUES (?, ?, ?, 'student', ?, 1)""",
            (username, hash_password(password), student['real_name'], str(student['id'])),
        )
        execute_update('UPDATE Students SET user_id = ? WHERE id = ?', (user_id, student['id']))
        created.append({
            'studentId': str(student['id']),
            'studentNumber': username,
            'name': student['real_name'],
            'username': username,
            'password': password,
        })

    log_action(
        'student.account.batch_create',
        teacher_id=g.current_user['user_id'],
        actor_role='teacher',
        target_type='classroom',
        target_id=classroom_id,
        detail=f'created={len(created)}, skipped={len(skipped)}',
    )
    return jsonify({'created': created, 'skipped': skipped})


@student_bp.route('/<int:student_id>/account/status', methods=['POST'])
@teacher_required
def set_student_account_status(student_id):
    """启用 / 停用学生账号。"""
    student = execute_one('SELECT id, user_id FROM Students WHERE id = ?', (student_id,))
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404
    if not student['user_id']:
        return jsonify({'error': '该学生还没有开通账号', 'code': 404}), 404

    data = request.get_json(silent=True) or {}
    active = bool(data.get('active'))
    execute_update('UPDATE Users SET is_active = ? WHERE id = ?', (1 if active else 0, int(student['user_id'])))
    log_action(
        'student.account.enable' if active else 'student.account.disable',
        teacher_id=g.current_user['user_id'],
        actor_role='teacher',
        target_type='student',
        target_id=student_id,
    )
    return jsonify({'message': '账号已启用' if active else '账号已停用', 'active': active})


@student_bp.route('/<int:student_id>/account', methods=['POST'])
@teacher_required
def create_student_account(student_id):
    """为学生开通登录账号（用户名默认为学号）。"""
    student = execute_one(
        'SELECT id, student_number, real_name, user_id FROM Students WHERE id = ?',
        (student_id,),
    )
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404
    if student['user_id']:
        return jsonify({'error': '该学生已开通账号', 'code': 409}), 409

    data = request.get_json(silent=True) or {}
    error = _account_password_error(data.get('password'))
    if error:
        return jsonify({'error': error, 'code': 400}), 400

    username = str(student['student_number']).strip()
    if not username:
        return jsonify({'error': '学号为空，无法生成用户名', 'code': 400}), 400
    existing = execute_one('SELECT id FROM Users WHERE username = ?', (username,))
    if existing:
        return jsonify({'error': '该学号已被其他账号占用', 'code': 409}), 409

    user_id = execute_insert(
        """INSERT INTO Users (username, password_hash, real_name, role, student_id, must_change_password)
           VALUES (?, ?, ?, 'student', ?, 1)""",
        (username, hash_password(data['password']), student['real_name'], str(student['id'])),
    )
    execute_update('UPDATE Students SET user_id = ? WHERE id = ?', (user_id, student_id))
    log_action(
        'student.account.create',
        teacher_id=g.current_user['user_id'],
        actor_role='teacher',
        target_type='student',
        target_id=student_id,
        detail=f'username={username}',
    )
    return jsonify({'message': '账号已开通', 'username': username}), 201


@student_bp.route('/<int:student_id>/account/reset-password', methods=['POST'])
@teacher_required
def reset_student_account_password(student_id):
    """重置学生登录密码。"""
    student = execute_one('SELECT id, user_id FROM Students WHERE id = ?', (student_id,))
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404
    if not student['user_id']:
        return jsonify({'error': '该学生还没有开通账号', 'code': 404}), 404

    data = request.get_json(silent=True) or {}
    error = _account_password_error(data.get('password'))
    if error:
        return jsonify({'error': error, 'code': 400}), 400

    execute_update(
        'UPDATE Users SET password_hash = ?, must_change_password = 1 WHERE id = ?',
        (hash_password(data['password']), int(student['user_id'])),
    )
    log_action(
        'student.account.reset_password',
        teacher_id=g.current_user['user_id'],
        actor_role='teacher',
        target_type='student',
        target_id=student_id,
    )
    return jsonify({'message': '密码已重置'})


@student_bp.route('/<int:student_id>/account', methods=['DELETE'])
@teacher_required
def unbind_student_account(student_id):
    """解绑学生登录账号（删除学生账号，保留学生档案）。"""
    student = execute_one('SELECT id, user_id FROM Students WHERE id = ?', (student_id,))
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404
    if not student['user_id']:
        return jsonify({'error': '该学生还没有开通账号', 'code': 404}), 404

    user_id = int(student['user_id'])
    execute_update('UPDATE Students SET user_id = NULL WHERE id = ?', (student_id,))
    execute_update("DELETE FROM Users WHERE id = ? AND role = 'student'", (user_id,))
    log_action(
        'student.account.unbind',
        teacher_id=g.current_user['user_id'],
        actor_role='teacher',
        target_type='student',
        target_id=student_id,
        detail=f'user_id={user_id}',
    )
    return jsonify({'message': '账号已解绑'})


@student_bp.route('/face/register', methods=['POST'])
@teacher_required
def register_face():
    data = request.get_json() or {}
    student_id = data.get('studentId')
    face_image_base64 = data.get('image')
    face_images = data.get('images')

    if not student_id or (not face_image_base64 and not face_images):
        return jsonify({'error': '缺少必要参数(studentId或image/images)', 'code': 400}), 400

    images = []
    if isinstance(face_images, list) and len(face_images) > 0:
        images = [x for x in face_images if isinstance(x, str) and x.strip()]
    elif isinstance(face_image_base64, str) and face_image_base64.strip():
        images = [face_image_base64]
    images = images[:MAX_ENROLL_INPUT_IMAGES]
    if len(images) == 0:
        return jsonify({'error': '无有效图像数据', 'code': 400}), 400

    print(f"[FaceReg] 收到注册请求: studentId={student_id}, images={len(images)}")

    try:
        student = execute_one("SELECT * FROM Students WHERE id = ?", (int(student_id),))
    except (ValueError, TypeError):
        return jsonify({'error': 'studentId格式无效', 'code': 400}), 400
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404
    classroom_id = int(student['classroom_id'])

    ok_payload, err_tuple = _enroll_face_for_student(int(student_id), classroom_id, images)
    if err_tuple:
        err_body, status = err_tuple
        return jsonify(err_body), status
    return jsonify(ok_payload)


@student_bp.route('/face/delete', methods=['POST'])
@teacher_required
def delete_face():
    data = request.get_json() or {}
    student_id = data.get('studentId')

    if not student_id:
        return jsonify({'error': '缺少 studentId 参数', 'code': 400}), 400

    try:
        parsed_student_id = int(student_id)
    except (ValueError, TypeError):
        return jsonify({'error': 'studentId格式无效', 'code': 400}), 400

    student = execute_one("SELECT id FROM Students WHERE id = ?", (parsed_student_id,))
    if not student:
        return jsonify({'error': '学生不存在', 'code': 404}), 404

    student_row = execute_one("SELECT classroom_id FROM Students WHERE id = ?", (parsed_student_id,))

    execute_update(
        """UPDATE Students
           SET face_registered = 0, face_features = NULL, updated_at = GETDATE()
           WHERE id = ?""",
        (parsed_student_id,)
    )
    if student_row and student_row.get('classroom_id') is not None:
        from app.services.monitor.students_cache import invalidate_students_cache
        invalidate_students_cache(int(student_row['classroom_id']))

    return jsonify({'message': '人脸数据已删除'})


def _format_dt(dt):
    if dt is None:
        return None
    try:
        return dt.strftime('%Y-%m-%d %H:%M:%S') if hasattr(dt, 'strftime') else str(dt)
    except:
        return str(dt)
