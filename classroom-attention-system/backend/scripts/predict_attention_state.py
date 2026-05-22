import argparse
from pathlib import Path
from collections import Counter, deque

import cv2
from ultralytics import YOLO


def predict_image(model: YOLO, image_path: Path, imgsz: int) -> None:
    result = model.predict(source=str(image_path), imgsz=imgsz, verbose=False)[0]
    probs = result.probs
    top_index = int(probs.top1)
    class_name = result.names[top_index]
    confidence = float(probs.top1conf)

    print(f"预测状态: {class_name}")
    print(f"置信度: {confidence:.4f}")


def predict_video(
    model: YOLO,
    video_path: Path,
    imgsz: int,
    frame_step: int,
    smooth_window: int,
    switch_threshold: int,
    conf_threshold: float,
) -> None:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {video_path}")

    recent = deque(maxlen=max(1, smooth_window))
    stable_label = None
    frame_idx = -1
    processed = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_idx += 1
        if frame_idx % max(1, frame_step) != 0:
            continue

        result = model.predict(source=frame, imgsz=imgsz, verbose=False)[0]
        probs = result.probs
        pred_idx = int(probs.top1)
        pred_label = result.names[pred_idx]
        pred_conf = float(probs.top1conf)
        if pred_conf < conf_threshold:
            pred_label = "其他行为"

        recent.append(pred_label)
        vote_label, vote_count = Counter(recent).most_common(1)[0]
        if stable_label is None:
            stable_label = vote_label
        elif vote_label != stable_label and vote_count >= switch_threshold:
            stable_label = vote_label

        processed += 1
        print(
            f"frame={frame_idx} raw={pred_label} conf={pred_conf:.3f} "
            f"stable={stable_label} vote={vote_count}/{len(recent)}"
        )

    cap.release()
    print(f"\n视频处理完成，采样帧数: {processed}")


def main() -> None:
    parser = argparse.ArgumentParser(description="使用训练好的模型识别课堂行为状态")
    parser.add_argument("--model", required=True, help="训练得到的 best.pt 模型路径")
    parser.add_argument("--image", default="", help="待识别图片路径")
    parser.add_argument("--video", default="", help="待识别视频路径")
    parser.add_argument("--imgsz", type=int, default=384, help="推理尺寸")
    parser.add_argument("--frame-step", type=int, default=5, help="视频采样间隔帧")
    parser.add_argument("--smooth-window", type=int, default=7, help="时序平滑窗口大小")
    parser.add_argument("--switch-threshold", type=int, default=4, help="状态切换最小投票数")
    parser.add_argument("--conf-threshold", type=float, default=0.55, help="低于该置信度回退为其他行为")
    args = parser.parse_args()

    model_path = Path(args.model).resolve()
    if not model_path.exists():
        raise FileNotFoundError(f"模型不存在: {model_path}")

    model = YOLO(str(model_path))
    if args.image:
        image_path = Path(args.image).resolve()
        if not image_path.exists():
            raise FileNotFoundError(f"图片不存在: {image_path}")
        predict_image(model, image_path, imgsz=args.imgsz)
        return
    if args.video:
        video_path = Path(args.video).resolve()
        if not video_path.exists():
            raise FileNotFoundError(f"视频不存在: {video_path}")
        predict_video(
            model=model,
            video_path=video_path,
            imgsz=args.imgsz,
            frame_step=args.frame_step,
            smooth_window=args.smooth_window,
            switch_threshold=args.switch_threshold,
            conf_threshold=args.conf_threshold,
        )
        return
    raise ValueError("请至少提供 --image 或 --video")


if __name__ == "__main__":
    main()
