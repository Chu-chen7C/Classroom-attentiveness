# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Classroom Attention System (课堂专注度智能分析系统) - A real-time student attention monitoring system using computer vision. Features face recognition, posture analysis, attention scoring, and interactive suggestions for teachers. The student web UI is a minimal portal (no in-app quiz flow; monitoring and reports are teacher-side).

## Tech Stack

**Backend:**
- Python 3.x with Flask + Flask-SocketIO
- SQL Server with pyodbc (Windows Authentication)
- OpenCV YuNet + SFace for face detection/recognition
- Ultralytics YOLO11n-pose for person boxes + pose keypoints (single inference path)
- Ultralytics YOLO11n-cls / YOLO11n detect for trained attention & behavior models

**Frontend:**
- React 18 + TypeScript
- Vite build tool
- Ant Design (antd) UI components
- React Router for navigation
- Socket.io-client for real-time updates

## Common Commands

### Backend (cd backend)
```bash
# Install dependencies
pip install -r requirements.txt

# Run development server
python main.py
# or
python run.py

# Initialize database (set INIT_DB=true in .env)
INIT_DB=true python main.py
```

### Frontend (cd frontend)
```bash
# Install dependencies
npm install

# Run development server
npm run dev

# Build for production
npm run build

# Preview production build
npm run preview
```

## Project Structure

```
classroom-attention-system/
├── backend/
│   ├── app/
│   │   ├── config.py          # Configuration with environment variables
│   │   ├── database.py        # SQL Server connection pooling
│   │   ├── routes/            # API blueprints (auth, classroom, attention, etc.)
│   │   ├── services/          # Business logic (attention, face recognition, suggestions)
│   │   └── vision/            # Computer vision modules (head pose, geometry, camera)
│   ├── .env                   # Environment configuration
│   ├── requirements.txt       # Python dependencies
│   ├── run.py / main.py       # Application entry points
│   └── schema.sql             # Database schema (if exists)
└── frontend/
    ├── src/
    │   ├── components/        # React components
    │   ├── pages/             # Page components (teacher/*, student/*)
    │   ├── layouts/           # Layout wrappers (TeacherLayout, StudentLayout)
    │   ├── services/          # API client functions
    │   └── types/             # TypeScript type definitions
    └── package.json
```

## Architecture Overview

### Backend Architecture

**Flask Application Factory Pattern** (`app/__init__.py`):
- `create_app(config_name)` creates Flask app with SocketIO
- Register all API blueprints under `/api/*` prefixes
- CORS configured per environment

**Database Layer** (`app/database.py`):
- Connection pool with health checks and automatic recovery
- Functions: `execute_query()`, `execute_one()`, `execute_insert()`, `execute_update()`
- Context manager `get_connection()` for safe connection handling

**Attention Scoring** (`app/services/attention_service.py`):
- Combines expression score (45% weight) + posture score (55% weight)
- Expression types: forward(9), smile(8.5), mouth_open(6), frown(3), eyes_closed(2), head_down(1)
- Posture types: forward_sitting(9), turn_side(6), obvious_side(3), lie_on_desk(1)
- Window fusion: A(t) = S₀ + Σ αᵢ·fᵢ(t) via `attention_scoring.py` (default S₀=6, 3s window)
- Levels: high (≥7), medium (≥4), low (<4) — unified in Config/SQL/API

**Vision Pipeline** (`app/vision/`):
- `head_pose.py`: Heuristic analysis from face ROI (blur, aspect ratio, eye detection)
- `head_angles.py`: 3D head pose estimation from landmarks
- `geometry.py`: Spatial calculations for face positioning
- `camera_read.py`: Camera input and frame processing

### Frontend Architecture

**Role-Based Routing** (`App.tsx`):
- Teacher routes: Dashboard, ClassManager, FaceRegister, CameraMonitor, RealtimeMonitor, AdvancedMonitor, HistoryReview, ReportExport, etc.
- Student routes: home (`StudentHome` placeholder after login)
- Auth state manages navigation between layouts

**Services** (`src/services/`):
- `api.ts`: Base HTTP client with axios
- `auth.ts`: Authentication (login, register, logout)
- `classroom.ts`: Classroom management
- `attention.ts`: Attention data fetching
- `student.ts`: Student-specific operations
- `websocket.ts`: Socket.io connection for real-time updates

## Configuration

**Environment Variables** (`backend/.env`):
- `DB_SERVER`, `DB_DATABASE`, `DB_DRIVER`: SQL Server connection
- `FACE_RECOGNITION_THRESHOLD`: Face matching threshold (default 0.6)
- `EXPRESSION_WEIGHT`, `POSTURE_WEIGHT`: Attention scoring weights
- `HIGH_ATTENTION_MIN`, `MEDIUM_ATTENTION_MIN`: Level thresholds
- `CORS_ORIGINS`: Comma-separated allowed origins

**All config loaded via** `app/config.py` with validation.

## Key Integration Points

1. **Real-time Updates**: Flask-SocketIO on backend, Socket.io-client on frontend for live monitoring
2. **Face Recognition**: Uses OpenCV Haar cascades + DNN embeddings
3. **Camera Feed**: Webcam input processed through vision pipeline, results broadcast via WebSocket
4. **Attention Algorithm**: Combines multiple vision cues (blur, eye state, face position, aspect ratio)

## Database Notes

- Uses SQL Server with Windows Authentication (`Trusted_Connection=yes`)
- Connection pooling enabled (default 10 connections)
- Schema initialization via `schema.sql` if present
- Quiz-related tables (`Quizzes`, `StudentAnswers`) are not created by current `init_db.py` / `schema.sql`. For legacy databases that still contain them, run `backend/scripts/drop_quiz_tables.sql` after backup.
