import os

from app import create_app


def main():
    env = os.getenv('FLASK_ENV', 'development')
    print('=' * 50)
    print('课堂专注度智能分析系统 - 后端服务')
    print('=' * 50)

    from app.config import Config
    from app.database import test_connection, init_database, execute_one
    if not test_connection():
        print('\n[错误] 无法连接到 SQL Server 数据库!')
        print('请确认:')
        print('  1. SQL Server 服务已启动')
        print('  2. 服务器名称配置正确 (.env 文件中的 DB_SERVER)')
        print('  3. Windows 身份验证可用')
        raise SystemExit(1)

    print('\n[成功] 数据库连接正常')
    try:
        ident = execute_one("SELECT DB_NAME() AS db, SUSER_SNAME() AS login")
        if ident:
            print(f"[信息] 目标库(配置): {Config.DB_DATABASE} | 实际库(DB_NAME): {ident.get('db')} | 登录: {ident.get('login')}")
    except Exception:
        pass

    if os.getenv('INIT_DB') == 'true':
        print('[信息] 正在初始化数据库结构...')
        if init_database():
            print('[成功] 数据库初始化完成')
        else:
            print('[警告] 数据库初始化失败，可能表已存在')

    app, socketio = create_app(env)
    is_dev = env == 'development'
    use_reloader = is_dev and os.getenv('FLASK_USE_RELOADER', 'false').lower() in (
        '1', 'true', 'yes',
    )
    if is_dev:
        if use_reloader:
            print('[信息] 开发模式：代码变更后将自动重载（use_reloader=True）')
        else:
            print('[信息] 开发模式：已关闭自动重载（FLASK_USE_RELOADER=false，更稳定）')
    socketio.run(
        app,
        host=Config.FLASK_HOST,
        port=Config.FLASK_PORT,
        debug=is_dev,
        use_reloader=use_reloader,
    )


if __name__ == '__main__':
    main()
