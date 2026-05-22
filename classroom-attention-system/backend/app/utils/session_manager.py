"""
会话管理器模块
使用 Redis 存储会话数据，支持分布式部署
"""
import redis
import json
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class SessionManager:
    """
    基于 Redis 的会话管理器

    功能：
    - 会话的创建、获取、更新、删除
    - 自动过期处理
    - 支持分布式部署
    """

    def __init__(self, host: str = 'localhost', port: int = 6379, db: int = 0,
                 password: Optional[str] = None, session_expiry: int = 3600):
        """
        初始化会话管理器

        Args:
            host: Redis 主机地址
            port: Redis 端口
            db: Redis 数据库编号
            password: Redis 密码
            session_expiry: 会话过期时间（秒），默认 1 小时
        """
        self.host = host
        self.port = port
        self.db = db
        self.session_prefix = 'attention_session:'
        self.session_expiry = session_expiry

        try:
            self.redis = redis.Redis(
                host=host,
                port=port,
                db=db,
                password=password,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True
            )
            # 测试连接
            self.redis.ping()
            logger.info(f"Redis 会话管理器初始化成功: {host}:{port}/{db}")
        except Exception as e:
            logger.error(f"Redis 连接失败: {e}")
            self.redis = None

    def _get_key(self, session_id: str) -> str:
        """获取 Redis 键名"""
        return f'{self.session_prefix}{session_id}'

    def _is_available(self) -> bool:
        """检查 Redis 是否可用"""
        return self.redis is not None

    def create_session(self, session_id: str, data: Dict[str, Any]) -> bool:
        """
        创建新会话

        Args:
            session_id: 会话 ID
            data: 会话数据

        Returns:
            是否创建成功
        """
        if not self._is_available():
            logger.warning("Redis 不可用，使用内存回退模式")
            return self._fallback_create(session_id, data)

        key = self._get_key(session_id)
        try:
            # 添加创建时间戳
            data['_created_at'] = datetime.now().isoformat()
            data['_updated_at'] = datetime.now().isoformat()

            self.redis.setex(
                key,
                self.session_expiry,
                json.dumps(data, ensure_ascii=False, default=str)
            )
            logger.debug(f"会话创建成功: {session_id}")
            return True
        except Exception as e:
            logger.error(f"创建会话失败: {e}")
            return False

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """
        获取会话数据

        Args:
            session_id: 会话 ID

        Returns:
            会话数据，不存在返回 None
        """
        if not self._is_available():
            logger.warning("Redis 不可用，使用内存回退模式")
            return self._fallback_get(session_id)

        key = self._get_key(session_id)
        try:
            data = self.redis.get(key)
            if data:
                return json.loads(data)
            return None
        except Exception as e:
            logger.error(f"获取会话失败: {e}")
            return None

    def update_session(self, session_id: str, data: Dict[str, Any]) -> bool:
        """
        更新会话数据

        Args:
            session_id: 会话 ID
            data: 新的会话数据

        Returns:
            是否更新成功
        """
        if not self._is_available():
            logger.warning("Redis 不可用，使用内存回退模式")
            return self._fallback_update(session_id, data)

        key = self._get_key(session_id)
        try:
            # 保留原有创建时间
            existing = self.get_session(session_id)
            if existing and '_created_at' in existing:
                data['_created_at'] = existing['_created_at']

            data['_updated_at'] = datetime.now().isoformat()

            self.redis.setex(
                key,
                self.session_expiry,
                json.dumps(data, ensure_ascii=False, default=str)
            )
            logger.debug(f"会话更新成功: {session_id}")
            return True
        except Exception as e:
            logger.error(f"更新会话失败: {e}")
            return False

    def delete_session(self, session_id: str) -> bool:
        """
        删除会话

        Args:
            session_id: 会话 ID

        Returns:
            是否删除成功
        """
        if not self._is_available():
            logger.warning("Redis 不可用，使用内存回退模式")
            return self._fallback_delete(session_id)

        key = self._get_key(session_id)
        try:
            result = self.redis.delete(key)
            logger.debug(f"会话删除成功: {session_id}")
            return result > 0
        except Exception as e:
            logger.error(f"删除会话失败: {e}")
            return False

    def list_active_sessions(self) -> List[str]:
        """
        列出所有活跃会话

        Returns:
            会话 ID 列表
        """
        if not self._is_available():
            logger.warning("Redis 不可用，使用内存回退模式")
            return self._fallback_list()

        try:
            keys = self.redis.keys(f'{self.session_prefix}*')
            return [key.replace(self.session_prefix, '') for key in keys]
        except Exception as e:
            logger.error(f"列出会话失败: {e}")
            return []

    def extend_session(self, session_id: str, seconds: Optional[int] = None) -> bool:
        """
        延长会话过期时间

        Args:
            session_id: 会话 ID
            seconds: 延长的秒数，None 表示重置为默认过期时间

        Returns:
            是否延长成功
        """
        if not self._is_available():
            return False

        key = self._get_key(session_id)
        try:
            expiry = seconds if seconds is not None else self.session_expiry
            self.redis.expire(key, expiry)
            logger.debug(f"会话过期时间延长: {session_id} (+{expiry}秒)")
            return True
        except Exception as e:
            logger.error(f"延长会话失败: {e}")
            return False

    def get_session_count(self) -> int:
        """
        获取活跃会话数量

        Returns:
            会话数量
        """
        if not self._is_available():
            return len(self._fallback_store)

        try:
            keys = self.redis.keys(f'{self.session_prefix}*')
            return len(keys)
        except Exception as e:
            logger.error(f"获取会话数量失败: {e}")
            return 0

    def cleanup_expired_sessions(self) -> int:
        """
        清理过期会话

        注意：Redis 会自动清理过期键，此方法主要用于统计

        Returns:
            清理的会话数量
        """
        if not self._is_available():
            return 0

        try:
            keys = self.redis.keys(f'{self.session_prefix}*')
            # Redis TTL 会自动处理过期，这里只做统计
            active_count = sum(1 for key in keys if self.redis.ttl(key) > 0)
            logger.info(f"活跃会话数量: {active_count}/{len(keys)}")
            return active_count
        except Exception as e:
            logger.error(f"清理过期会话失败: {e}")
            return 0

    # 内存回退模式（当 Redis 不可用时使用）
    _fallback_store: Dict[str, Dict[str, Any]] = {}

    def _fallback_create(self, session_id: str, data: Dict[str, Any]) -> bool:
        """内存回退模式：创建会话"""
        data['_created_at'] = datetime.now().isoformat()
        data['_updated_at'] = datetime.now().isoformat()
        data['_expires_at'] = (datetime.now() + timedelta(seconds=self.session_expiry)).isoformat()
        self._fallback_store[session_id] = data
        return True

    def _fallback_get(self, session_id: str) -> Optional[Dict[str, Any]]:
        """内存回退模式：获取会话"""
        session = self._fallback_store.get(session_id)
        if session:
            # 检查是否过期
            expires_at = datetime.fromisoformat(session.get('_expires_at', ''))
            if datetime.now() < expires_at:
                return session
            else:
                # 已过期，删除
                del self._fallback_store[session_id]
        return None

    def _fallback_update(self, session_id: str, data: Dict[str, Any]) -> bool:
        """内存回退模式：更新会话"""
        if session_id in self._fallback_store:
            self._fallback_create(session_id, data)
            return True
        return False

    def _fallback_delete(self, session_id: str) -> bool:
        """内存回退模式：删除会话"""
        return self._fallback_store.pop(session_id, None) is not None

    def _fallback_list(self) -> List[str]:
        """内存回退模式：列出会话"""
        # 清理过期会话
        now = datetime.now()
        expired = [
            sid for sid, data in self._fallback_store.items()
            if datetime.fromisoformat(data.get('_expires_at', '')) < now
        ]
        for sid in expired:
            del self._fallback_store[sid]
        return list(self._fallback_store.keys())

    def shutdown(self):
        """关闭会话管理器，清理资源"""
        if self.redis:
            try:
                self.redis.close()
                logger.info("Redis 连接已关闭")
            except Exception as e:
                logger.error(f"关闭 Redis 连接失败: {e}")


# 全局会话管理器实例
_session_manager: Optional[SessionManager] = None


def get_session_manager() -> SessionManager:
    """
    获取全局会话管理器实例（单例模式）

    Returns:
        SessionManager 实例
    """
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager()
    return _session_manager


def init_session_manager(host: str = 'localhost', port: int = 6379, db: int = 0,
                         password: Optional[str] = None, session_expiry: int = 3600):
    """
    初始化全局会话管理器

    Args:
        host: Redis 主机地址
        port: Redis 端口
        db: Redis 数据库编号
        password: Redis 密码
        session_expiry: 会话过期时间（秒）
    """
    global _session_manager
    _session_manager = SessionManager(host, port, db, password, session_expiry)
    return _session_manager


def close_session_manager():
    """关闭全局会话管理器"""
    global _session_manager
    if _session_manager:
        _session_manager.shutdown()
        _session_manager = None
