"""生产模式启动：waitress 多线程，关闭 debug 与 reloader。

用法：
    python run_production.py
环境变量：
    HOST（默认 0.0.0.0）、PORT（默认 5000）、WAITRESS_THREADS（默认 8）
"""
import os
import signal
import sys

from app import create_app


def main() -> None:
    env = os.getenv('FLASK_ENV', 'production')
    try:
        app, _socketio = create_app(env)
    except Exception as exc:  # 生产配置校验失败时回退到开发配置但保持 debug 关闭
        print(f'[production] create_app({env}) 失败，回退 development: {exc}')
        app, _socketio = create_app('development')

    host = os.getenv('HOST', '0.0.0.0')
    port = int(os.getenv('PORT', '5000'))
    threads = int(os.getenv('WAITRESS_THREADS', '8'))

    def _shutdown(signum, _frame):
        print(f'[production] 收到信号 {signum}，正在退出…')
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        from waitress import serve
    except ImportError:
        print('[production] 未安装 waitress，回退 Flask 内置服务器（debug=False）')
        app.run(host=host, port=port, debug=False, threaded=True)
        return

    print(f'[production] waitress {host}:{port} threads={threads}')
    serve(app, host=host, port=port, threads=threads)


if __name__ == '__main__':
    main()
