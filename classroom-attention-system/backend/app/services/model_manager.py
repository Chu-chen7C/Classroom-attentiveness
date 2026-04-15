"""
模型管理器
负责管理各个AI模型的加载状态和生命周期
"""

class ModelManager:
    """
    模型管理器类，用于统一管理不同AI模型的加载状态
    """

    def __init__(self):
        self._models = {}

    def is_model_ready(self, model_name: str) -> bool:
        """
        检查指定模型是否已加载完成

        Args:
            model_name (str): 模型名称，如 "yolo", "pose", "dnn"

        Returns:
            bool: 模型是否已加载完成
        """
        return self._models.get(model_name, False)

    def set_model_ready(self, model_name: str, ready: bool = True):
        """
        设置模型的加载状态

        Args:
            model_name (str): 模型名称
            ready (bool): 是否已加载完成
        """
        self._models[model_name] = ready

    def get_all_models_status(self):
        """
        获取所有模型的加载状态

        Returns:
            dict: 包含所有模型状态的字典
        """
        return {
            "yolo_loaded": self.is_model_ready("yolo"),
            "pose_loaded": self.is_model_ready("pose"),
            "dnn_loaded": self.is_model_ready("dnn")
        }

# 创建全局模型管理器实例
model_manager = ModelManager()