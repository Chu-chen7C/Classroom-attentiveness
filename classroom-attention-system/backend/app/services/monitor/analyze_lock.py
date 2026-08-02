"""Global lock for monitoring frame analysis (YOLO / face pipeline)."""
import threading

# 避免多线程并发跑 YOLO11-Pose 导致内存暴涨或进程崩溃
monitor_analyze_lock = threading.Lock()
