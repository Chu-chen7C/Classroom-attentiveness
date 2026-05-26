"""Tests for session lifecycle helpers (orphan close + effective status)."""
from datetime import datetime, timedelta

from app.utils.session_lifecycle import session_should_be_active


def test_active_without_data_becomes_stale():
    start = datetime.now() - timedelta(hours=1)
    assert session_should_be_active('active', start, None, idle_minutes=10) is False


def test_active_with_recent_activity():
    start = datetime.now() - timedelta(hours=1)
    last = datetime.now() - timedelta(minutes=2)
    assert session_should_be_active('active', start, last, idle_minutes=10) is True


def test_ended_status_never_active():
    assert session_should_be_active('ended', datetime.now(), datetime.now()) is False
