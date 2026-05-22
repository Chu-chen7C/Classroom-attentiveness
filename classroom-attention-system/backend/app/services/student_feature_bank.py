"""
学生特征库管理服务
管理学生人脸特征的存储、更新和检索
"""
import logging
import time
import threading
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from collections import OrderedDict
import numpy as np

logger = logging.getLogger('StudentFeatureBank')


@dataclass
class StudentFeature:
    """学生特征数据"""
    student_id: str
    embedding: List[float]
    quality_score: float
    created_at: float
    updated_at: float
    sample_count: int = 1
    metadata: Dict[str, Any] = field(default_factory=dict)


class StudentFeatureBank:
    """
    学生特征库管理器
    
    特性：
    1. 线程安全的特征存储
    2. LRU缓存策略
    3. 特征融合更新
    4. 批量检索支持
    """

    def __init__(self, max_size: int = 1000, fusion_weight: float = 0.7):
        self._features: Dict[str, StudentFeature] = OrderedDict()
        self._max_size = max_size
        self._fusion_weight = fusion_weight
        self._lock = threading.RLock()
        self._index_dirty = True
        self._embedding_matrix: Optional[np.ndarray] = None
        self._id_list: List[str] = []

    def add_student(self, student_id: str, embedding: List[float], 
                    quality_score: float = 1.0, metadata: Optional[Dict] = None) -> bool:
        """
        添加学生特征
        
        Args:
            student_id: 学生ID
            embedding: 特征向量
            quality_score: 质量分数
            metadata: 元数据
            
        Returns:
            是否成功
        """
        if not student_id or not embedding:
            return False

        with self._lock:
            now = time.time()
            
            if student_id in self._features:
                existing = self._features[student_id]
                new_emb = np.array(embedding, dtype=np.float32)
                old_emb = np.array(existing.embedding, dtype=np.float32)
                
                fused = self._fusion_weight * old_emb + (1 - self._fusion_weight) * new_emb
                fused = fused / (np.linalg.norm(fused) + 1e-8)
                
                existing.embedding = fused.tolist()
                existing.quality_score = max(existing.quality_score, quality_score)
                existing.updated_at = now
                existing.sample_count += 1
                if metadata:
                    existing.metadata.update(metadata)
                
                self._features.move_to_end(student_id)
            else:
                if len(self._features) >= self._max_size:
                    self._evict_lru()
                
                self._features[student_id] = StudentFeature(
                    student_id=student_id,
                    embedding=self._normalize_embedding(embedding),
                    quality_score=quality_score,
                    created_at=now,
                    updated_at=now,
                    metadata=metadata or {}
                )
            
            self._index_dirty = True
            return True

    def remove_student(self, student_id: str) -> bool:
        """移除学生特征"""
        with self._lock:
            if student_id in self._features:
                del self._features[student_id]
                self._index_dirty = True
                return True
            return False

    def get_student(self, student_id: str) -> Optional[StudentFeature]:
        """获取学生特征"""
        with self._lock:
            feature = self._features.get(student_id)
            if feature:
                self._features.move_to_end(student_id)
            return feature

    def get_all_embeddings(self) -> tuple:
        """
        获取所有特征向量（用于批量匹配）
        
        Returns:
            (embedding_matrix, id_list)
        """
        with self._lock:
            if not self._index_dirty and self._embedding_matrix is not None:
                return self._embedding_matrix, self._id_list.copy()
            
            if not self._features:
                self._embedding_matrix = None
                self._id_list = []
                return None, []
            
            embeddings = []
            ids = []
            for student_id, feature in self._features.items():
                embeddings.append(feature.embedding)
                ids.append(student_id)
            
            self._embedding_matrix = np.array(embeddings, dtype=np.float32)
            self._id_list = ids
            self._index_dirty = False
            
            return self._embedding_matrix, self._id_list.copy()

    def match(self, query_embedding: List[float], top_k: int = 5,
              threshold: float = 0.6, min_margin: float = 0.05) -> List[Dict]:
        """
        匹配查询特征到特征库
        
        Args:
            query_embedding: 查询特征向量
            top_k: 返回top-k结果
            threshold: 相似度阈值
            min_margin: 最小边际
            
        Returns:
            匹配结果列表
        """
        emb_matrix, id_list = self.get_all_embeddings()
        
        if emb_matrix is None or len(id_list) == 0:
            return []
        
        query = np.array(query_embedding, dtype=np.float32)
        query = query / (np.linalg.norm(query) + 1e-8)
        
        similarities = np.dot(emb_matrix, query)
        
        top_indices = np.argsort(similarities)[::-1][:top_k]
        
        results = []
        prev_score = 0.0
        
        for i, idx in enumerate(top_indices):
            score = float(similarities[idx])
            margin = score - prev_score if i > 0 else score
            
            if score >= threshold:
                results.append({
                    'student_id': id_list[idx],
                    'score': round(score, 4),
                    'margin': round(margin, 4),
                    'rank': i + 1,
                    'confidence': self._get_confidence(score, margin)
                })
            
            prev_score = score
        
        if results and results[0]['margin'] < min_margin:
            results = [r for r in results if r['rank'] == 1]
            if results:
                results[0]['confidence'] = 'low'
        
        return results

    def batch_match(self, query_embeddings: List[List[float]], 
                    top_k: int = 1, threshold: float = 0.6) -> List[List[Dict]]:
        """
        批量匹配
        
        Args:
            query_embeddings: 查询特征向量列表
            top_k: 返回top-k结果
            threshold: 相似度阈值
            
        Returns:
            每个查询的匹配结果列表
        """
        emb_matrix, id_list = self.get_all_embeddings()
        
        if emb_matrix is None or len(id_list) == 0:
            return [[] for _ in query_embeddings]
        
        query_matrix = np.array(query_embeddings, dtype=np.float32)
        query_matrix = query_matrix / (np.linalg.norm(query_matrix, axis=1, keepdims=True) + 1e-8)
        
        similarities = np.dot(query_matrix, emb_matrix.T)
        
        results = []
        for i in range(len(query_embeddings)):
            sims = similarities[i]
            top_indices = np.argsort(sims)[::-1][:top_k]
            
            query_results = []
            for rank, idx in enumerate(top_indices):
                score = float(sims[idx])
                if score >= threshold:
                    query_results.append({
                        'student_id': id_list[idx],
                        'score': round(score, 4),
                        'rank': rank + 1
                    })
            
            results.append(query_results)
        
        return results

    def update_quality(self, student_id: str, quality_score: float) -> bool:
        """更新学生特征质量分数"""
        with self._lock:
            if student_id in self._features:
                self._features[student_id].quality_score = quality_score
                self._features[student_id].updated_at = time.time()
                return True
            return False

    def get_statistics(self) -> Dict:
        """获取特征库统计信息"""
        with self._lock:
            if not self._features:
                return {
                    'total_count': 0,
                    'avg_quality': 0,
                    'total_samples': 0
                }
            
            qualities = [f.quality_score for f in self._features.values()]
            samples = [f.sample_count for f in self._features.values()]
            
            return {
                'total_count': len(self._features),
                'avg_quality': round(sum(qualities) / len(qualities), 3),
                'total_samples': sum(samples),
                'max_samples': max(samples),
                'min_samples': min(samples)
            }

    def clear(self):
        """清空特征库"""
        with self._lock:
            self._features.clear()
            self._embedding_matrix = None
            self._id_list = []
            self._index_dirty = True

    def _normalize_embedding(self, embedding: List[float]) -> List[float]:
        """归一化特征向量"""
        arr = np.array(embedding, dtype=np.float32)
        norm = np.linalg.norm(arr)
        if norm > 1e-8:
            arr = arr / norm
        return arr.tolist()

    def _get_confidence(self, score: float, margin: float) -> str:
        """获取匹配置信度"""
        if score >= 0.85 and margin >= 0.15:
            return 'high'
        elif score >= 0.7 and margin >= 0.08:
            return 'medium'
        else:
            return 'low'

    def _evict_lru(self):
        """驱逐最近最少使用的条目"""
        if self._features:
            oldest = next(iter(self._features))
            del self._features[oldest]
            logger.debug("[FeatureBank] 驱逐LRU条目: %s", oldest)


student_feature_bank = StudentFeatureBank()
