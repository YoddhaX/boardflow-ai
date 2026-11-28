# BoardFlow AI — Automated Annotation System

> **Physics Wallah Internship — Screening Assignment (2026–27)**  
> An end-to-end AI & Computer Vision system that transforms a static educational question image and teacher narration audio into a synchronized, animated whiteboard explanation video (`.mp4`).

---

## Key Capabilities

- **Multi-Format Media Ingestion**: Accepts question images (`PNG`, `JPG`, `JPEG`) and teacher narration audio (`MP3`, `WAV`, `M4A`, `MPEG`) with strict validation.
- **Word-Level Speech Transcription**: Uses `faster-whisper` (with FFmpeg 16kHz mono decoding and VAD filtering) to extract sentence and word timestamps.
- **Intelligent Layout & Collision Management**:
  - Automatically detects light vs. dark board polarity and selects high-contrast ink colors.
  - Protects existing question text and diagrams while ignoring faint background watermarks.
  - Computes pixel-exact bounding boxes (Pillow/OpenCV) and prevents annotation overlaps via downward/column reflow.
  - **Automatic Whiteboard Expansion**: Tightly cropped question screenshots with no empty space are automatically placed at the top of a clean 16:9 solution whiteboard.
- **Structured Mathematical Planning**: Converts spoken math (`"x 2 minus x 1 whole square"`, `"under root"`, `"square centimeters"`, etc.) into organized `Given`, `Formula`, `Calculation`, and `Final Answer` steps (supports optional OpenAI LLM or deterministic offline NLP fallback).
- **6-Layer Progressive Rendering**:
  1. Original background image
  2. Transparent yellow marker highlights (underneath ink)
  3. Drawings, arrows, lines, and diagrams
  4. Progressive handwriting with active pen-tip cursor
  5. Step labels and emphasis circles
  6. Optional debug bounding-box & timestamp overlay
- **Production Lifecycle & Recovery**: Tracks `CREATED → PROCESSING → COMPLETED / FAILED`, supports safe cancellation (`POST /api/projects/{id}/cancel`), retry recovery (`POST /api/projects/{id}/retry`), post-render MP4 validation (H.264 + AAC), and HTTP Range streaming (`206 Partial Content`).
- **Modern Dark Dashboard (Next.js)**: Includes **Dashboard**, **Create New Video**, **Annotation Editor** (interactive canvas + timeline scrubber), and **Video Preview & Download**.

---

## Architecture & Pipeline

```text
Background Image (PNG/JPG/JPEG) + Teacher Narration (MP3/WAV/M4A/MPEG)
   │
   ▼  POST /api/upload
[Validation & Storage] ──► Decodes image dimensions & audio duration
   │
   ▼  POST /api/transcribe
[Transcription Service] ──► FFmpeg 16kHz mono + faster-whisper (word_timestamps=True)
   │
   ▼  POST /api/generate-annotations
[AI Planner + Layout Manager + Scheduler]
   │  • Protects question/diagram regions & avoids faint watermarks
   │  • Expands tightly cropped images into a 16:9 solution board
   │  • Reflows bounding boxes across columns (zero overlaps)
   │  • Schedules sequential writing durations synced to speech
   ▼  POST /api/render-video
[6-Layer Compositor + FFmpeg] ──► Progressive pen strokes + original narration (H.264/AAC MP4)
   │
   ▼  PyAV Post-Render Validation
[Verified MP4] ──► Streamed via HTTP Range (GET /api/video/{project_id})
```

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, Uvicorn |
| **AI & Speech** | `faster-whisper`, PyAV, OpenAI API (optional) |
| **CV & Animation** | OpenCV, Pillow, NumPy, Matplotlib, FFmpeg (`imageio-ffmpeg`) |
| **Frontend** | Next.js 15, React 19, TypeScript, Tailwind CSS v4, Lucide React |
| **Testing** | Pytest, FastAPI `TestClient` |

---

## Project Structure

