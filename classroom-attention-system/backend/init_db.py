import pyodbc
import sys
import os

conn_str = 'DRIVER={ODBC Driver 17 for SQL Server};SERVER=YANG;Trusted_Connection=yes'
DB_NAME = 'ClassroomAttention'

print("=" * 50)
print("数据库初始化工具")
print("=" * 50)

try:
    conn = pyodbc.connect(conn_str, autocommit=True)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sys.databases WHERE name = ?", (DB_NAME,))
    if not cursor.fetchone():
        cursor.execute(f'CREATE DATABASE {DB_NAME}')
        print(f"[OK] 数据库 {DB_NAME} 已创建")
    else:
        print(f"[OK] 数据库 {DB_NAME} 已存在")
    conn.close()
except Exception as e:
    print(f"[错误] 数据库操作失败: {e}")
    sys.exit(1)

full_conn_str = f"{conn_str};DATABASE={DB_NAME}"
db_conn = pyodbc.connect(full_conn_str, autocommit=True)
c = db_conn.cursor()

TABLE_DEFS = {
    "Users": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[Users]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE Users (
                id INT IDENTITY(1,1) PRIMARY KEY,
                username NVARCHAR(50) NOT NULL UNIQUE,
                password_hash NVARCHAR(255) NOT NULL,
                real_name NVARCHAR(50) NOT NULL,
                role NVARCHAR(20) NOT NULL CHECK (role IN ('teacher', 'student')),
                email NVARCHAR(100),
                phone NVARCHAR(20),
                teacher_id NVARCHAR(50),
                student_id NVARCHAR(50),
                avatar_url NVARCHAR(500),
                is_active BIT DEFAULT 1,
                created_at DATETIME2 DEFAULT GETDATE(),
                updated_at DATETIME2 DEFAULT GETDATE(),
                last_login DATETIME2
            );
            CREATE INDEX idx_users_username ON Users(username);
            CREATE INDEX idx_users_role ON Users(role);
        END
    """,

    "Classrooms": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[Classrooms]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE Classrooms (
                id INT IDENTITY(1,1) PRIMARY KEY,
                name NVARCHAR(100) NOT NULL,
                description NVARCHAR(500),
                teacher_id INT NOT NULL,
                student_count INT DEFAULT 0,
                course_type NVARCHAR(50),
                start_time DATETIME2,
                end_time DATETIME2,
                status NVARCHAR(20) DEFAULT 'ongoing' CHECK (status IN ('ongoing', 'ended', 'paused')),
                created_at DATETIME2 DEFAULT GETDATE(),
                updated_at DATETIME2 DEFAULT GETDATE(),
                FOREIGN KEY (teacher_id) REFERENCES Users(id)
            );
            CREATE INDEX idx_classrooms_teacher ON Classrooms(teacher_id);
            CREATE INDEX idx_classrooms_status ON Classrooms(status);
        END
    """,

    "Students": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[Students]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE Students (
                id INT IDENTITY(1,1) PRIMARY KEY,
                user_id INT,
                classroom_id INT NOT NULL,
                student_number NVARCHAR(50) NOT NULL,
                real_name NVARCHAR(50) NOT NULL,
                seat_row INT,
                seat_col INT,
                face_registered BIT DEFAULT 0,
                -- 学生面部数据仅保存特征值，不保存原始图像
                face_features VARBINARY(MAX),
                join_time DATETIME2 DEFAULT GETDATE(),
                created_at DATETIME2 DEFAULT GETDATE(),
                updated_at DATETIME2 DEFAULT GETDATE(),
                FOREIGN KEY (user_id) REFERENCES Users(id),
                FOREIGN KEY (classroom_id) REFERENCES Classrooms(id)
            );
            CREATE INDEX idx_students_classroom ON Students(classroom_id);
            CREATE INDEX idx_students_student_num ON Students(student_number);
        END
    """,

    "AttentionData": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[AttentionData]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE AttentionData (
                id BIGINT IDENTITY(1,1) PRIMARY KEY,
                classroom_id INT NOT NULL,
                student_id INT NOT NULL,
                session_id NVARCHAR(100),
                expression_type NVARCHAR(30) NOT NULL,
                expression_score DECIMAL(3,2) DEFAULT 0,
                posture_type NVARCHAR(30) NOT NULL,
                posture_score DECIMAL(3,2) DEFAULT 0,
                attention_score DECIMAL(4,2) NOT NULL,
                attention_level NVARCHAR(10) NOT NULL,
                confidence DECIMAL(4,3),
                timestamp DATETIME2 DEFAULT GETDATE(),
                FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
                FOREIGN KEY (student_id) REFERENCES Students(id)
            );
            CREATE CLUSTERED INDEX idx_attention_timestamp ON AttentionData(timestamp);
            CREATE INDEX idx_attention_classroom_student ON AttentionData(classroom_id, student_id);
            CREATE INDEX idx_attention_session ON AttentionData(session_id);
            CREATE INDEX idx_attention_level ON AttentionData(attention_level);
        END
    """,

    "ClassSessions": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassSessions]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE ClassSessions (
                id INT IDENTITY(1,1) PRIMARY KEY,
                session_id NVARCHAR(100) NOT NULL UNIQUE,
                classroom_id INT NOT NULL,
                teacher_id INT NOT NULL,
                start_time DATETIME2 NOT NULL,
                end_time DATETIME2,
                status NVARCHAR(20) DEFAULT 'active',
                total_records INT DEFAULT 0,
                avg_attention_score DECIMAL(4,2),
                high_attention_rate DECIMAL(5,2),
                medium_attention_rate DECIMAL(5,2),
                low_attention_rate DECIMAL(5,2),
                created_at DATETIME2 DEFAULT GETDATE(),
                FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
                FOREIGN KEY (teacher_id) REFERENCES Users(id)
            );
            CREATE INDEX idx_sessions_classroom ON ClassSessions(classroom_id);
            CREATE INDEX idx_sessions_teacher ON ClassSessions(teacher_id);
        END
    """,

    "InteractionSuggestions": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionSuggestions]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE InteractionSuggestions (
                id INT IDENTITY(1,1) PRIMARY KEY,
                session_id NVARCHAR(100),
                classroom_id INT NOT NULL,
                suggestion_type NVARCHAR(30) NOT NULL,
                title NVARCHAR(200) NOT NULL,
                description NVARCHAR(1000),
                duration_minutes INT DEFAULT 5,
                materials NVARCHAR(1000),
                trigger_condition NVARCHAR(500),
                priority NVARCHAR(10) NOT NULL,
                status NVARCHAR(20) DEFAULT 'pending',
                executed_by INT,
                executed_at DATETIME2,
                before_attention_rate DECIMAL(5,2),
                after_attention_rate DECIMAL(5,2),
                effect NVARCHAR(20) DEFAULT 'pending',
                created_at DATETIME2 DEFAULT GETDATE(),
                FOREIGN KEY (session_id) REFERENCES ClassSessions(session_id),
                FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
                FOREIGN KEY (executed_by) REFERENCES Users(id)
            );
            CREATE INDEX idx_suggestions_session ON InteractionSuggestions(session_id);
            CREATE INDEX idx_suggestions_classroom ON InteractionSuggestions(classroom_id);
        END
    """,

    "ClassSchedules": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassSchedules]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE ClassSchedules (
                id INT IDENTITY(1,1) PRIMARY KEY,
                teacher_id INT NOT NULL,
                classroom_id INT NOT NULL,
                course_name NVARCHAR(100) NOT NULL,
                lecturer NVARCHAR(50),
                location NVARCHAR(100),
                weekday TINYINT NOT NULL,
                section_start TINYINT NOT NULL,
                section_end TINYINT NOT NULL,
                start_date DATE NOT NULL,
                end_date DATE,
                color NVARCHAR(20),
                created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
                updated_at DATETIME2 NOT NULL DEFAULT GETDATE(),
                CONSTRAINT FK_ClassSchedules_Teacher FOREIGN KEY (teacher_id) REFERENCES Users(id),
                CONSTRAINT FK_ClassSchedules_Classroom FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
                CONSTRAINT CK_ClassSchedules_Weekday CHECK (weekday BETWEEN 1 AND 7),
                CONSTRAINT CK_ClassSchedules_Sections CHECK (
                    section_start BETWEEN 1 AND 12
                    AND section_end BETWEEN section_start AND 12
                )
            );
            CREATE INDEX idx_schedules_teacher ON ClassSchedules(teacher_id, weekday, section_start);
            CREATE INDEX idx_schedules_classroom ON ClassSchedules(classroom_id);
        END
    """,

    "ClassInteractions": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassInteractions]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE ClassInteractions (
                id INT IDENTITY(1,1) PRIMARY KEY,
                teacher_id INT NOT NULL,
                schedule_id INT NULL,
                classroom_id INT NOT NULL,
                title NVARCHAR(100) NOT NULL,
                interaction_date DATE NOT NULL,
                created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
                updated_at DATETIME2 NOT NULL DEFAULT GETDATE(),
                CONSTRAINT FK_Interactions_Teacher FOREIGN KEY (teacher_id) REFERENCES Users(id),
                CONSTRAINT FK_Interactions_Schedule FOREIGN KEY (schedule_id) REFERENCES ClassSchedules(id),
                CONSTRAINT FK_Interactions_Classroom FOREIGN KEY (classroom_id) REFERENCES Classrooms(id)
            );
            CREATE INDEX idx_interactions_teacher ON ClassInteractions(teacher_id, interaction_date DESC);
            CREATE INDEX idx_interactions_classroom ON ClassInteractions(classroom_id, interaction_date DESC);
        END
    """,

    "InteractionQuestions": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionQuestions]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE InteractionQuestions (
                id INT IDENTITY(1,1) PRIMARY KEY,
                interaction_id INT NOT NULL,
                order_no INT NOT NULL,
                question_type NVARCHAR(10) NOT NULL,
                stem NVARCHAR(500) NOT NULL,
                options NVARCHAR(MAX),
                correct_answer NVARCHAR(200),
                points DECIMAL(5,2) NOT NULL DEFAULT 2,
                weight DECIMAL(4,2) NOT NULL DEFAULT 1,
                created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
                CONSTRAINT FK_Questions_Interaction FOREIGN KEY (interaction_id) REFERENCES ClassInteractions(id),
                CONSTRAINT CK_Questions_Type CHECK (question_type IN ('choice', 'blank', 'poll'))
            );
            CREATE INDEX idx_questions_interaction ON InteractionQuestions(interaction_id, order_no);
        END
    """,

    "InteractionResponses": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionResponses]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE InteractionResponses (
                id INT IDENTITY(1,1) PRIMARY KEY,
                interaction_id INT NOT NULL,
                question_id INT NOT NULL,
                student_id INT NOT NULL,
                answer NVARCHAR(200),
                is_correct BIT NOT NULL,
                score DECIMAL(5,2) NOT NULL DEFAULT 0,
                responded_at DATETIME2 NOT NULL DEFAULT GETDATE(),
                CONSTRAINT FK_Responses_Interaction FOREIGN KEY (interaction_id) REFERENCES ClassInteractions(id),
                CONSTRAINT FK_Responses_Question FOREIGN KEY (question_id) REFERENCES InteractionQuestions(id),
                CONSTRAINT FK_Responses_Student FOREIGN KEY (student_id) REFERENCES Students(id)
            );
            CREATE INDEX idx_responses_interaction ON InteractionResponses(interaction_id);
            CREATE INDEX idx_responses_student ON InteractionResponses(student_id, responded_at DESC);
        END
    """,

    "SystemSettings": """
        IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[SystemSettings]') AND type IN (N'U'))
        BEGIN
            CREATE TABLE SystemSettings (
                id INT IDENTITY(1,1) PRIMARY KEY,
                setting_key NVARCHAR(100) NOT NULL UNIQUE,
                setting_value NVARCHAR(1000),
                description NVARCHAR(500),
                updated_at DATETIME2 DEFAULT GETDATE()
            );
        END
    """
}

