import pyodbc
import threading
import time
import logging
from typing import Optional, List, Dict, Any
from queue import Queue, Empty
from contextlib import contextmanager
from app.config import Config

# Configure logging
logger = logging.getLogger(__name__)

class ConnectionPool:
    """Database connection pool with health checks and automatic recovery"""

    def __init__(self, max_size: int = 10, recycle_time: int = 3600, timeout: int = 30):
        self.max_size = max_size
        self.recycle_time = recycle_time
        self.timeout = timeout
        self.pool: Queue = Queue(maxsize=max_size)
        self.active_connections = 0
        self.lock = threading.Lock()
        self._shutdown = False

        # Initialize pool with minimum connections
        for _ in range(min(3, max_size)):
            self.pool.put(self._create_connection())

    def _create_connection(self) -> pyodbc.Connection:
        """Create a new database connection"""
        conn_str = Config.get_database_connection_string()
        try:
            connection = pyodbc.connect(conn_str, autocommit=True)
            connection.timeout = self.timeout
            with self.lock:
                self.active_connections += 1
            logger.info(f"Created new database connection. Active connections: {self.active_connections}")
            return connection
        except Exception as e:
            logger.error(f"Failed to create database connection: {e}")
            raise

    def _is_connection_healthy(self, connection: pyodbc.Connection) -> bool:
        """Check if a connection is healthy"""
        try:
            # Simple health check query
            cursor = connection.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchone()
            cursor.close()
            return True
        except Exception:
            return False

    def get_connection(self) -> pyodbc.Connection:
        """Get a connection from the pool"""
        if self._shutdown:
            raise RuntimeError("Connection pool is shutting down")

        try:
            # Try to get a connection from the pool with timeout
            connection = self.pool.get(timeout=5)

            # Check if connection is still healthy
            if not self._is_connection_healthy(connection):
                logger.warning("Connection unhealthy, creating new one")
                self._close_connection(connection)
                connection = self._create_connection()
            else:
                # Check if connection needs recycling
                if hasattr(connection, 'created_at'):
                    if time.time() - connection.created_at > self.recycle_time:
                        logger.info("Connection needs recycling")
                        self._close_connection(connection)
                        connection = self._create_connection()

            return connection

        except Empty:
            # No available connections, create new one if under limit
            with self.lock:
                if self.active_connections < self.max_size:
                    logger.info("Creating new connection (pool exhausted)")
                    return self._create_connection()
                else:
                    # Wait for a connection to become available
                    try:
                        connection = self.pool.get(timeout=self.timeout)
                        if not self._is_connection_healthy(connection):
                            self._close_connection(connection)
                            connection = self._create_connection()
                        return connection
                    except Empty:
                        raise RuntimeError("Connection pool exhausted and timeout reached")

    def return_connection(self, connection: pyodbc.Connection):
        """Return a connection to the pool"""
        if self._shutdown:
            self._close_connection(connection)
            return

        try:
            # Check if connection is still healthy
            if self._is_connection_healthy(connection):
                self.pool.put_nowait(connection)
            else:
                logger.warning("Returning unhealthy connection to pool, closing it")
                self._close_connection(connection)
        except Exception as e:
            logger.warning(f"Failed to return connection to pool: {e}")
            self._close_connection(connection)

    def _close_connection(self, connection: pyodbc.Connection):
        """Close a database connection"""
        try:
            connection.close()
            with self.lock:
                self.active_connections -= 1
        except Exception as e:
            logger.error(f"Error closing connection: {e}")

    def shutdown(self):
        """Shutdown the connection pool"""
        self._shutdown = True
        with self.lock:
            while not self.pool.empty():
                try:
                    connection = self.pool.get_nowait()
                    self._close_connection(connection)
                except Empty:
                    break
            logger.info(f"Connection pool shutdown. Closed {self.active_connections} connections")

    def get_stats(self) -> Dict[str, Any]:
        """Get connection pool statistics"""
        return {
            'pool_size': self.pool.qsize(),
            'active_connections': self.active_connections,
            'max_size': self.max_size,
            'recycle_time': self.recycle_time
        }


# Global connection pool instance
_connection_pool = ConnectionPool(
    max_size=Config.DB_POOL_SIZE,
    recycle_time=Config.DB_POOL_RECYCLE,
    timeout=Config.DB_POOL_TIMEOUT
)


@contextmanager
def get_connection() -> pyodbc.Connection:
    """Context manager for database connections"""
    connection = None
    try:
        connection = _connection_pool.get_connection()
        yield connection
    except Exception as e:
        logger.error(f"Database operation failed: {e}")
        raise
    finally:
        if connection:
            _connection_pool.return_connection(connection)


def get_connection_string() -> str:
    """Get database connection string"""
    return Config.get_database_connection_string()


def execute_query(sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    """Execute a SELECT query and return results"""
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params)
            if cursor.description:
                columns = [column[0] for column in cursor.description]
                results = [dict(zip(columns, row)) for row in cursor.fetchall()]
                return results
            else:
                return []
        except Exception as e:
            logger.error(f"Query execution failed: {sql}, Error: {e}")
            raise
        finally:
            cursor.close()


