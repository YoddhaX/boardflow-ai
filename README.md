<div align="center">

# BoardFlow AI

### AI-Powered Automated Educational Video Annotation System

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-15-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![OpenCV](https://img.shields.io/badge/OpenCV-Computer%20Vision-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)](https://opencv.org/)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-H.264%20%2F%20AAC-007808?style=for-the-badge&logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)
[![Demo Video](https://img.shields.io/badge/Watch%20Demo-Google%20Drive-4285F4?style=for-the-badge&logo=googledrive&logoColor=white)](https://drive.google.com/file/d/1jUGv6FftKTXjJcW8VidImM1G6TgYHB5B/view?usp=drive_link)

Converts a **static question image** and **teacher narration audio** into a synchronized, animated whiteboard explanation **MP4** — complete with progressive handwriting, highlights, diagrams, and preserved narration.

*Built for the Physics Wallah Internship Screening Assignment (2026–27) • [Watch Full System Demo](https://drive.google.com/file/d/1jUGv6FftKTXjJcW8VidImM1G6TgYHB5B/view?usp=drive_link)*

</div>

---

## Visual Output Preview

<div align="center">

**Coordinate Distance — Step-by-Step Solution (1280×720)**

![Coordinate Distance Output](sample_data/distance_frames/frame_final_ordered.png)

</div>

---

## System Architecture

```mermaid
flowchart LR
    A["Question Image<br/>(PNG / JPG)"] --> B["FastAPI Upload<br/>& Validation"]
    C["Teacher Narration<br/>(MP3 / WAV / M4A)"] --> B
    B --> D["Whisper Transcription<br/>(Word Timestamps)"]
    D --> E["AI Planner &<br/>Layout Manager"]
    E --> F["Annotation Scheduler<br/>(Sequential Sync)"]
    F --> G["6-Layer Compositor<br/>& FFmpeg Renderer"]
    G --> H["Synchronized 1080p/720p<br/>MP4 Output"]
```

### How It Works
1. **Speech & Word-Level Sync**: `faster-whisper` (with FFmpeg 16kHz mono decoding and VAD filtering) extracts sentence and word timestamps.
2. **Watermark-Aware Layout Analysis**: `layout_manager.py` detects light/dark board polarity, protects existing question text and diagrams, ignores faint background watermarks, and prevents bounding-box collisions.
3. **Automatic Whiteboard Expansion**: Tightly cropped question images (e.g. `866×170`) are automatically top-aligned on a clean 16:9 solution board so annotations never cover options or text.
4. **6-Layer Progressive Rendering**:
   - **Layer 1**: Original background image
   - **Layer 2**: Transparent yellow highlights (underneath ink)
   - **Layer 3**: Geometric drawings, arrows, lines & diagrams
   - **Layer 4**: Progressive handwriting with active pen-tip cursor
   - **Layer 5**: Step labels & emphasis circles
   - **Layer 6**: Optional debug bounding-box & timestamp overlay
5. **Production Lifecycle & Dashboard**: Full-stack Next.js dashboard with **Create New Video**, interactive **Annotation Editor**, **Video Preview & MP4 Download**, **Retry** recovery, safe **Cancel & Delete**, and HTTP `206` Range streaming.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, Uvicorn |
| **AI & Speech** | `faster-whisper`, PyAV, OpenAI API *(optional LLM planner)* |
| **CV & Video** | OpenCV, Pillow, NumPy, Matplotlib, FFmpeg (`imageio-ffmpeg`) |
| **Frontend** | Next.js 15, React 19, TypeScript, Tailwind CSS v4, Lucide React |
| **Testing** | Pytest, FastAPI `TestClient` *(isolated temp storage)* |

---

## Quick Start

### 1. Environment (Optional)
```bash
cp .env.example .env
# Optional: set OPENAI_API_KEY in .env for LLM-assisted planning (works offline without it)
```

### 2. Run Backend (Port `8000`)
```bash
cd backend
uv venv .venv --python python3.12
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### 3. Run Frontend (Port `3000`)
```bash
cd frontend
npm install
npm run dev
```

Open **[http://localhost:3000](http://localhost:3000)** in your browser.

---

## Running Tests

```bash
cd backend
.venv/bin/python -m pytest -v
```

<details>
<summary><strong>Project Structure & API Endpoints</strong> (click to expand)</summary>

### Project Structure
```text
automated-annotation-system/
├── backend/
│   ├── app/
│   │   ├── main.py                        # FastAPI entry point & CORS
│   │   ├── config.py                      # Settings & storage paths
│   │   ├── models/schemas.py              # Pydantic schemas & status lifecycle
│   │   ├── routes/api.py                  # REST endpoints & validation
│   │   ├── services/
│   │   │   ├── transcription.py           # FFmpeg decode + faster-whisper
│   │   │   ├── ai_planner.py              # Math NLP / LLM annotation planner
│   │   │   ├── layout_manager.py          # Protection zones & collision reflow
│   │   │   ├── annotation_scheduler.py    # Sequential timestamp scheduler
│   │   │   ├── synchronization.py         # Plan synchronization wrapper
│   │   │   ├── handwriting.py             # Progressive ink reveal & mathtext
│   │   │   ├── annotation_engine.py       # 6-layer compositor & debug overlay
│   │   │   └── video_renderer.py          # FFmpeg MP4 renderer & PyAV validator
│   │   └── utils/
│   │       ├── storage.py                 # Atomic JSON project store
│   │       └── render_registry.py         # Active render lock & cancellation
│   ├── tests/                             # E2E, layout, recovery & delete tests
│   └── requirements.txt
├── frontend/
│   ├── app/
│   │   ├── page.tsx                       # Dashboard (stats, Retry, Delete)
│   │   ├── create/page.tsx                # Upload & live pipeline progress
│   │   └── projects/[id]/
│   │       ├── editor/page.tsx            # Interactive canvas & timeline editor
│   │       └── preview/page.tsx           # Video player & MP4 download
│   ├── components/Sidebar.tsx             # Responsive desktop/mobile sidebar
│   └── services/
│       ├── api.ts                         # Typed API client
│       └── projectStore.ts                # Request deduplication & polling
├── sample_data/                           # Sample questions, audio & rendered frames
└── README.md
```

### API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health & model configuration |
| `POST` | `/api/upload` | Upload question image & narration audio |
| `POST` | `/api/transcribe` | Transcribe narration with word timestamps |
| `POST` | `/api/generate-annotations` | Generate collision-free annotation plan |
| `PUT` | `/api/projects/{project_id}/annotations` | Save edited annotations from Editor |
| `POST` | `/api/render-video` | Render & validate H.264/AAC MP4 |
| `POST` | `/api/projects/{project_id}/retry` | Retry a failed project |
| `POST` | `/api/projects/{project_id}/cancel` | Safely cancel an active render |
| `GET` | `/api/projects` | List all projects |
| `GET` | `/api/projects/{project_id}` | Get project details & transcript |
| `GET` | `/api/projects/{project_id}/image` | Serve cached background image |
| `GET` | `/api/projects/{project_id}/audio` | Serve cached narration audio |
| `GET` | `/api/video/{project_id}` | Stream (`206` Range) or download MP4 |
| `DELETE` | `/api/projects/{project_id}` | Delete project & associated files |

</details>
