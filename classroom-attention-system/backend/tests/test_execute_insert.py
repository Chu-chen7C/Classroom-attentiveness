"""execute_insert 必须同时支持 INSERT ... VALUES 与 INSERT ... SELECT。

回归背景：旧实现用 ``sql.split('VALUES', 1)`` 注入 OUTPUT 子句，
遇到 ``INSERT ... SELECT``（如 /api/attention/record）必然 ValueError。
"""
from contextlib import contextmanager

import pytest

import app.database as database


class _FakeCursor:
    def __init__(self, log):
        self._log = log

    def execute(self, sql, params=()):
        self._log['sql'] = sql
        self._log['params'] = params

    def fetchone(self):
        return (7,)

    def close(self):
        pass


class _FakeConnection:
    def __init__(self, log):
        self._log = log

    def cursor(self):
        return _FakeCursor(self._log)

    def commit(self):
        self._log['committed'] = True

    def rollback(self):
        self._log['rolled_back'] = True


@pytest.fixture
def captured(monkeypatch):
    log = {}

    @contextmanager
    def fake_get_connection():
        yield _FakeConnection(log)

    monkeypatch.setattr(database, 'get_connection', fake_get_connection)
    return log


def test_insert_values_puts_output_before_values(captured):
    new_id = database.execute_insert(
        "INSERT INTO AttentionData (session_id, student_id) VALUES (?, ?)", ('s1', 3)
    )
    sql = captured['sql']
    assert new_id == 7
    assert sql.count('OUTPUT INSERTED.id') == 1
    assert 'OUTPUT INSERTED.id VALUES' in sql
    assert captured['committed'] is True


def test_insert_select_does_not_raise(captured):
    statement = (
        "INSERT INTO AttentionData (session_id, classroom_id, student_id)\n"
        "SELECT ?, c.id, s.id FROM Classrooms c, Students s\n"
        "WHERE s.id = ? AND s.classroom_id = c.id"
    )
    new_id = database.execute_insert(statement, ('s1', 3))
    sql = captured['sql']
    assert new_id == 7
    assert sql.count('OUTPUT INSERTED.id') == 1
    assert 'OUTPUT INSERTED.id SELECT' in sql
    assert 'VALUES' not in sql.upper()


def test_existing_output_clause_is_left_untouched(captured):
    statement = "INSERT INTO T (a) OUTPUT INSERTED.id VALUES (?)"
    database.execute_insert(statement, (1,))
    assert captured['sql'] == statement


def test_insert_without_values_or_select_is_rejected(captured):
    with pytest.raises(ValueError):
        database.execute_insert("INSERT INTO T (a)", ())
    assert 'sql' not in captured
    assert captured.get('rolled_back') is True