def execute_one(sql: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
    """Execute a query and return single result"""
    results = execute_query(sql, params)
    return results[0] if results else None


def execute_insert(sql: str, params: tuple = ()) -> int:
    """Execute an INSERT query and return the new record ID"""
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            if sql.strip().upper().startswith('INSERT'):
                # Add OUTPUT clause to get inserted ID
                if 'OUTPUT INSERTED.id' not in sql.upper():
                    insert_part, values_part = sql.split('VALUES', 1)
                    output_sql = f"{insert_part} OUTPUT INSERTED.id VALUES{values_part}"
                else:
                    output_sql = sql

                cursor.execute(output_sql, params)
                row = cursor.fetchone()
                new_id = row[0] if row and row[0] else 0
                conn.commit()
                return int(new_id)
            else:
                cursor.execute(sql, params)
                conn.commit()
                return 0
        except Exception as e:
            conn.rollback()
            logger.error(f"Insert execution failed: {sql}, Error: {e}")
            raise
        finally:
            cursor.close()


def execute_update(sql: str, params: tuple = ()) -> int:
    """Execute an UPDATE/DELETE query and return affected row count"""
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params)
            rowcount = cursor.rowcount
            conn.commit()
            return rowcount
        except Exception as e:
            conn.rollback()
            logger.error(f"Update execution failed: {sql}, Error: {e}")
            raise
        finally:
            cursor.close()


def execute_raw(sql: str, params: tuple = ()) -> None:
    """Execute raw SQL without transaction management"""
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params)
            conn.commit()
        except Exception as e:
            logger.error(f"Raw execution failed: {sql}, Error: {e}")
            raise
        finally:
            cursor.close()


def test_connection() -> bool:
    """Test database connectivity"""
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT @@VERSION")
            version = cursor.fetchone()[0]
            cursor.close()
            logger.info(f"SQL Server connection successful: {version[:50]}...")
            return True
    except Exception as e:
        logger.error(f"SQL Server connection failed: {e}")
        return False


def get_pool_stats() -> Dict[str, Any]:
    """Get connection pool statistics"""
    return _connection_pool.get_stats()


def init_database() -> bool:
    """Initialize database schema"""
    try:
        import os
        schema_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'schema.sql')
        if not os.path.exists(schema_path):
            logger.error(f"Schema file not found: {schema_path}")
            return False

        with open(schema_path, 'r', encoding='utf-8') as f:
            sql_content = f.read()

        statements = [s.strip() for s in sql_content.split(';') if s.strip() and not s.strip().startswith('--')]

        with get_connection() as conn:
            cursor = conn.cursor()
            try:
                for statement in statements:
                    if statement and not statement.upper().startswith('USE ') and 'PRINT' not in statement.upper():
                        if 'CREATE DATABASE' in statement.upper():
                            # Handle database creation separately
                            temp_conn_str = (
                                f"DRIVER={{{Config.DB_DRIVER}}};"
                                f"SERVER={Config.DB_SERVER};"
                                f"Trusted_Connection={Config.DB_TRUSTED_CONNECTION};"
                            )
                            temp_conn = pyodbc.connect(temp_conn_str, autocommit=True)
                            temp_conn.cursor().execute(statement)
                            temp_conn.commit()
                            temp_conn.close()
                        else:
                            cursor.execute(statement)
                            conn.commit()

                logger.info("Database schema initialized successfully")
                return True
            except Exception as e:
                conn.rollback()
                logger.error(f"Database initialization failed: {e}")
                return False
            finally:
                cursor.close()

    except Exception as e:
        logger.error(f"Database initialization error: {e}")
        return False


# Shutdown handler
def shutdown_database():
    """Shutdown database connection pool"""
    _connection_pool.shutdown()


def execute_query(sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        columns = [column[0] for column in cursor.description]
        results = [dict(zip(columns, row)) for row in cursor.fetchall()]
        cursor.close()
        return results


def execute_one(sql: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
    results = execute_query(sql, params)
    return results[0] if results else None


def execute_insert(sql: str, params: tuple = ()) -> int:
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            if sql.strip().upper().startswith('INSERT'):
                output_sql = sql.replace(
                    'INSERT INTO',
                    'INSERT INTO',
                    1
                )
                insert_part, values_part = output_sql.split('VALUES', 1)
                output_sql = f"{insert_part} OUTPUT INSERTED.id VALUES{values_part}"
                cursor.execute(output_sql, params)
                row = cursor.fetchone()
                new_id = row[0] if row and row[0] else 0
            else:
                cursor.execute(sql, params)
                new_id = 0
            conn.commit()
            return int(new_id)
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()


def execute_update(sql: str, params: tuple = ()) -> int:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        rowcount = cursor.rowcount
        cursor.commit()
        cursor.close()
        return rowcount


def execute_raw(sql: str, params: tuple = ()) -> None:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        cursor.commit()
        cursor.close()


def init_database() -> bool:
    try:
        import os
        schema_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'schema.sql')
        if not os.path.exists(schema_path):
            return False
        with open(schema_path, 'r', encoding='utf-8') as f:
            sql_content = f.read()
        statements = [s.strip() for s in sql_content.split(';') if s.strip() and not s.strip().startswith('--')]
        for statement in statements:
            if statement and not statement.upper().startswith('USE ') and 'PRINT' not in statement.upper():
                if 'CREATE DATABASE' in statement.upper():
                    temp_conn_str = (
                        f"DRIVER={{{Config.DB_DRIVER}}};"
                        f"SERVER={Config.DB_SERVER};"
                        f"Trusted_Connection={Config.DB_TRUSTED_CONNECTION};"
                    )
                    temp_conn = pyodbc.connect(temp_conn_str, autocommit=True)
                    temp_conn.cursor().execute(statement)
                    temp_conn.commit()
                    temp_conn.close()
                else:
                    execute_raw(statement)
        return True
    except Exception as e:
        print(f"数据库初始化错误: {e}")
        return False


def test_connection() -> bool:
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT @@VERSION")
            version = cursor.fetchone()[0]
            cursor.close()
            print(f"SQL Server 连接成功: {version[:50]}...")
            return True
    except Exception as e:
        print(f"SQL Server 连接失败: {e}")
        return False
