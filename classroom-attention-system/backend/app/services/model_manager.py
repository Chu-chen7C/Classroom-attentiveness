"""
模型管理器 - 优化版本
负责管理各个AI模型的加载状态和生命周期
支持GPU加速、模型缓存和推理优化
"""
import logging
import os
from typing import Optional, Dict, Any
import numpy as np

logger = logging.getLogger('ModelManager')


class ModelManager:
    """
    模型管理器类，用于统一管理不同AI模型的加载状态
    优化特性：
    1. GPU/CPU自动选择
    2. 模型预热减少首次推理延迟
    3. 批处理支持提升吞吐量
    4. 内存优化和缓存管理
    """

    def __init__(self):
        self._models = {}
        self._model_instances = {}
        self._device = self._select_device()
        self._inference_stats = {
            'yolo11_pose': {'count': 0, 'total_time': 0, 'avg_time': 0},
            'pose': {'count': 0, 'total_time': 0, 'avg_time': 0},
            'dnn': {'count': 0, 'total_time': 0, 'avg_time': 0}
        }
        logger.info("[ModelManager] 使用设备: %s", self._device)

    def _select_device(self) -> str:
        """自动选择最优推理设备"""
        try:
            from app.config import Config
            if not getattr(Config, 'VISION_USE_GPU', True):
                return 'cpu'

            import torch
            if torch.cuda.is_available():
                device_id = str(getattr(Config, 'VISION_DEVICE', '0'))
                if device_id == 'cpu':
                    return 'cpu'
                gpu_mem = torch.cuda.get_device_properties(int(device_id)).total_memory / 1024**3
                if gpu_mem >= 2.0:
                    logger.info("[ModelManager] 检测到GPU，显存: %.1fGB", gpu_mem)
                    return f'cuda:{device_id}'
        except Exception as e:
            logger.warning("[ModelManager] GPU检测失败: %s", e)

        return 'cpu'

    def is_model_ready(self, model_name: str) -> bool:
        """检查指定模型是否已加载完成"""
        return self._models.get(model_name, False)

    def set_model_ready(self, model_name: str, ready: bool = True):
        """设置模型的加载状态"""
        self._models[model_name] = ready

    def register_model(self, model_name: str, model_instance: Any):
        """注册模型实例"""
        self._model_instances[model_name] = model_instance
        self._models[model_name] = True
        logger.info("[ModelManager] 模型 '%s' 已注册", model_name)

    def get_model(self, model_name: str) -> Optional[Any]:
        """获取模型实例"""
        return self._model_instances.get(model_name)

    def get_device(self) -> str:
        """获取当前推理设备"""
        return self._device

    def record_inference(self, model_name: str, inference_time_ms: float):
        """记录推理时间统计"""
        if model_name in self._inference_stats:
            stats = self._inference_stats[model_name]
            stats['count'] += 1
            stats['total_time'] += inference_time_ms
            stats['avg_time'] = stats['total_time'] / stats['count']

    def get_inference_stats(self) -> Dict[str, Dict]:
        """获取推理统计信息"""
        return self._inference_stats.copy()

    def get_all_models_status(self) -> Dict[str, Any]:
        """获取所有模型的加载状态"""
        pose_ready = self.is_model_ready("pose")
        return {
            "yolo11_pose_loaded": pose_ready,
            "pose_loaded": pose_ready,
            "yolo_loaded": pose_ready,  # 兼容旧字段（原 YOLOv10 人体检测已移除）
            "dnn_loaded": self.is_model_ready("dnn"),
            "device": self._device,
            "inference_stats": self._inference_stats
        }

    def warmup_models(self):
        """模型预热 - 减少首次推理延迟"""
        logger.info("[ModelManager] 开始模型预热...")
        dummy_input = np.zeros((640, 640, 3), dtype=np.uint8)

        for model_name in ['pose', 'yolo11_pose']:
            model = self._model_instances.get(model_name)
            if model is not None:
                try:
                    model.predict(dummy_input, verbose=False)
                    logger.info("[ModelManager] %s 预热完成", model_name)
                except Exception as e:
                    logger.warning("[ModelManager] %s 预热失败: %s", model_name, e)

    def optimize_for_inference(self):
        """应用推理优化设置"""
        try:
            import torch
            if self._device.startswith('cuda'):
                torch.backends.cudnn.benchmark = True
                torch.backends.cudnn.deterministic = False
                logger.info("[ModelManager] 已启用cuDNN benchmark优化")
            else:
                import cv2
                cv2.setNumThreads(os.cpu_count() or 4)
                logger.info("[ModelManager] CPU线程数设置为: %d", os.cpu_count() or 4)
        except Exception as e:
            logger.warning("[ModelManager] 优化设置失败: %s", e)

    def clear_cache(self):
        """清理模型缓存释放内存"""
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                logger.info("[ModelManager] GPU缓存已清理")
        except Exception as e:
            logger.warning("[ModelManager] 缓存清理失败: %s", e)


model_manager = ModelManager()
