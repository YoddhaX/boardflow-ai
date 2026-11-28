export type AnnotationType =
  | "handwriting"
  | "highlight"
  | "circle"
  | "arrow"
  | "line"
  | "text"
  | "diagram";

export type AnimationType = "write" | "draw" | "fade" | "pop";

export interface Position {
  x: number;
  y: number;
}

export interface Size {
  width: number;
  height: number;
}

export interface AnnotationItem {
  id: string;
  start_time: number;
  end_time: number;
  type: AnnotationType;
  content: string;
  position: Position;
  end_position?: Position | null;
  size?: Size | null;
  color: string;
  stroke_width: number;
  font_size: number;
  animation: AnimationType;
}

export interface AnnotationPlan {
  annotations: AnnotationItem[];
  image_width: number;
  image_height: number;
  duration: number;
}

export interface TranscriptSegment {
  id: number;
  start: number;
  end: number;
  text: string;
}

export interface TranscriptResult {
  language: string;
  duration: number;
  full_text: string;
  segments: TranscriptSegment[];
}

export type ProjectStatus =
  | "CREATED"
  | "PROCESSING"
  | "COMPLETED"
  | "FAILED";

export interface ProjectMetadata {
  project_id: string;
  title: string;
  status: ProjectStatus;
  created_at: string;
  updated_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  image_filename: string;
  audio_filename: string;
  image_width: number;
  image_height: number;
  audio_duration: number;
  output_video_path?: string | null;
  transcript?: TranscriptResult | null;
  annotation_plan?: AnnotationPlan | null;
  processing_info: Record<string, unknown>;
  error?: string | null;
  error_message?: string | null;
  failed_stage?: string | null;
}

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      detail = data.detail || detail;
    } catch {
      // ignore parse errors
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  baseUrl: API_BASE,

  async listProjects(): Promise<ProjectMetadata[]> {
    const res = await fetch(`${API_BASE}/projects`, { cache: "no-store" });
    return handleResponse<ProjectMetadata[]>(res);
  },

  async getProject(projectId: string): Promise<ProjectMetadata> {
    const res = await fetch(`${API_BASE}/projects/${projectId}`, {
      cache: "no-store",
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async uploadProject(
    image: File,
    audio: File,
    title: string
  ): Promise<ProjectMetadata> {
    const form = new FormData();
    form.append("image", image);
    form.append("audio", audio);
    if (title.trim()) form.append("title", title.trim());
    const res = await fetch(`${API_BASE}/upload`, {
      method: "POST",
      body: form,
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async transcribe(projectId: string): Promise<ProjectMetadata> {
    const res = await fetch(`${API_BASE}/transcribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId }),
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async generateAnnotations(
    projectId: string,
    useLlm = true
  ): Promise<ProjectMetadata> {
    const res = await fetch(`${API_BASE}/generate-annotations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId, use_llm: useLlm }),
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async updateAnnotations(
    projectId: string,
    annotations: AnnotationItem[]
  ): Promise<ProjectMetadata> {
    const res = await fetch(`${API_BASE}/projects/${projectId}/annotations`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ annotations }),
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async renderVideo(projectId: string, width = 1280, height = 720): Promise<ProjectMetadata> {
    const res = await fetch(`${API_BASE}/render-video`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: projectId,
        width,
        height,
        fps: 24,
      }),
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async retryProject(projectId: string): Promise<ProjectMetadata> {
    const res = await fetch(`${API_BASE}/projects/${projectId}/retry`, {
      method: "POST",
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async cancelProject(projectId: string): Promise<ProjectMetadata> {
    const res = await fetch(`${API_BASE}/projects/${projectId}/cancel`, {
      method: "POST",
    });
    return handleResponse<ProjectMetadata>(res);
  },

  async deleteProject(projectId: string): Promise<{ status: string; project_id: string }> {
    const res = await fetch(`${API_BASE}/projects/${projectId}`, {
      method: "DELETE",
    });
    return handleResponse<{ status: string; project_id: string }>(res);
  },

  imageUrl(projectId: string): string {
    return `${API_BASE}/projects/${projectId}/image`;
  },

  audioUrl(projectId: string): string {
    return `${API_BASE}/projects/${projectId}/audio`;
  },

  videoUrl(projectId: string, download = false): string {
    return `${API_BASE}/video/${projectId}${download ? "?download=true" : ""}`;
  },
};
