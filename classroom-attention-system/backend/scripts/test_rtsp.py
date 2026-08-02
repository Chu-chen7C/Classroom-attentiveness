"""Quick RTSP connectivity check for Ezviz / IP cameras.

Usage:
  python scripts/test_rtsp.py "rtsp://admin:验证码@192.168.1.64:554/h264/ch1/main/av_stream"
"""
from __future__ import annotations

import os
import sys
import time

import cv2


def main() -> int:
    if len(sys.argv) < 2:
        print('用法: python scripts/test_rtsp.py "rtsp://admin:验证码@IP:554/h264/ch1/main/av_stream"')
        return 2
    url = sys.argv[1].strip()
    print('测试地址:', url.split('@')[-1] if '@' in url else url)
    for transport in ('tcp', 'udp'):
        os.environ['OPENCV_FFMPEG_CAPTURE_OPTIONS'] = (
            f'rtsp_transport;{transport}|fflags;nobuffer|max_delay;500000|stimeout;5000000'
        )
        print(f'\n尝试 {transport.upper()} ...')
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            print('  VideoCapture 打开失败')
            continue
        ok = False
        frame = None
        t0 = time.time()
        while time.time() - t0 < 8:
            ok, frame = cap.read()
            if ok and frame is not None and frame.size > 0:
                break
            time.sleep(0.05)
        cap.release()
        if ok and frame is not None:
            h, w = frame.shape[:2]
            print(f'  成功: 读到画面 {w}x{h}')
            return 0
        print('  失败: 读不到画面')
    print('\n仍失败时请检查：萤石 App 已开 RTSP、验证码、同一局域网，并用 VLC 验证。')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
