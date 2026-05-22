import argparse
import json
import os
import sys
from typing import List

import cv2

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services.face_service import process_frame_for_monitoring


def _iter_frames(media_path: str, frame_step: int):
    ext = os.path.splitext(media_path)[1].lower()
    if ext in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
        frame = cv2.imread(media_path)
        if frame is not None:
            yield 0, frame
        return

    cap = cv2.VideoCapture(media_path)
    if not cap.isOpened():
        return
    idx = 0
    emitted = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % frame_step == 0:
            yield idx, frame
            emitted += 1
        idx += 1
    cap.release()


def evaluate_media(media_path: str, frame_step: int):
    records: List[dict] = []
    for frame_idx, frame in _iter_frames(media_path, frame_step):
        ok, buf = cv2.imencode(".jpg", frame)
        if not ok:
            continue
        result = process_frame_for_monitoring(buf.tobytes(), students_data=[])
        faces = result.get("faces") or []
        hand_raised = sum(1 for f in faces if bool((f.get("behavior") or {}).get("handRaised")))
        records.append(
            {
                "frame": frame_idx,
                "totalFaces": int(result.get("totalFaces", 0)),
                "handRaisedFaces": hand_raised,
                "avgAttentionScore": float(result.get("avgAttentionScore", 0.0)),
            }
        )
    total_frames = len(records)
    total_faces = sum(r["totalFaces"] for r in records)
    total_hand_raised = sum(r["handRaisedFaces"] for r in records)
    return {
        "media": media_path,
        "frameStep": frame_step,
        "evaluatedFrames": total_frames,
        "totalDetectedFaces": total_faces,
        "totalHandRaisedDetections": total_hand_raised,
        "handRaisedRateByFace": round((total_hand_raised / total_faces), 4) if total_faces else 0.0,
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description="Replay media through monitoring pipeline.")
    parser.add_argument("--input", required=True, help="Media file path (image/video).")
    parser.add_argument("--frame-step", type=int, default=3, help="Video sampling step.")
    parser.add_argument("--output", default="", help="Optional json output path.")
    args = parser.parse_args()

    report = evaluate_media(args.input, max(1, int(args.frame_step)))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)


if __name__ == "__main__":
    main()