```text
automated-annotation-system/
├── backend/
│   ├── app/
│   │   ├── main.py                        # FastAPI entry point & CORS
│   │   ├── config.py                      # Environment & path settings
│   │   ├── models/schemas.py              # Pydantic models & status normalization
│   │   ├── routes/api.py                  # REST API endpoints & lifecycle management
│   │   ├── services/
│   │   │   ├── transcription.py           # FFmpeg decode + faster-whisper transcription
│   │   │   ├── ai_planner.py              # Spoken math NLP / LLM annotation planner
│   │   │   ├── layout_manager.py          # Protection zones, collision detection & reflow
│   │   │   ├── annotation_scheduler.py    # Deterministic timestamp scheduling
│   │   │   ├── synchronization.py         # Plan synchronization entry point
│   │   │   ├── handwriting.py             # Progressive ink reveal & mathtext rendering
│   │   │   ├── annotation_engine.py       # 6-layer frame compositor & debug overlay
│   │   │   └── video_renderer.py          # FFmpeg H.264/AAC renderer & PyAV validator
│   │   └── utils/
│   │       ├── storage.py                 # Atomic JSON project store
│   │       └── render_registry.py         # Active render lock & cancellation registry
│   ├── tests/                             # Isolated E2E, layout, recovery & delete tests
│   └── requirements.txt
├── frontend/
│   ├── app/
│   │   ├── page.tsx                       # Dashboard (stats, My/All projects, Retry, Delete)
│   │   ├── create/page.tsx                # Create New Video (upload, preview, pipeline)
│   │   └── projects/[id]/
│   │       ├── editor/page.tsx            # Interactive Annotation Editor + timeline
│   │       └── preview/page.tsx           # Video Preview, metrics & MP4 download
│   ├── components/Sidebar.tsx             # Responsive desktop/mobile navigation
│   └── services/
│       ├── api.ts                         # Typed backend API client
│       └── projectStore.ts                # Request deduplication & smart polling hooks
├── sample_data/                           # Math, Physics, Diagram, Distance & Sphere samples
├── .env.example
└── README.md
```

---

## Setup & Execution

### 1. Environment Configuration (Optional)
```bash
cp .env.example .env
# Optionally add OPENAI_API_KEY in .env for LLM-assisted planning (works offline without it)
```

### 2. Start Backend (FastAPI — Port 8000)
```bash
cd backend
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### 3. Start Frontend (Next.js — Port 3000)
```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000** in your browser.

---

## Running Tests

All tests run in isolated temporary storage (`conftest.py`) without modifying production data:

```bash
cd backend
.venv/bin/python -m pytest -v
```

Test suites cover:
- **End-to-End Subject Pipelines**: Mathematics, Physics (light board), and Geometry Diagram.
- **Layout & Collision Management**: Zero bounding-box overlaps, triangle diagram preservation, and responsive scaling (`1280×720`, `1920×1080`, `1080×1920`).
- **Recovery & Validation**: Valid `1280×720` H.264/AAC MP4 validation, explicit failure on empty (`0`) annotations, invalid audio rejection, and `POST /retry` recovery.
- **Deletion & Cancellation**: Safe file/record cleanup, multi-project isolation, `409 Conflict` on active renders, and `POST /cancel` before deletion.

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health & Whisper/LLM configuration status |
| `POST` | `/api/upload` | Upload background image & narration audio |
| `POST` | `/api/transcribe` | Transcribe narration audio with word timestamps |
| `POST` | `/api/generate-annotations` | Generate collision-free, synchronized annotation plan |
| `PUT` | `/api/projects/{project_id}/annotations` | Save edited annotations from the Annotation Editor |
| `POST` | `/api/render-video` | Render & validate MP4 video with original audio |
| `POST` | `/api/projects/{project_id}/retry` | Retry a failed project preserving `project_id` |
| `POST` | `/api/projects/{project_id}/cancel` | Safely cancel an active render job |
| `GET` | `/api/projects` | List all projects (reconciles stale locks) |
| `GET` | `/api/projects/{project_id}` | Fetch project metadata, transcript & plan |
| `GET` | `/api/projects/{project_id}/image` | Serve cached background image |
| `GET` | `/api/projects/{project_id}/audio` | Serve cached narration audio |
| `GET` | `/api/video/{project_id}` | Stream (`206` Range) or download (`?download=true`) MP4 |
| `DELETE` | `/api/projects/{project_id}` | Safely delete project & all associated files |