print("\n[信息] 开始创建表结构...")
success_count = 0
for table_name, sql in TABLE_DEFS.items():
    try:
        c.execute(sql)
        db_conn.commit()
        success_count += 1
        print(f"  [OK] 表 {table_name}")
    except pyodbc.Error as e:
        err_str = str(e).lower()
        if 'exists' in err_str or 'already' in err_str or 'duplicate' in err_str:
            print(f"  [OK] 表 {table_name} (已存在)")
            success_count += 1
        else:
            print(f"  [ERR] 表 {table_name}: {e}")

try:
    c.execute("""
        IF NOT EXISTS (SELECT * FROM Users WHERE username = 'admin')
        INSERT INTO Users (username, password_hash, real_name, role, email)
        VALUES ('admin', '$2b$12$WoNYCqro7xjzIpke0InGzek4M4TFJR8p4l3SsYqcTijw.FaRWXOMy', '管理员', 'teacher', 'admin@classroom.edu')
    """)
    db_conn.commit()
    print("  [OK] 管理员账号 admin/123456 已就绪")
except Exception as e:
    print(f"  [SKIP] 管理员账号: {e}")

db_conn.close()

print("\n" + "=" * 50)
print(f"初始化完成! 成功创建: {success_count}/{len(TABLE_DEFS)} 张表")
print("=" * 50)

if success_count == len(TABLE_DEFS):
    print("\n[成功] 所有数据库对象已就绪，可以启动后端服务!")
else:
    print("\n[警告] 部分表创建失败，请检查上方日志")
