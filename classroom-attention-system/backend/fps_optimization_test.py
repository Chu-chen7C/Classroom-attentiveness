#!/usr/bin/env python3
"""
FPS优化测试脚本
用于验证摄像头监控模块的FPS优化效果
"""

import time
import cv2
import numpy as np
import psutil
import os
import sys

# 添加项目路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

from app.services.face_service import process_frame_for_monitoring, _init_cascades
from app.vision.camera_read import decode_base64_bgr

def create_test_image(width=1280, height=720):
    """创建测试图像"""
    # 创建模拟教室场景的图像
    image = np.random.randint(0, 255, (height, width, 3), dtype=np.uint8)

    # 添加一些模拟人脸的圆形区域
    for _ in range(3):
        x = np.random.randint(100, width - 100)
        y = np.random.randint(100, height - 100)
        radius = np.random.randint(30, 60)
        color = np.random.randint(100, 200, 3)
        cv2.circle(image, (x, y), radius, color.tolist(), -1)

    return image

def image_to_base64(image):
    """将图像转换为base64"""
    import base64
    _, buffer = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return base64.b64encode(buffer).decode('utf-8')

def test_fps_performance():
    """测试FPS性能"""
    print("开始FPS性能测试...")
    print("=" * 50)

    # 初始化人脸检测器
    print("初始化人脸检测器...")
    if not _init_cascades():
        print("✗ 人脸检测器初始化失败")
        return
    print("✓ 人脸检测器初始化成功")

    # 创建测试图像
    test_image = create_test_image()
    test_image_base64 = image_to_base64(test_image)

    print(f"测试图像尺寸: {test_image.shape[1]}x{test_image.shape[0]}")
    print(f"当前CPU使用率: {psutil.cpu_percent()}%")
    print(f"当前内存使用率: {psutil.virtual_memory().percent}%")
    print()

    # 测试不同负载条件下的性能
    test_scenarios = [
        ("正常负载", 10),  # 10次测试
        ("高频率测试", 20),  # 20次测试，模拟高频率
    ]

    for scenario_name, test_count in test_scenarios:
        print(f"\n--- {scenario_name} ---")

        processing_times = []
        fps_readings = []
        face_counts = []

        start_time = time.perf_counter()

        for i in range(test_count):
            frame_start = time.perf_counter()

            # 处理帧
            result = process_frame_for_monitoring(test_image_base64, None)

            frame_end = time.perf_counter()
            processing_time = (frame_end - frame_start) * 1000  # 毫秒

            processing_times.append(processing_time)
            face_counts.append(result.get('totalFaces', 0))

            print(f"帧 {i+1:2d}: {processing_time:.1f}ms, "
                  f"人脸数: {result.get('totalFaces', 0)}, "
                  f"处理时间: {result.get('processingTimeMs', 0):.1f}ms, "
                  f"优化: {result.get('fpsOptimization', 'unknown')}")

            # 模拟实时处理间隔
            if scenario_name == "高频率测试":
                time.sleep(0.05)  # 20fps间隔
            else:
                time.sleep(0.1)   # 10fps间隔

        end_time = time.perf_counter()
        total_time = end_time - start_time

        # 计算统计信息
        avg_processing_time = np.mean(processing_times)
        min_processing_time = np.min(processing_times)
        max_processing_time = np.max(processing_times)
        fps_achieved = test_count / total_time

        print(f"\n{scenario_name}统计:")
        print(f"  总帧数: {test_count}")
        print(f"  总时间: {total_time:.2f}秒")
        print(f"  实际FPS: {fps_achieved:.1f}")
        print(f"  平均处理时间: {avg_processing_time:.1f}ms")
        print(f"  最小处理时间: {min_processing_time:.1f}ms")
        print(f"  最大处理时间: {max_processing_time:.1f}ms")
        print(f"  平均人脸数: {np.mean(face_counts):.1f}")

        # FPS评估
        if fps_achieved >= 15:
            fps_status = "✓ 优秀"
        elif fps_achieved >= 10:
            fps_status = "✓ 良好"
        elif fps_achieved >= 5:
            fps_status = "⚠️  一般"
        else:
            fps_status = "✗ 需要优化"

        print(f"  FPS状态: {fps_status}")

def test_load_adaptation():
    """测试负载自适应功能"""
    print("\n" + "=" * 50)
    print("负载自适应测试")
    print("=" * 50)

    # 模拟不同负载条件
    test_image = create_test_image(1920, 1080)  # 更大的图像
    test_image_base64 = image_to_base64(test_image)

    print("测试高负载条件下的性能优化...")

    # 模拟CPU负载
    def simulate_cpu_load(duration=2):
        start = time.time()
        while time.time() - start < duration:
            # 进行一些计算密集型操作
            for _ in range(1000):
                np.random.random((100, 100)).sum()

    # 测试正常负载
    print("\n1. 正常负载测试:")
    result1 = process_frame_for_monitoring(test_image_base64, None)
    print(f"   处理时间: {result1.get('processingTimeMs', 0):.1f}ms")
    print(f"   优化模式: {result1.get('fpsOptimization', 'unknown')}")

    # 测试高负载（模拟）
    print("\n2. 高负载测试:")
    # 在后台启动负载模拟
    import threading
    load_thread = threading.Thread(target=simulate_cpu_load, args=(3,))
    load_thread.start()

    time.sleep(0.5)  # 等待负载开始
    result2 = process_frame_for_monitoring(test_image_base64, None)
    print(f"   处理时间: {result2.get('processingTimeMs', 0):.1f}ms")
    print(f"   优化模式: {result2.get('fpsOptimization', 'unknown')}")

    load_thread.join()

def main():
    """主测试函数"""
    print("FPS优化验证测试")
    print("=" * 50)

    try:
        # 运行性能测试
        test_fps_performance()

        # 运行负载适应测试
        test_load_adaptation()

        print("\n" + "=" * 50)
        print("✓ 测试完成")
        print("\n优化建议:")
        print("1. 如果FPS < 10，考虑降低图像分辨率")
        print("2. 如果处理时间 > 100ms，考虑启用高负载优化")
        print("3. 监控CPU和内存使用率，适时调整参数")

    except Exception as e:
        print(f"✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()