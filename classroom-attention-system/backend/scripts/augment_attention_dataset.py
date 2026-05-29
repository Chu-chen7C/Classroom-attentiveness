#!/usr/bin/env python3
"""
离线数据增强：扩充专注四分类训练集，重点覆盖逆光、遮挡、运动模糊等复杂场景。

用法:
  python scripts/augment_attention_dataset.py \\
    --source uploads/低头不看黑板 \\
    --class-name 低头不看黑板 \\
    --output datasets/raw/head_down_aug \\
    --variants 3
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path
from typing import Iterable, List, Tuple

import cv2
import numpy as np

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def collect_images(directory: Path) -> List[Path]:
    return sorted(
        p for p in directory.rglob('*')
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def _random_occlusion(img: np.ndarray, rng: random.Random) -> np.ndarray:
    out = img.copy()
    h, w = out.shape[:2]
    for _ in range(rng.randint(1, 3)):
        ow = rng.randint(max(8, w // 12), max(16, w // 4))
        oh = rng.randint(max(8, h // 12), max(16, h // 4))
        x0 = rng.randint(0, max(0, w - ow))
        y0 = rng.randint(0, max(0, h - oh))
        color = tuple(int(c) for c in rng.randint(0, 255, size=3))
        cv2.rectangle(out, (x0, y0), (x0 + ow, y0 + oh), color, -1)
    return out


def _backlight(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """模拟逆光：背景过曝 + 前景偏暗。"""
    out = img.astype(np.float32)
    h, w = out.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * rng.uniform(0.35, 0.65), h * rng.uniform(0.15, 0.45)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    max_d = np.sqrt(cx ** 2 + cy ** 2) + 1e-6
    vignette = 1.0 + 0.55 * (dist / max_d)
    out = np.clip(out * vignette[..., None], 0, 255)
    gamma = rng.uniform(0.55, 0.85)
    out = np.power(out / 255.0, gamma) * 255.0
    return np.clip(out, 0, 255).astype(np.uint8)


def _motion_blur(img: np.ndarray, rng: random.Random) -> np.ndarray:
    k = rng.choice([5, 7, 9])
    kernel = np.zeros((k, k), dtype=np.float32)
    kernel[k // 2, :] = 1.0 / k
    return cv2.filter2D(img, -1, kernel)


def _hsv_jitter(img: np.ndarray, rng: random.Random) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 0] = (hsv[..., 0] + rng.uniform(-12, 12)) % 180
    hsv[..., 1] = np.clip(hsv[..., 1] * rng.uniform(0.7, 1.3), 0, 255)
    hsv[..., 2] = np.clip(hsv[..., 2] * rng.uniform(0.65, 1.35), 0, 255)
    return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)


AUGMENTERS = {
    'occlusion': _random_occlusion,
    'backlight': _backlight,
    'motion_blur': _motion_blur,
    'hsv': _hsv_jitter,
}


def augment_image(img: np.ndarray, rng: random.Random, ops: Iterable[str]) -> np.ndarray:
    out = img
    for op in ops:
        fn = AUGMENTERS.get(op)
        if fn is not None:
            out = fn(out, rng)
    if rng.random() < 0.5:
        out = cv2.flip(out, 1)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description='专注分类数据集离线增强')
    parser.add_argument('--source', required=True, help='源图片目录')
    parser.add_argument('--output', required=True, help='增强后输出目录')
    parser.add_argument('--class-name', default='', help='可选类别标签（仅用于日志）')
    parser.add_argument('--variants', type=int, default=3, help='每张原图生成的增强版本数')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument(
        '--ops',
        default='occlusion,backlight,motion_blur,hsv',
        help='逗号分隔增强算子',
    )
    args = parser.parse_args()

    source = Path(args.source).resolve()
    output = Path(args.output).resolve()
    if not source.is_dir():
        raise FileNotFoundError(f'源目录不存在: {source}')

    rng = random.Random(args.seed)
    ops_pool = [o.strip() for o in args.ops.split(',') if o.strip()]
    images = collect_images(source)
    if not images:
        raise ValueError(f'源目录无图片: {source}')

    output.mkdir(parents=True, exist_ok=True)
    copied = 0
    generated = 0

    for img_path in images:
        img = cv2.imread(str(img_path))
        if img is None:
            continue
        dst_orig = output / img_path.name
        if not dst_orig.exists():
            cv2.imwrite(str(dst_orig), img)
            copied += 1
        stem = img_path.stem
        suffix = img_path.suffix
        for i in range(args.variants):
            n_ops = rng.randint(1, min(3, len(ops_pool)))
            chosen = rng.sample(ops_pool, k=n_ops)
            aug = augment_image(img, rng, chosen)
            out_name = f'{stem}__aug{i}_{"_".join(chosen)}{suffix}'
            cv2.imwrite(str(output / out_name), aug)
            generated += 1

    label = args.class_name or source.name
    print(f'[{label}] 源图 {len(images)} 张，复制 {copied}，增强 {generated}，输出 -> {output}')


if __name__ == '__main__':
    main()
