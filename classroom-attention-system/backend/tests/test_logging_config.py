"""logging_config 单元测试。"""
import logging

from app.utils.logging_config import RequestIdFilter, clear_request_id, set_request_id, setup_logging


def test_request_id_filter_injects_field():
    setup_logging('test-logging')
    set_request_id('abc12345')
    record = logging.LogRecord('x', logging.INFO, '', 0, 'msg', (), None)
    assert RequestIdFilter().filter(record) is True
    assert record.request_id == 'abc12345'
    clear_request_id()
