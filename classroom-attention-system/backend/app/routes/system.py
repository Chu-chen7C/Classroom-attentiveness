"""系统运行状态：运行时指标与数据库连接池。"""
import os
import threading

from flask import Blueprint, jsonify

from app.database import get_pool_stats
from app.services.runtime_metrics import snapshot as runtime_snapshot
from app.utils.auth import teacher_required

system_bp = Blueprint('system', __name__)


@system_bp.route('/metrics', methods=['GET'])
@teacher_required
def metrics():
    return jsonify({
        'runtime': runtime_snapshot(),
        'database': get_pool_stats(),
        'process': {
            'pid': os.getpid(),
            'threads': threading.active_count(),
        },
    })
