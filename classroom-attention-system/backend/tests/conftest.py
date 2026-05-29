"""Pytest 公共 fixture。"""
import os
import sys

# 确保 backend 根目录在 import path
BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

os.environ.setdefault('FLASK_ENV', 'testing')
os.environ.setdefault('TESTING', 'true')
