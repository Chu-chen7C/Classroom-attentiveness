#!/usr/bin/env python3
"""
Offline classroom video -> face/pose pipeline -> optional SQL Server persistence.

Run from the backend folder (so .env resolves):
  python scripts/analyze_video.py --video "D:\\recordings\\class.mp4" --classroom-id 1 --stride 20 --persist

Requires: pyodbc + SQL Server, BehaviorDetail migration applied if --persist.
"""
from __future__ import annotations

import argparse
import base64
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import cv2  # noqa: E402


def _frame_to_data_url_jpeg(frame, quality: int = 82) -> str:
    ok, buf = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok or buf is None:
        raise RuntimeError('cv2.imencode failed')
    b64 = base64.b64encode(buf.tobytes()).decode('ascii')
    return f'data:image/jpeg;base64,{b64}'


def main() -> int:
    p = argparse.ArgumentParser(description='Batch analyze MP4 with monitoring pipeline + SQL Server')
    p.add_argument('--video', required=True, help='Path to MP4 / AVI file')
    p.add_argument('--classroom-id', type=int, required=True)
    p.add_argument('--session-id', default='', help='Optional ClassSessions.session_id')
    p.add_argument('--stride', type=int, default=15, help='Process every Nth frame')
    p.add_argument('--max-frames', type=int, default=0, help='Stop after this many processed frames (0 = no limit)')
    p.add_argument('--persist', action='store_true', help='Write BehaviorDetail + AttentionData via pyodbc')
    args = p.parse_args()

    path = os.path.abspath(args.video)
    if not os.path.isfile(path):
        print(f'[error] file not found: {path}')
        return 2

    from app.database import execute_query, test_connection
    from app.services.face_service import process_frame_for_monitoring
    from app.services.monitor_persist import persist_monitoring_frame

    if not test_connection():
        print('[error] SQL Server connection failed (.env DB_SERVER / DB_DATABASE)')
        return 3

    students = execute_query(
        """SELECT s.id, s.student_number, s.real_name, s.seat_row,
                  s.seat_col, s.face_features
           FROM Students s
           WHERE s.classroom_id = ? AND s.face_registered = 1""",
        (int(args.classroom_id),),
    )
    students_data = [dict(s) for s in students]
    print(f'[info] enrolled students with face: {len(students_data)}')

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        print(f'[error] cannot open video: {path}')
        return 4

    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    print(f'[info] frames={total} fps={fps:.2f} stride={args.stride}')

    idx = 0
    processed = 0
    agg_behavior = 0
    agg_attention = 0
    session_id = args.session_id.strip() or None

    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            break
        if idx % max(1, args.stride) != 0:
            idx += 1
            continue

        b64 = _frame_to_data_url_jpeg(frame)
        result = process_frame_for_monitoring(b64, students_data)
        faces = result.get('faces') or []
        print(
            f'  frame {idx} faces={len(faces)} '
            f"avg={result.get('avgAttentionScore')} ms={result.get('processingTimeMs')}"
        )

        if args.persist and faces:
            st = persist_monitoring_frame(
                int(args.classroom_id),
                session_id,
                faces,
                require_session=False,
                apply_throttle=False,
            )
            agg_behavior += int(st.get('behaviorRows') or 0)
            agg_attention += int(st.get('attentionRows') or 0)
            if st.get('errors'):
                print(f'    persist warnings: {st["errors"][:3]}')

        processed += 1
        idx += 1
        if args.max_frames and processed >= args.max_frames:
            break

    cap.release()
    print(
        f'[done] processed_frames={processed} '
        f'behavior_rows={agg_behavior} attention_rows={agg_attention}'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
