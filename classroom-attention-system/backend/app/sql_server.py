"""
SQL Server access (pyodbc). Implementation lives in `database.py`;
this module exists as a stable import surface aligned with the service layout.
"""
from app.database import (
    execute_insert,
    execute_one,
    execute_query,
    execute_raw,
    execute_update,
    get_connection,
    get_connection_string,
    init_database,
    test_connection,
)

__all__ = [
    'get_connection_string',
    'get_connection',
    'execute_query',
    'execute_one',
    'execute_insert',
    'execute_update',
    'execute_raw',
    'init_database',
    'test_connection',
]
